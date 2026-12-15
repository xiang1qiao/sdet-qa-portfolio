"""
项目二：容器化电商全链路被测系统（FastAPI + MySQL 8 + Redis 7 + Web Storefront UI）

特性：
1. 完整电商主链路：登录 -> 商品列表/搜索/详情 -> 购物车增删改 -> 幂等下单与乐观锁扣库存 -> 模拟支付 -> 取消订单与库存回滚。
2. 内置可复现的性能与并发实验开关（仅供本地测试/压测对比使用）：
   - GET/POST /api/debug/config 可切换 slow_query_mode（模拟无索引全表扫描+禁用缓存 vs 联合索引+Redis缓存）
     和 safe_stock_lock（原子乐观锁 WHERE stock >= qty vs 非原子先读后写）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import queue
import secrets
import time
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

import jwt
import pymysql
import redis
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

DB_HOST = os.getenv("MALL_DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("MALL_DB_PORT", "23306"))
DB_USER = os.getenv("MALL_DB_USER", "root")
DB_PASSWORD = os.getenv("MALL_DB_PASSWORD", "root123456")
DB_NAME = os.getenv("MALL_DB_NAME", "mall_qa")

REDIS_HOST = os.getenv("MALL_REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("MALL_REDIS_PORT", "26379"))

JWT_SECRET = os.getenv("MALL_JWT_SECRET", "mall-qa-local-secret-key-2026-secure-32b")
JWT_ALG = "HS256"
STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Mall E-Commerce SUT", version="1.0.0")
rds = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

# 性能与并发调优对比实验开关
PERF_FLAGS: dict[str, bool] = {
    "slow_query_mode": os.getenv("MALL_SLOW_QUERY_MODE", "false").lower() == "true",
    "safe_stock_lock": os.getenv("MALL_SAFE_STOCK_LOCK", "true").lower() == "true",
}


def ok(data: Any = None, msg: str = "success") -> JSONResponse:
    return JSONResponse(status_code=200, content={"code": 200, "msg": msg, "data": data})


def err(code: int, msg: str, http_status: int = 200) -> JSONResponse:
    return JSONResponse(status_code=http_status, content={"code": code, "msg": msg, "data": None})


def _verify_pwd(raw: str, stored: str) -> bool:
    if stored.startswith("seed_plain:"):
        return hmac.compare_digest(raw, stored.split("seed_plain:", 1)[1])
    if stored.startswith("pbkdf2$"):
        _, salt, expected = stored.split("$", 2)
        dk = hashlib.pbkdf2_hmac("sha256", raw.encode(), salt.encode(), 50_000)
        return hmac.compare_digest(dk.hex(), expected)
    return False


def _hash_pwd(raw: str) -> str:
    salt = secrets.token_hex(12)
    dk = hashlib.pbkdf2_hmac("sha256", raw.encode(), salt.encode(), 50_000)
    return f"pbkdf2${salt}${dk.hex()}"


_MALL_DB_POOL: queue.LifoQueue = queue.LifoQueue(maxsize=32)


def _new_mall_conn():
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )


@contextmanager
def db_cursor():
    try:
        conn = _MALL_DB_POOL.get_nowait()
        conn.ping(reconnect=True)
    except Exception:
        conn = _new_mall_conn()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        try:
            _MALL_DB_POOL.put_nowait(conn)
        except queue.Full:
            conn.close()


def _serialize_decimals(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _serialize_decimals(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize_decimals(x) for x in obj]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


def _auth_user(authorization: Optional[str]) -> Optional[dict[str, Any]]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except jwt.InvalidTokenError:
        return None
    with db_cursor() as cur:
        cur.execute("SELECT id, username, nickname, status FROM mall_users WHERE id=%s AND status=1", (claims["uid"],))
        return cur.fetchone()


class LoginReq(BaseModel):
    username: str
    password: str


class CartAddReq(BaseModel):
    product_id: int
    quantity: int = Field(default=1)


class CartUpdateReq(BaseModel):
    quantity: int


class OrderCreateReq(BaseModel):
    product_ids: Optional[list[int]] = None
    idempotency_key: Optional[str] = None


class DebugConfigReq(BaseModel):
    slow_query_mode: Optional[bool] = None
    safe_stock_lock: Optional[bool] = None


class SeedBulkReq(BaseModel):
    count: int = Field(default=3000, ge=100, le=20000)


@app.get("/")
def index_page():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    with db_cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        cur.fetchone()
    rds.ping()
    return {"status": "ok", "service": "mall-sut", "flags": PERF_FLAGS}


@app.get("/api/debug/config")
def get_debug_config():
    return ok(PERF_FLAGS)


@app.post("/api/debug/config")
def update_debug_config(req: DebugConfigReq):
    if req.slow_query_mode is not None:
        PERF_FLAGS["slow_query_mode"] = req.slow_query_mode
    if req.safe_stock_lock is not None:
        PERF_FLAGS["safe_stock_lock"] = req.safe_stock_lock
    try:
        for key in rds.scan_iter("mall:products:*"):
            rds.delete(key)
    except Exception:
        pass
    return ok(PERF_FLAGS, msg="perf flags updated")


@app.post("/api/debug/seed-catalog")
def seed_bulk_catalog(req: SeedBulkReq):
    """压测前置造数：向 mall_products 写入批量测试商品，使无索引扫描与索引+缓存差异真实可测。"""
    with db_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS cnt FROM mall_products WHERE sku_code LIKE 'SKU-PERF-%'")
        existing = int(cur.fetchone()["cnt"])
        if existing >= req.count:
            return ok({"existing": existing, "inserted": 0})
        to_insert = req.count - existing
        categories = ["electronics", "books", "home", "sports", "fashion"]
        batch = []
        for idx in range(existing + 1, existing + to_insert + 1):
            cat = categories[idx % len(categories)]
            batch.append(
                (
                    f"SKU-PERF-{idx:06d}",
                    f"压测商品_{cat}_{idx}",
                    cat,
                    f"商品详细说明_{idx}_性能基准测试专用描述字段_{cat}_标准包装",
                    Decimal(f"{(idx % 500) + 19}.90"),
                    50,
                    "ON_SALE",
                )
            )
            if len(batch) >= 500:
                cur.executemany(
                    "INSERT IGNORE INTO mall_products (sku_code, name, category, description, price, stock, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    batch,
                )
                batch.clear()
        if batch:
            cur.executemany(
                "INSERT IGNORE INTO mall_products (sku_code, name, category, description, price, stock, status) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                batch,
            )
    try:
        for key in rds.scan_iter("mall:products:*"):
            rds.delete(key)
    except Exception:
        pass
    return ok({"inserted": to_insert, "total_perf_rows": req.count})


@app.post("/api/auth/login")
def login(req: LoginReq):
    with db_cursor() as cur:
        cur.execute(
            "SELECT id, username, nickname, password_hash, status FROM mall_users WHERE username=%s",
            (req.username.strip(),),
        )
        user = cur.fetchone()
    if not user or not _verify_pwd(req.password, user["password_hash"]):
        return err(401, "用户名或密码错误")
    if user["status"] != 1:
        return err(403, "账号已被禁用")
    now = int(time.time())
    token = jwt.encode(
        {"uid": user["id"], "sub": user["username"], "iat": now, "exp": now + 7200},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )
    return ok(
        {
            "token": token,
            "user": {"id": user["id"], "username": user["username"], "nickname": user["nickname"]},
        },
        msg="登录成功",
    )


@app.get("/api/products")
def list_products(
    category: Optional[str] = None,
    keyword: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=12, ge=1, le=50),
    include_off_sale: bool = False,
):
    cache_key = f"mall:products:{category or ''}:{keyword or ''}:{page}:{size}:{int(include_off_sale)}"
    if not PERF_FLAGS["slow_query_mode"]:
        cached = rds.get(cache_key)
        if cached:
            return ok(json.loads(cached))

    offset = (page - 1) * size
    with db_cursor() as cur:
        if PERF_FLAGS["slow_query_mode"]:
            # 模拟典型线上慢查询：禁用索引 + 对无索引大文本字段做前导模糊与 filesort
            clauses = ["1=1"]
            params: list[Any] = []
            if not include_off_sale:
                clauses.append("status = 'ON_SALE'")
            if category:
                clauses.append("LOWER(category) = LOWER(%s)")
                params.append(category)
            if keyword:
                clauses.append("(name LIKE %s OR description LIKE %s)")
                params.extend([f"%{keyword}%", f"%{keyword}%"])
            where_sql = " AND ".join(clauses)
            cur.execute(
                f"SELECT COUNT(*) AS cnt FROM mall_products IGNORE INDEX (idx_cat_status_price, idx_name) WHERE {where_sql}",
                params,
            )
            total = int(cur.fetchone()["cnt"])
            cur.execute(
                f"SELECT id, sku_code, name, category, description, price, stock, status "
                f"FROM mall_products IGNORE INDEX (idx_cat_status_price, idx_name) "
                f"WHERE {where_sql} ORDER BY SHA2(description, 256) DESC LIMIT %s OFFSET %s",
                params + [size, offset],
            )
            items = cur.fetchall()
        else:
            clauses = ["1=1"]
            params = []
            if not include_off_sale:
                clauses.append("status = 'ON_SALE'")
            if category:
                clauses.append("category = %s")
                params.append(category)
            if keyword:
                clauses.append("name LIKE %s")
                params.append(f"%{keyword}%")
            where_sql = " AND ".join(clauses)
            cur.execute(f"SELECT COUNT(*) AS cnt FROM mall_products WHERE {where_sql}", params)
            total = int(cur.fetchone()["cnt"])
            cur.execute(
                f"SELECT id, sku_code, name, category, description, price, stock, status "
                f"FROM mall_products WHERE {where_sql} ORDER BY id ASC LIMIT %s OFFSET %s",
                params + [size, offset],
            )
            items = cur.fetchall()

    result = {"items": _serialize_decimals(items), "total": total, "page": page, "size": size}
    if not PERF_FLAGS["slow_query_mode"]:
        rds.setex(cache_key, 15, json.dumps(result, ensure_ascii=False))
    return ok(result)


@app.get("/api/products/{product_id}")
def get_product(product_id: int):
    with db_cursor() as cur:
        cur.execute(
            "SELECT id, sku_code, name, category, description, price, stock, status FROM mall_products WHERE id=%s",
            (product_id,),
        )
        item = cur.fetchone()
    if not item:
        return err(404, "商品不存在")
    return ok(_serialize_decimals(item))


@app.get("/api/cart")
def get_cart(authorization: Optional[str] = Header(default=None)):
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT c.id, c.product_id, c.quantity, p.name, p.sku_code, p.price, p.stock, p.status
            FROM mall_cart_items c
            INNER JOIN mall_products p ON c.product_id = p.id
            WHERE c.user_id = %s
            ORDER BY c.id ASC
            """,
            (user["id"],),
        )
        rows = cur.fetchall()
    total_amount = Decimal("0.00")
    for r in rows:
        sub = Decimal(str(r["price"])) * int(r["quantity"])
        r["subtotal"] = float(sub)
        total_amount += sub
    return ok({"items": _serialize_decimals(rows), "total_amount": float(total_amount)})


