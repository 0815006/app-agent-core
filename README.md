# app-agent-core

通用智能体核心底座（Python 3.12 / uv / FastAPI / openai-agents），一套代码双模式运行：

- `RUNTIME_MODE=server`：服务端部署，监听 127.0.0.1，校验 `X-Internal-Token` 并透传 `X-User-Id`/`X-Tenant-Id`，MySQL 存储。
- `RUNTIME_MODE=client`：桌面客户端内嵌（PyInstaller --onedir），校验一次性 `AGENT_CORE_TOKEN`，SQLite 存储（路径由宿主传入）。

## 快速开始

```powershell
uv sync --group dev            # 安装依赖（锁定 uv.lock）
uv run pytest -v               # 全量单测
uv run ruff check src tests    # Lint
uv run pyright src tests       # 类型检查
```

复制 `.env.example` 为 `.env` 后按需配置（严禁提交真实密钥）。启动：`uv run python -m app_agent_core.main`。

## 协议契约

HTTP + SSE，7 类事件 `thinking / tool_call / tool_result / approval / message / error / done`，公共信封 `session_id / run_id / seq_no / timestamp(UTC 毫秒)`。端点：`/health`、`POST /api/v1/sessions`、`POST /api/v1/runs/stream`、`POST /api/v1/runs/{run_id}/cancel`、`POST /api/v1/runs/{run_id}/approval`、`GET /api/v1/runs/{run_id}/resume`。

## 打包

- Windows 客户端：`powershell -File deploy/build-core-win.ps1` → `bin/core/win/app-agent-core/`
- Linux 服务端：`bash deploy/build-core-linux.sh` → `bin/core/linux/`

架构详见 [ARCHITECTURE.md](ARCHITECTURE.md)，工程规范见 [AGENTS.md](AGENTS.md)。
