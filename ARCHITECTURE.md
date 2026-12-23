# app-agent-core 顶层架构设计

> 通用智能体核心服务（Python 3.12 / `uv` / FastAPI / OpenAI Agents SDK）。本文档为基线架构设计，公共协议与迁移通则见根 [AGENTS.md](../AGENTS.md)。

## 定位

独立的通用智能体底座：提供统一的 Agent 循环、上下文管理、双模式工具注册表与 SSE 流式事件协议。
不含任何具体业务（如容量指挥官）逻辑与用户资料管理，业务能力通过工具配置注入，用户归属通过 `user_id` 逻辑关联。

## 运行模式

| 模式 | 启动方式与鉴权 | 工具集（手脚） | 安全守卫 |
| --- | --- | --- | --- |
| `server` | 服务端独立部署，监听 `127.0.0.1`；校验 `java-caption-server` 内部 Token 与透传 `user_id` | 配置化业务工具（HTTP Tool/MCP）、只读知识库、隔离沙箱工作区 | 按 `user_id/tenant_id/session_id` 隔离工作目录；禁宿主机 Shell；并发限流与超时 |
| `client` | 由 `app-caption-client` 以 PyInstaller (`--onedir`) 内嵌拉起，监听 `127.0.0.1:动态端口`；校验一次性 `AGENT_CORE_TOKEN` | 用户授权本机工作区读写、本机受控命令、本地 MCP | 白名单路径防穿越；高危参数拦截；写/删/执行命令发 `approval` 待确认 |

通过 `RUNTIME_MODE=server|client` 环境变量区分，启动时动态加载对应工具集。

## SDK 选型（已定：openai-agents）

- **首选 `openai-agents`**：纯 Python 轻量框架，无内嵌 CLI 二进制，PyInstaller 打包体积与进程并发可控；`Agent` / `Tool` / `Handoff` / `Guardrail` / `Session` / `Tracing` 抽象通用，模型端点路由灵活。
- **防锁死设计**：`runtime/` 适配层完全隔离厂商 SDK，对外仅暴露统一 SSE 与 HTTP 契约；未来如需扩展其他 SDK 仅在 `runtime/` 新增执行器。

## 标准 Python 工程结构

```text
app-agent-core/
├── .python-version         # 锁定 Python 3.12
├── pyproject.toml          # PEP 621 / PEP 735 依赖声明与分组隔离
├── uv.lock                 # 冻结依赖锁文件（入库禁止手改）
├── migrations/
│   ├── mysql/              # V1__init_agent_core.sql ...
│   └── sqlite/             # V1__init_agent_core.sql ...（与 mysql 同号对齐）
├── skills/                 # 随执行目录分发的只读 Skill 资料
├── src/
│   └── app_agent_core/
│       ├── main.py         # 应用启动入口与生命周期管理
│       ├── api/            # FastAPI 路由、内部 Token 鉴权与 SSE 事件契约
│       ├── runtime/        # openai-agents 适配层：执行、流式事件映射、取消与超时
│       ├── skills/         # Skill 发现、只读引用校验与工具注册
│       ├── tools/          # 工具注册中心：server/client 模式装配与配置化业务工具接入
│       ├── db/             # connection.py（连接池/WAL）与 migrator.py（schema_migrations）
│       └── config/         # 模式、模型配置、白名单、预算与步数限制
├── tests/                  # 单元测试与协议契约测试
└── deploy/                 # 构建与打包脚本（如 PyInstaller --onedir）
```

## 对外协议与存储边界

- **协议契约**：HTTP + SSE（`thinking / tool_call / tool_result / approval / message / error / done`），支持 `/health`、流式对话、任务取消、审批决策回传与断线恢复；时间字段统一 UTC 毫秒时间戳。
- **存储设计**：独占 `agent_core_db`（`server` → MySQL，`client` → `<userData>/db/agent_core_db.sqlite`）；通过 `user_id` 标记会话/运行归属，不碰 `caption_db` 或业务用户表。

## 演进顺序

1. 搭建标准 `src/` 工程骨架、配置中心、迁移器与最小 Agent 循环 + SSE 链路。
2. 支撑 Web 链路（`server` 模式：内部 Token 与 `user_id` 透传、沙箱隔离、取消/恢复与超时）。
3. 支撑客户端打包（`client` 模式：一次性 Token、白名单文件与命令审批流、PyInstaller `--onedir` 验证）。

## 功能实现阶段架构增量

- `runtime/context.py` + `db/context_repository.py`：上下文单一事实来源，预算摘要。
- `db/run_event_repository.py` + `runtime/recovery.py`：事件落库、重启恢复与保留清理。
- `runtime/approval.py` + `db/approval_repository.py`：审批协调器（多审批/幂等/过期/审计）。
- `runtime/errors.py`：模型错误分类与可重试判断；`runtime/budget.py`：工具调用/耗时预算。
- `runtime/tool_context.py`：ContextVar 注入用户/租户/会话/运行归属，工具按隔离工作区解析路径。
- `skills/registry.py`：开发态读取工程 `skills/`，冻结态读取可执行文件同级 `skills/`，支持 `SKILLS_DIR` 覆盖；只允许读取 Skill 根目录内文件。
- `tools/http_tool.py` / `command_runner.py` / `config_loader.py` / `mcp_registry.py`：真实工具与配置化接入；业务文件由业务后台持有，HTTP Tool 可透传用户、租户、会话与运行上下文，core 不直接读取业务存储。
- `api/ratelimit.py`：并发租约；`observability/`：日志、指标、审计、脱敏。