@app.post("/api/cart/items")
def add_to_cart(req: CartAddReq, authorization: Optional[str] = Header(default=None)):
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    if req.quantity <= 0 or req.quantity > 99:
        return err(400, "购买数量必须在 1 到 99 之间")
    with db_cursor() as cur:
        cur.execute("SELECT id, name, stock, status FROM mall_products WHERE id=%s", (req.product_id,))
        prod = cur.fetchone()
        if not prod:
            return err(404, "商品不存在")
        if prod["status"] != "ON_SALE":
            return err(400, "该商品已下架，无法加入购物车")
        cur.execute(
            "SELECT id, quantity FROM mall_cart_items WHERE user_id=%s AND product_id=%s",
            (user["id"], req.product_id),
        )
        existing = cur.fetchone()
        new_qty = (existing["quantity"] if existing else 0) + req.quantity
        if new_qty > prod["stock"]:
            return err(400, f"库存不足，当前剩余库存 {prod['stock']}")
        if existing:
            cur.execute("UPDATE mall_cart_items SET quantity=%s WHERE id=%s", (new_qty, existing["id"]))
        else:
            cur.execute(
                "INSERT INTO mall_cart_items (user_id, product_id, quantity) VALUES (%s, %s, %s)",
                (user["id"], req.product_id, new_qty),
            )
    return ok({"product_id": req.product_id, "quantity": new_qty}, msg="已加入购物车")


