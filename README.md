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
- 两个产物都会把源码目录 `skills/` 复制到执行目录同级；开发态自动读取工程 `skills/`，冻结态自动读取可执行文件同级 `skills/`，也可通过 `SKILLS_DIR` 显式覆盖。
- 当前内置 `skills/monitoring-expert/`，包含容量规划、性能分析、监控告警等只读参考资料。

## Skill 与业务工具

- core 只提供通用 `list_skills` / `read_skill` 能力，不内置任何容量业务逻辑。
- 业务文件通过配置化 HTTP Tool 读取；`TOOL_CONFIG_PATH` 指向 JSON 白名单配置，`forward_context_headers=true` 时自动透传 `X-User-Id`、`X-Tenant-Id`、`X-Session-Id`、`X-Run-Id`。
- HTTP 鉴权 Header 由 `headers_env` 映射到环境变量，密钥只存在运行环境，不写入源码或日志。

架构详见 [ARCHITECTURE.md](ARCHITECTURE.md)，工程规范见 [AGENTS.md](AGENTS.md)。

## 功能实现阶段新增能力

- **多轮上下文**：`agent_message` / `agent_context_summary` 持久化，按 token 预算自动摘要（`CONTEXT_WINDOW_TOKENS`、`CONTEXT_SUMMARY_TRIGGER_TOKENS`）。
- **运行事件与恢复**：`agent_run_event` 完整落库，`resume?after_seq_no=` 支持重启后回放；重启时中断的 `running` 标记失败（`RUN_INTERRUPTED`），`paused_approval` 可继续审批。
- **审批闭环**：`agent_approval` 支持多审批项、幂等、冲突 409、过期 409（`APPROVAL_TTL_SEC`）、审计留痕；全部决策集齐后恢复 SSE。
- **执行器增强**：取消调用 `result.cancel()` 并清理；模型错误分类与有限重试（`MODEL_MAX_RETRIES`、`MODEL_RETRY_BACKOFF_MS`）；工具输出统一截断。
- **真实工具**：server 配置化 HTTP Tool（`TOOL_CONFIG_PATH` 白名单）；client 白名单文件读写/删除与受控命令（`ALLOWED_COMMANDS`，禁 shell 元字符）；按 user/tenant/session 隔离工作区。
- **限流与预算**：`MAX_CONCURRENT_RUNS_PER_USER`、`MAX_CONCURRENT_RUNS_GLOBAL`、`MAX_TOOL_CALLS_PER_RUN`；超限返回 429。
- **健康检查**：`/health` 检查数据库可达性，不可达返回 503。
- **可观测性**：结构化日志、进程内指标、审计脱敏（`api_key/token/secret/password` 等掩码为 `***`）。
- **MCP**：`TOOL_CONFIG_PATH` 中 `mcp_servers` 配置，白名单过滤 + 审批策略，经 `Agent.mcp_servers` 装配。

迁移版本：V1 初始表、V2 上下文/事件/摘要、V3 审批/工具执行/审计（MySQL 与 SQLite 同号对齐）。
