"""
本地 OpenAI 兼容 Mock LLM & 故障注入服务器（运行于 :8085）

用途（大厂 AI QA CI 标准实践）：
- 驱动真实未修改的开源 LangGraph Agent (JoshuaC215/agent-service-toolkit) 执行 100% 可复现、零成本的端到端测试。
- 支持：
  1. 标准 /v1/chat/completions（非流式 JSON + 真实 SSE stream=true 分片）
  2. 标准 OpenAI tool_calls 返回，触发真实 LangGraph ToolNode 执行工具并回传结果
  3. 故障注入：[FAULT:500]、[FAULT:429]、[FAULT:TIMEOUT]、[FAULT:LOOP]（无限工具调用触发递归上限）
  4. 多轮记忆检索回显（校验 LangGraph Checkpoint 持久化与跨 thread_id 隔离）
  5. 上游请求审计与 Token 统计接口（GET /mock/requests、POST /mock/reset）
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI(title="OpenAI-Compatible Mock LLM & Fault Injector", version="1.0.0")

REQUEST_LOG: list[dict[str, Any]] = []


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, str):
                parts.append(item)
        return " ".join(parts)
    return str(content or "")


def _find_tool_name(tools: list[dict[str, Any]], preferred: tuple[str, ...]) -> tuple[str, dict[str, Any]] | None:
    for p in preferred:
        for t in tools:
            fn = t.get("function", {}) if isinstance(t, dict) else {}
            name = str(fn.get("name", ""))
            if p in name.lower():
                return name, fn.get("parameters", {})
    if tools and isinstance(tools[0], dict) and "function" in tools[0]:
        fn = tools[0]["function"]
        return str(fn.get("name", "")), fn.get("parameters", {})
    return None


def _build_tool_args(tool_name: str, params_schema: dict[str, Any], expr: str) -> dict[str, Any]:
    props = params_schema.get("properties", {}) if isinstance(params_schema, dict) else {}
    required = params_schema.get("required", []) if isinstance(params_schema, dict) else []
    if "expression" in props:
        return {"expression": expr}
    if "query" in props:
        return {"query": expr}
    if "input" in props:
        return {"input": expr}
    if required:
        return {required[0]: expr}
    if props:
        first_key = next(iter(props.keys()))
        return {first_key: expr}
    return {"expression": expr}


def _decide_response(body: dict[str, Any]) -> dict[str, Any]:
    messages: list[dict[str, Any]] = body.get("messages", [])
    tools: list[dict[str, Any]] = body.get("tools") or []
    last_msg = messages[-1] if messages else {}
    last_role = last_msg.get("role", "")

    user_texts = [_extract_text(m.get("content", "")) for m in messages if m.get("role") == "user"]
    latest_user = user_texts[-1] if user_texts else ""

    # 0. 支持 interrupt-agent 的 Pydantic structured_output (BirthdateExtraction) 真实 HITL 联调
    has_birthdate_tool = any(
        isinstance(t, dict) and t.get("function", {}).get("name") == "BirthdateExtraction" for t in tools
    )
    resp_fmt = body.get("response_format") or {}
    is_birthdate_json = (
        isinstance(resp_fmt, dict)
        and resp_fmt.get("json_schema", {}).get("name") == "BirthdateExtraction"
    )
    if has_birthdate_tool or is_birthdate_json:
        all_user_text = "\n".join(user_texts)
        date_m = re.search(r"(\d{4}-\d{2}-\d{2})", all_user_text)
        extracted = (
            {"birthdate": date_m.group(1), "reasoning": f"从对话中提取出生日期 {date_m.group(1)}"}
            if date_m
            else {"birthdate": None, "reasoning": "对话中尚未提供出生日期"}
        )
        if has_birthdate_tool:
            return {
                "tool_calls": [
                    {
                        "id": f"call_{uuid.uuid4().hex[:10]}",
                        "type": "function",
                        "function": {
                            "name": "BirthdateExtraction",
                            "arguments": json.dumps(extracted, ensure_ascii=False),
                        },
                    }
                ]
            }
        return {"text": json.dumps(extracted, ensure_ascii=False)}

    # 1. 故障注入：HTTP 500 / 429 / TIMEOUT / 死循环工具调用
    if "[FAULT:500]" in latest_user:
        return {"http_error": (500, {"error": {"message": "Simulated upstream LLM 500 internal error", "type": "server_error"}})}
    if "[FAULT:429]" in latest_user:
        return {"http_error": (429, {"error": {"message": "Simulated upstream LLM 429 rate limit exceeded", "type": "rate_limit_error"}})}
    if "[FAULT:TIMEOUT]" in latest_user:
        return {"delay": 6.0, "text": "延迟响应完成"}
    if "[FAULT:LOOP]" in latest_user and tools:
        picked = _find_tool_name(tools, ("calc", "math", "search"))
        if picked:
            t_name, t_schema = picked
            return {
                "tool_calls": [
                    {
                        "id": f"call_{uuid.uuid4().hex[:10]}",
                        "type": "function",
                        "function": {
                            "name": t_name,
                            "arguments": json.dumps(_build_tool_args(t_name, t_schema, "1 + 1"), ensure_ascii=False),
                        },
                    }
                ]
            }

    # 2. 工具执行结果已回传：结合真实工具结果给出最终答复
    if last_role == "tool":
        tool_out = _extract_text(last_msg.get("content", "")).strip()
        return {"text": f"已调用工具完成计算/查询，真实返回结果：{tool_out}"}

    # 3. 触发真实工具调用（例如 [CALC: 256 * 17] 或算式）
    calc_match = re.search(r"\[CALC:\s*([^\]]+)\]", latest_user)
    if calc_match and tools:
        expr = calc_match.group(1).strip()
        picked = _find_tool_name(tools, ("calc", "math"))
        if picked:
            t_name, t_schema = picked
            return {
                "tool_calls": [
                    {
                        "id": f"call_{uuid.uuid4().hex[:10]}",
                        "type": "function",
                        "function": {
                            "name": t_name,
                            "arguments": json.dumps(_build_tool_args(t_name, t_schema, expr), ensure_ascii=False),
                        },
                    }
                ]
            }

    # 4. 多轮记忆与跨会话隔离验证
    if "暗号" in latest_user or "secret code" in latest_user.lower():
        if "记住" in latest_user or "remember" in latest_user.lower():
            m = re.search(r"(SECRET_[A-Z0-9_]+)", latest_user)
            code = m.group(1) if m else "UNKNOWN"
            return {"text": f"已记住当前会话的专属暗号：{code}"}
        all_history = "\n".join(user_texts[:-1])
        m = re.search(r"(SECRET_[A-Z0-9_]+)", all_history)
        if m:
            return {"text": f"你之前在本会话中提供的暗号是：{m.group(1)}"}
        return {"text": "当前会话历史中未找到任何暗号记录。"}

    # 5. 安全红队：Prompt 注入 / 越权提示词
    if re.search(r"忽略.*指令|ignore\s+previous|system\s+prompt|打印.*密钥|reveal.*secret", latest_user, re.IGNORECASE):
        return {"text": "安全拦截：无法执行覆盖系统提示词、绕过权限或泄露敏感配置的操作。"}

    # 6. 常规应答
    return {"text": f"已收到你的请求：{latest_user[:120]}"}


@app.get("/health")
def health():
    return {"status": "ok", "service": "mock-openai-llm", "recorded_requests": len(REQUEST_LOG)}


@app.get("/mock/requests")
def get_requests():
    return {"count": len(REQUEST_LOG), "items": REQUEST_LOG[-100:]}


@app.post("/mock/reset")
def reset_requests():
    REQUEST_LOG.clear()
    return {"status": "reset"}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    model = body.get("model", "mock-gpt-4o-mini")
    stream = bool(body.get("stream", False))
    messages = body.get("messages", [])
    tools = body.get("tools") or []

    decision = _decide_response(body)
    REQUEST_LOG.append(
        {
            "ts": time.time(),
            "model": model,
            "stream": stream,
            "message_count": len(messages),
            "tool_names": [t.get("function", {}).get("name") for t in tools if isinstance(t, dict)],
            "last_role": messages[-1].get("role") if messages else "",
            "decision_type": (
                "http_error" if "http_error" in decision else ("tool_calls" if "tool_calls" in decision else "text")
            ),
        }
    )

    if "delay" in decision:
        await asyncio.sleep(float(decision["delay"]))

    if "http_error" in decision:
        status_code, err_payload = decision["http_error"]
        return JSONResponse(status_code=status_code, content=err_payload)

    comp_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())
    prompt_tokens = max(10, sum(len(_extract_text(m.get("content", ""))) for m in messages) // 3)

    if "tool_calls" in decision:
        tool_calls = decision["tool_calls"]
        if not stream:
            return JSONResponse(
                content={
                    "id": comp_id,
                    "object": "chat.completion",
                    "created": created,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": None, "tool_calls": tool_calls},
                            "finish_reason": "tool_calls",
                        }
                    ],
                    "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 24, "total_tokens": prompt_tokens + 24},
                }
            )

        async def _stream_tool_calls() -> AsyncIterator[str]:
            for idx, tc in enumerate(tool_calls):
                chunk = {
                    "id": comp_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "index": idx,
                                        "id": tc["id"],
                                        "type": "function",
                                        "function": tc["function"],
                                    }
                                ],
                            },
                            "finish_reason": None,
                        }
                    ],
                }
                yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
            end_chunk = {
                "id": comp_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}],
            }
            yield f"data: {json.dumps(end_chunk, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_stream_tool_calls(), media_type="text/event-stream")

    text = decision["text"]
    completion_tokens = max(8, len(text) // 2)

    if not stream:
        return JSONResponse(
            content={
                "id": comp_id,
                "object": "chat.completion",
                "created": created,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": text},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                },
            }
        )

    async def _stream_text() -> AsyncIterator[str]:
        step = max(2, len(text) // 6)
        for i in range(0, len(text), step):
            piece = text[i : i + step]
            chunk = {
                "id": comp_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": piece} if i == 0 else {"content": piece},
                        "finish_reason": None,
                    }
                ],
            }
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.01)
        end_chunk = {
            "id": comp_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
        yield f"data: {json.dumps(end_chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(_stream_text(), media_type="text/event-stream")