@app.put("/api/cart/items/{product_id}")
def update_cart_item(product_id: int, req: CartUpdateReq, authorization: Optional[str] = Header(default=None)):
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    if req.quantity <= 0 or req.quantity > 99:
        return err(400, "购买数量必须在 1 到 99 之间")
    with db_cursor() as cur:
        cur.execute("SELECT stock, status FROM mall_products WHERE id=%s", (product_id,))
        prod = cur.fetchone()
        if not prod or prod["status"] != "ON_SALE":
            return err(400, "商品不存在或已下架")
        if req.quantity > prod["stock"]:
            return err(400, f"库存不足，当前剩余库存 {prod['stock']}")
        cur.execute(
            "UPDATE mall_cart_items SET quantity=%s WHERE user_id=%s AND product_id=%s",
            (req.quantity, user["id"], product_id),
        )
        if cur.rowcount == 0:
            return err(404, "购物车中无该商品")
    return ok({"product_id": product_id, "quantity": req.quantity}, msg="数量已更新")


@app.delete("/api/cart/items/{product_id}")
def remove_cart_item(product_id: int, authorization: Optional[str] = Header(default=None)):
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    with db_cursor() as cur:
        cur.execute("DELETE FROM mall_cart_items WHERE user_id=%s AND product_id=%s", (user["id"], product_id))
    return ok(msg="已移除")


