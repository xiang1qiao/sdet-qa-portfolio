$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$env:COMPATIBLE_API_KEY = "mock-local-api-key"
$env:COMPATIBLE_BASE_URL = "http://127.0.0.1:8085/v1"
$env:COMPATIBLE_MODEL = "mock-gpt-4o-mini"
$env:AUTH_SECRET = "agent-qa-bearer-secret-2026"
$env:AGENT_RECURSION_LIMIT = "8"
$env:DATABASE_TYPE = "sqlite"
$env:SQLITE_DB_PATH = "$root\agent_checkpoints.db"
$env:HOST = "127.0.0.1"
$env:PORT = "8084"
$env:LOG_LEVEL = "INFO"
$env:PYTHONPATH = "$root\sut-agent-service-toolkit\src"

Set-Location "$root\sut-agent-service-toolkit"
& "$root\.venv-sut\Scripts\python.exe" -u src\run_service.py