@app.post("/api/orders")
def create_order(
    req: OrderCreateReq,
    authorization: Optional[str] = Header(default=None),
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
):
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    idem_key = req.idempotency_key or x_idempotency_key

    with db_cursor() as cur:
        if idem_key:
            cur.execute("SELECT id, order_no, total_amount, status FROM mall_orders WHERE idempotency_key=%s", (idem_key,))
            dup = cur.fetchone()
            if dup:
                return err(409, f"重复提交订单，原订单号: {dup['order_no']}")

        if req.product_ids:
            placeholders = ",".join(["%s"] * len(req.product_ids))
            cur.execute(
                f"""
                SELECT c.product_id, c.quantity, p.name, p.price, p.stock, p.status
                FROM mall_cart_items c
                INNER JOIN mall_products p ON c.product_id = p.id
                WHERE c.user_id=%s AND c.product_id IN ({placeholders})
                """,
                [user["id"], *req.product_ids],
            )
        else:
            cur.execute(
                """
                SELECT c.product_id, c.quantity, p.name, p.price, p.stock, p.status
                FROM mall_cart_items c
                INNER JOIN mall_products p ON c.product_id = p.id
                WHERE c.user_id=%s
                """,
                (user["id"],),
            )
        cart_rows = cur.fetchall()
        if not cart_rows:
            return err(400, "购物车为空，无法下单")

        total_amount = Decimal("0.00")
        for row in cart_rows:
            if row["status"] != "ON_SALE":
                return err(400, f"商品[{row['name']}]已下架，无法下单")
            qty = int(row["quantity"])
            if PERF_FLAGS["safe_stock_lock"]:
                # 原子乐观锁扣减库存，彻底杜绝并发超卖
                cur.execute(
                    "UPDATE mall_products SET stock = stock - %s WHERE id=%s AND status='ON_SALE' AND stock >= %s",
                    (qty, row["product_id"], qty),
                )
                if cur.rowcount == 0:
                    raise HTTPException(status_code=409, detail=f"商品[{row['name']}]库存不足")
            else:
                # 故意保留的缺陷分支（供并发超卖复现实验使用）：先读后写无原子保护
                cur.execute("SELECT stock FROM mall_products WHERE id=%s", (row["product_id"],))
                current_stock = int(cur.fetchone()["stock"])
                if current_stock < qty:
                    raise HTTPException(status_code=409, detail=f"商品[{row['name']}]库存不足")
                time.sleep(0.03)
                cur.execute("UPDATE mall_products SET stock = %s WHERE id=%s", (current_stock - qty, row["product_id"]))

            total_amount += Decimal(str(row["price"])) * qty

        order_no = f"ORD{int(time.time() * 1000)}{secrets.token_hex(3).upper()}"
        cur.execute(
            "INSERT INTO mall_orders (order_no, user_id, idempotency_key, total_amount, status) "
            "VALUES (%s, %s, %s, %s, 'PENDING_PAY')",
            (order_no, user["id"], idem_key, total_amount),
        )
        order_id = cur.lastrowid
        for row in cart_rows:
            sub = Decimal(str(row["price"])) * int(row["quantity"])
            cur.execute(
                """
                INSERT INTO mall_order_items (order_id, product_id, product_name, unit_price, quantity, subtotal)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (order_id, row["product_id"], row["name"], row["price"], row["quantity"], sub),
            )
            cur.execute("DELETE FROM mall_cart_items WHERE user_id=%s AND product_id=%s", (user["id"], row["product_id"]))

    # 清除商品列表缓存以保证库存展示及时一致
    try:
        for key in rds.scan_iter("mall:products:*"):
            rds.delete(key)
    except Exception:
        pass
    return ok({"order_id": order_id, "order_no": order_no, "total_amount": float(total_amount), "status": "PENDING_PAY"}, msg="下单成功")


@app.post("/api/orders/direct")
def create_direct_order(
    req: CartAddReq,
    authorization: Optional[str] = Header(default=None),
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
):
    """直购/秒杀下单接口：专门用于压测与并发抢购库存一致性验证。"""
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    if req.quantity <= 0 or req.quantity > 99:
        return err(400, "数量非法")

    with db_cursor() as cur:
        if x_idempotency_key:
            cur.execute("SELECT order_no FROM mall_orders WHERE idempotency_key=%s", (x_idempotency_key,))
            if cur.fetchone():
                return err(409, "请勿重复提交订单")

        cur.execute("SELECT id, name, price, stock, status FROM mall_products WHERE id=%s", (req.product_id,))
        prod = cur.fetchone()
        if not prod:
            return err(404, "商品不存在")
        if prod["status"] != "ON_SALE":
            return err(400, "商品已下架")

        if PERF_FLAGS["safe_stock_lock"]:
            cur.execute(
                "UPDATE mall_products SET stock = stock - %s WHERE id=%s AND stock >= %s",
                (req.quantity, req.product_id, req.quantity),
            )
            if cur.rowcount == 0:
                return err(409, "库存不足，抢购失败")
        else:
            if int(prod["stock"]) < req.quantity:
                return err(409, "库存不足，抢购失败")
            time.sleep(0.03)
            cur.execute("UPDATE mall_products SET stock = %s WHERE id=%s", (int(prod["stock"]) - req.quantity, req.product_id))

        total_amount = Decimal(str(prod["price"])) * req.quantity
        order_no = f"SEC{int(time.time() * 1000)}{secrets.token_hex(3).upper()}"
        cur.execute(
            "INSERT INTO mall_orders (order_no, user_id, idempotency_key, total_amount, status) "
            "VALUES (%s, %s, %s, %s, 'PENDING_PAY')",
            (order_no, user["id"], x_idempotency_key, total_amount),
        )
        order_id = cur.lastrowid
        cur.execute(
            "INSERT INTO mall_order_items (order_id, product_id, product_name, unit_price, quantity, subtotal) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (order_id, prod["id"], prod["name"], prod["price"], req.quantity, total_amount),
        )
    return ok({"order_id": order_id, "order_no": order_no, "total_amount": float(total_amount), "status": "PENDING_PAY"}, msg="下单成功")


@app.get("/api/orders")
def list_orders(authorization: Optional[str] = Header(default=None)):
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    with db_cursor() as cur:
        cur.execute(
            "SELECT id, order_no, total_amount, status, created_at FROM mall_orders WHERE user_id=%s ORDER BY id DESC LIMIT 50",
            (user["id"],),
        )
        orders = cur.fetchall()
        for o in orders:
            cur.execute(
                "SELECT product_id, product_name, unit_price, quantity, subtotal FROM mall_order_items WHERE order_id=%s",
                (o["id"],),
            )
            o["items"] = cur.fetchall()
    return ok(_serialize_decimals(orders))


@app.post("/api/orders/{order_no}/pay")
def pay_order(order_no: str, authorization: Optional[str] = Header(default=None)):
    """本地模拟支付渠道（仅限本地测试环境状态机流转验证）。"""
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    with db_cursor() as cur:
        cur.execute("SELECT id, status FROM mall_orders WHERE order_no=%s AND user_id=%s", (order_no, user["id"]))
        order = cur.fetchone()
        if not order:
            return err(404, "订单不存在")
        if order["status"] != "PENDING_PAY":
            return err(400, f"当前订单状态[{order['status']}]不允许支付")
        cur.execute("UPDATE mall_orders SET status='PAID' WHERE id=%s AND status='PENDING_PAY'", (order["id"],))
    return ok({"order_no": order_no, "status": "PAID"}, msg="模拟支付成功")


@app.post("/api/orders/{order_no}/cancel")
def cancel_order(order_no: str, authorization: Optional[str] = Header(default=None)):
    user = _auth_user(authorization)
    if not user:
        return err(401, "请先登录")
    with db_cursor() as cur:
        cur.execute("SELECT id, status FROM mall_orders WHERE order_no=%s AND user_id=%s", (order_no, user["id"]))
        order = cur.fetchone()
        if not order:
            return err(404, "订单不存在")
        if order["status"] != "PENDING_PAY":
            return err(400, f"当前订单状态[{order['status']}]不允许取消")
        cur.execute("UPDATE mall_orders SET status='CANCELLED' WHERE id=%s AND status='PENDING_PAY'", (order["id"],))
        if cur.rowcount == 0:
            return err(409, "订单状态已变更，取消失败")
        cur.execute("SELECT product_id, quantity FROM mall_order_items WHERE order_id=%s", (order["id"],))
        for item in cur.fetchall():
            cur.execute("UPDATE mall_products SET stock = stock + %s WHERE id=%s", (item["quantity"], item["product_id"]))
    try:
        for key in rds.scan_iter("mall:products:*"):
            rds.delete(key)
    except Exception:
        pass
    return ok({"order_no": order_no, "status": "CANCELLED"}, msg="订单已取消并回滚库存")


@app.exception_handler(HTTPException)
def http_exc_handler(_, exc: HTTPException):
    return err(exc.status_code, str(exc.detail), http_status=200)
