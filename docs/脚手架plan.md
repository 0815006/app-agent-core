# app-agent-core 脚手架搭建实施计划

> **适用范围**：通用智能体核心底座 `app-agent-core` 的工程脚手架初始化（双模式 `RUNTIME_MODE=server|client`）。
> **上级依据**：集合根 [AGENTS.md](../../AGENTS.md)、本工程 [AGENTS.md](../AGENTS.md)、本工程 [ARCHITECTURE.md](../ARCHITECTURE.md)。
> **状态**：待执行（脚手架阶段，不含任何容量指挥官等具体业务逻辑）。

---

## 一、目标与边界

### 1.1 脚手架目标
搭建标准 Python 3.12（`uv` + `src/` 包结构）智能体核心骨架，使之在阶段结束时具备以下可验证能力：
1. 通过 `uv` 完成依赖分组隔离（公共依赖、`server`、`client`、`dev`）与 `uv.lock` 锁定，可复现构建。
2. 完成 `agent_core_db` 的双端方言（`mysql/` 与 `sqlite/`）`V1` 迁移脚本及内置迁移器（`schema_migrations` + SHA-256 校验 + SQLite WAL/外键/超时）。
3. 落地统一 HTTP + SSE 协议契约（`/health`、会话、流式运行、取消、审批回传、断线恢复），且封装 `openai-agents`（`Runner.run_streamed` + `RunState` 中断审批）于 `runtime/` 内，不向 `api/` 外泄漏 SDK 原始类型。
4. 落地 `server` / `client` 双模式启动鉴权与最小安全守卫（`127.0.0.1` 绑定、`X-Internal-Token` / `AGENT_CORE_TOKEN`、路径穿越防卫、高危命令拦截 + `approval` 暂停）。
5. 提供 `deploy/` 规范化构建与 PyInstaller `--onedir` 打包脚本，输出至 `bin/`，并全部通过 `ruff`、`mypy`/`pyright` 与 `pytest`。

### 1.2 脚手架边界（本阶段不做）
- 不引入任何容量指挥官业务词表、业务表或专用计算逻辑。
- 不接入真实外部生产大模型密钥或生产 MCP 服务（测试与冒烟采用 Mock ModelProvider / 假流式替身）。
- 暂不集成除 `openai-agents` 外的备用 SDK 执行器（仅预留 `runtime/` 抽象接口）。

---

## 二、环境前置检查（当前宿主机探测结果）

在执行脚手架搭建前需先处理以下已发现的本机环境差异：
1. **`uv` 未在当前 `PATH` 中**：执行 `uv --version` 报错未找到；须先安装 `uv`（或将 `uv` 所在目录加入系统 `PATH`）。
2. **默认 Python 版本为 `3.11.9`**：系统要求锁定 **Python 3.12**，安装好 `uv` 后执行 `uv python install 3.12` 并通过 `.python-version` 固定 `3.12`。
3. **环境变量隔离**：开发期示例配置放 `.env.example`（严禁提交 `.env`）。

---

## 三、目标目录结构

```text
app-agent-core/
├── .python-version                         # 固定 3.12
├── .gitignore                              # 排除 .venv/ bin/ dist/ build/ *.sqlite* .env* __pycache__/ .pytest_cache/ .ruff_cache/ *.egg-info/
├── .env.example                            # 双模式配置模板（不含真实密钥）
├── pyproject.toml                          # PEP 621 / PEP 735 分组依赖 + ruff/pytest/pyright 配置
├── uv.lock                                 # uv 自动生成，严禁手改
├── README.md
├── docs/
│   └── 脚手架plan.md
├── migrations/
│   ├── mysql/
│   │   └── V1__init_agent_core.sql         # MySQL 8.4 DDL（BIGINT 毫秒时间戳、TINYINT(1)）
│   └── sqlite/
│       └── V1__init_agent_core.sql         # SQLite DDL（与 MySQL 严格同号对齐）
├── src/
│   └── app_agent_core/
│       ├── __init__.py
│       ├── main.py                         # FastAPI 入口、lifespan（迁移检查、模式装配、优雅退出）
│       ├── config/
│       │   ├── __init__.py
│       │   └── settings.py                 # Pydantic Settings：RUNTIME_MODE、DB_DIALECT、DSN、AGENT_CORE_DB_PATH、Token、白名单
│       ├── db/
│       │   ├── __init__.py
│       │   ├── connection.py               # 方言解耦连接工厂（MySQL 连接池 / SQLite PRAGMA WAL+busy_timeout+foreign_keys）
│       │   ├── migrator.py                 # Flyway 风格轻量迁移器（schema_migrations、SHA-256 校验、事务回滚阻断）
│       │   └── repositories.py             # agent_session / agent_run / agent_message_step 最小仓储
│       ├── api/
│       │   ├── __init__.py
│       │   ├── schemas.py                  # 统一 SSE 信封与 HTTP 请求/响应模型
│       │   ├── auth.py                     # server(X-Internal-Token + user_id/tenant_id) / client(AGENT_CORE_TOKEN) 鉴权依赖
│       │   ├── sse.py                      # 7 类 SSE 事件序列化与无缓冲 StreamingResponse 封装
│       │   └── routes.py                   # /health、sessions、runs/stream、cancel、approval、resume 路由
│       ├── runtime/
│       │   ├── __init__.py
│       │   ├── protocol.py                 # 内部运行态事件/中断/执行器 Protocol（隔离 SDK）
│       │   ├── manager.py                  # 活跃 Run 注册表（支持 cancel 信号、暂停 RunState 存储、seq_no 递增、断线恢复）
│       │   └── openai_executor.py          # openai-agents 适配：Runner.run_streamed、stream_events 映射、RunState 审批恢复
│       └── tools/
│           ├── __init__.py
│           ├── registry.py                 # 按 RUNTIME_MODE=server|client 动态装配工具集
│           ├── path_guard.py               # 规范化防路径穿越校验（拦截 ..、符号链接逃逸、越界绝对路径）
│           ├── server_tools.py             # server 模式骨架工具（沙箱工作区只读/配置化 HTTP Tool 占位）
│           └── client_tools.py             # client 模式骨架工具（白名单文件读写 + 受控命令，带 needs_approval 钩子）
├── tests/
│   ├── conftest.py                         # 临时 SQLite、Mock 模型执行器、双模式 TestClient 夹具
│   ├── test_migrator.py                    # V1 迁移、checksum 篡改阻断、方言同号一致性测试
│   ├── test_auth_and_modes.py              # server/client 鉴权、user_id 透传、禁止 client 无 token 访问
│   ├── test_path_guard.py                  # .. / symlink / 越界路径拦截测试
│   ├── test_sse_and_approval.py            # 7 类 SSE 事件字段、cancel、approval 暂停与恢复、resume 状态查询
│   └── test_openai_executor_adapter.py     # Runner.run_streamed 假替身事件映射与中断恢复单测
└── deploy/
    ├── pyinstaller_entry.py                # client 模式 PyInstaller 打包启动入口（读 PORT / HOST=127.0.0.1）
    ├── build-core-win.ps1                  # Windows 本地打包 PyInstaller --onedir 输出至 bin/core/win/
    └── build-core-linux.sh                 # Linux 服务端冻结依赖打包/导出清单至 bin/core/linux/
```

---

## 四、统一协议与存储契约（本脚手架锁定值）

### 4.1 HTTP 端点契约
| 端点 | 方法 | 鉴权要求 | 说明 |
| --- | --- | --- | --- |
| `/health` | `GET` | 公开（仅返回状态与 `runtime_mode`、`version`） | 宿主探活与客户端启动轮询 |
| `/api/v1/sessions` | `POST` | 必须 | 创建或获取会话（绑定 `user_id`、`tenant_id`、`workspace_key`） |
| `/api/v1/runs/stream` | `POST` | 必须 | 发起一次运行并返回 `text/event-stream`（`Cache-Control: no-cache`, `X-Accel-Buffering: no`） |
| `/api/v1/runs/{run_id}/cancel` | `POST` | 必须（校验归属 `user_id`） | 触发取消信号并更新 `agent_run.status = 'cancelled'` |
| `/api/v1/runs/{run_id}/approval` | `POST` | 必须（校验归属 `user_id`） | 提交 `{approval_id, decision: "approve"\|"reject", reason?}`，恢复 `RunState` 并返回继续的 SSE 流或状态 |
| `/api/v1/runs/{run_id}/resume` | `GET` | 必须（校验归属 `user_id`） | 支持 `after_seq_no` 查询运行态、待审批项与增量事件步骤 |

### 4.2 SSE 事件信封（固定 7 类）
- `event:` 类型固定为 `thinking` | `tool_call` | `tool_result` | `approval` | `message` | `error` | `done`
- `data:` JSON 公共字段：
  ```json
  {
    "session_id": "sess_...",
    "run_id": "run_...",
    "seq_no": 1,
    "timestamp": 1765850726000,
    "payload": {}
  }
  ```
- `error` 事件 `payload` 固定字段：`{"code": "STRING", "message": "STRING", "retryable": false}`。
- `approval` 事件 `payload` 固定字段：`{"approval_id": "STRING", "tool_name": "STRING", "arguments": {}, "risk_level": "high|medium", "summary": "STRING"}`。

### 4.3 `agent_core_db` V1 表结构（时间全为 UTC 毫秒时间戳）
- `schema_migrations`：`version`（INT PK）、`script_name`、`checksum`（SHA-256 64位）、`executed_at`（BIGINT / INTEGER）
- `agent_session`：`session_id`（PK）、`user_id`、`tenant_id`、`runtime_mode`、`workspace_key`、`created_at`、`updated_at`
- `agent_run`：`run_id`（PK）、`session_id`、`user_id`、`status`（`running|paused_approval|completed|failed|cancelled`）、`step_count`、`paused_state_json`（TEXT，供跨请求审批恢复 `RunState`）、`started_at`、`finished_at`
- `agent_message_step`：`id`（自增主键）、`run_id`、`seq_no`、`role_type`、`event_type`、`content_summary`（超长截断入库）、`latency_ms`、`created_at`

---

## 五、分步实施任务清单

### Task 1：初始化 Python 3.12 工程骨架与依赖隔离
- [ ] **Step 1**：确认宿主机已安装 `uv` 并执行 `uv python install 3.12`，在 `app-agent-core/` 生成 `.python-version`（内容 `3.12`）。
- [ ] **Step 2**：编写 `.gitignore`（按根文档忽略清单排除产物、SQLite 文件与 `.env*`）及 `.env.example`。
- [ ] **Step 3**：编写 `pyproject.toml`：
  - `[build-system]` 使用 `hatchling`；
  - `[project]` 指定 `requires-python = ">=3.12,<3.13"`；
  - `[project.dependencies]` 仅放双模式共有核心依赖：`fastapi`、`uvicorn[standard]`、`pydantic-settings`、`openai-agents`、`httpx`；
  - `[project.optional-dependencies]`：`server = ["pymysql>=1.1", "cryptography>=43.0"]`、`client = ["pyinstaller>=6.10"]`；
  - `[dependency-groups]`：`dev = ["pytest>=8.3", "pytest-asyncio>=0.24", "ruff>=0.8", "pyright>=1.1"]`。
- [ ] **Step 4**：执行 `uv sync --group dev` 生成并锁定 `uv.lock`，验证 `uv run python --version` 输出 `3.12.x`。

### Task 2：配置中心与安全边界校验模块
- [ ] **Step 1**：编写 `src/app_agent_core/config/settings.py`，使用 `BaseSettings` 解析：
  - `RUNTIME_MODE`（`server` | `client`）
  - `HOST` 默认锁定 `127.0.0.1`（禁止默认绑定 `0.0.0.0`）与 `PORT`（client 模式支持 `0` 或宿主传入空闲端口）
  - `DB_DIALECT`（`mysql` | `sqlite`）、`MYSQL_DSN`、`AGENT_CORE_DB_PATH`（client 模式强制非空且不自造路径）
  - `INTERNAL_TOKEN`（server 模式）、`AGENT_CORE_TOKEN`（client 模式）
  - `WORKSPACE_ROOTS`（授权目录列表）、`MAX_TURNS`、`RUN_TIMEOUT_SEC`、`MAX_TOOL_OUTPUT_CHARS`
- [ ] **Step 2**：编写 `src/app_agent_core/tools/path_guard.py`，实现 `resolve_safe_path(raw_path: str, allowed_roots: Sequence[Path]) -> Path`：使用 `Path.resolve(strict=False)` 并校验 `is_relative_to(root)`，拒绝 `..`、符号链接逃逸与白名单外绝对路径。
- [ ] **Step 3**：编写 `tests/test_path_guard.py` 验证合法子路径放行、`..` 穿越、越界绝对路径、符号链接指向外部目录均抛出明确异常。

### Task 3：双端 SQL 迁移脚本与内置迁移器
- [ ] **Step 1**：编写同号对齐的 `migrations/mysql/V1__init_agent_core.sql` 与 `migrations/sqlite/V1__init_agent_core.sql`（索引统一带表名前缀如 `idx_agent_run_session_id`；时间全用 `BIGINT` / `INTEGER`）。
- [ ] **Step 2**：编写 `src/app_agent_core/db/connection.py`：封装 `DatabasePool` 接口；SQLite 连接初始化强制执行 `PRAGMA journal_mode=WAL`、`PRAGMA busy_timeout=5000`、`PRAGMA foreign_keys=ON`；MySQL 使用连接池与 `utf8mb4`。
- [ ] **Step 3**：编写 `src/app_agent_core/db/migrator.py`：
  - 扫描 `migrations/{dialect}/V<N>__*.sql`，校验版本号连续不跳号；
  - 计算 SHA-256 checksum，与 `schema_migrations` 比对，已执行脚本被篡改立即抛错阻断启动；
  - 在事务内按升序执行待跑脚本，记录 `executed_at`（UTC 毫秒时间戳），失败即回滚并中止启动。
- [ ] **Step 4**：编写 `src/app_agent_core/db/repositories.py`，提供会话、运行、步骤（含超长摘要截断）与 `paused_state_json` 的 CRUD。
- [ ] **Step 5**：编写 `tests/test_migrator.py`，测试首次迁移、重复幂等启动、checksum 篡改阻断、跳号检测及 SQLite WAL/FK 开启状态。

### Task 4：统一 HTTP + SSE 协议层与双模式鉴权
- [ ] **Step 1**：编写 `src/app_agent_core/api/schemas.py` 与 `sse.py`，严格约束 7 类事件枚举与公共信封字段（`session_id`、`run_id`、`seq_no`、`timestamp`）。
- [ ] **Step 2**：编写 `src/app_agent_core/api/auth.py`：
  - `server` 模式校验请求头 `X-Internal-Token`（恒定时间比对 `hmac.compare_digest`），并强制要求 `X-User-Id`（可选 `X-Tenant-Id`）；
  - `client` 模式校验 `X-Agent-Token`（或 `Authorization: Bearer <AGENT_CORE_TOKEN>`）与启动注入的 `AGENT_CORE_TOKEN` 一致，默认绑定本地单用户上下文。
- [ ] **Step 3**：编写 `src/app_agent_core/api/routes.py` 与 `main.py`：挂载 `/health`、`/api/v1/sessions`、`/api/v1/runs/stream`、`/api/v1/runs/{run_id}/cancel`、`/api/v1/runs/{run_id}/approval`、`/api/v1/runs/{run_id}/resume`；`lifespan` 中启动前执行迁移校验。
- [ ] **Step 4**：编写 `tests/test_auth_and_modes.py` 验证双模式 Token 校验失败返回 `401/403`、缺失 `X-User-Id` 拦截以及 `/health` 探活。

### Task 5：`openai-agents` 运行时适配与双模式工具注册表
- [ ] **Step 1**：编写 `src/app_agent_core/runtime/protocol.py`（定义 `AgentExecutor` 抽象协议与内部事件模型 `RuntimeEvent`，不暴露 `agents.*` 类型）。
- [ ] **Step 2**：编写 `src/app_agent_core/runtime/openai_executor.py`：
  - 封装 `Agent`、`Runner.run_streamed` 与 `async for event in result.stream_events()`；
  - 将 SDK 流事件（文本增量、工具调用、工具输出）映射为内部 `RuntimeEvent`；
  - 捕获 `result.interruptions`，将 `result.to_state().to_string()` 持久化至 `agent_run.paused_state_json` 并发出 `approval` 事件；
  - 收到人工决策后通过 `RunState.from_json(agent, ...)` 加载并调用 `state.approve(...)` / `state.reject(...)`，以 `Runner.run_streamed(agent, state)` 恢复执行。
- [ ] **Step 3**：编写 `src/app_agent_core/runtime/manager.py`：维护运行中任务字典（`asyncio.Task` / `asyncio.Event` 取消信号、步数与预算上限、断线 `after_seq_no` 补发）。
- [ ] **Step 4**：编写 `src/app_agent_core/tools/registry.py`、`server_tools.py`、`client_tools.py`：
  - `server` 模式装配隔离沙箱只读工具与声明式 HTTP Tool 接入骨架（禁止宿主机 Shell）；
  - `client` 模式装配授权白名单读写工具与受控命令执行工具，通过 `@tool(needs_approval=...)` 对写/删/执行命令强制触发审批中断，并内置高危命令黑名单拦截。
- [ ] **Step 5**：编写 `tests/test_openai_executor_adapter.py` 与 `tests/test_sse_and_approval.py`（使用 Mock 模型替身覆盖流式输出、中途取消、触发 `approval` 暂停、批准恢复、拒绝终止、`resume` 补发）。

### Task 6：打包脚本与全量验证门禁
- [ ] **Step 1**：编写 `deploy/pyinstaller_entry.py`、`deploy/build-core-win.ps1`（`uv sync --frozen --extra client --no-dev` 后调用 PyInstaller `--onedir` 产出至 `bin/core/win/app-agent-core/`）及 `deploy/build-core-linux.sh`（生成服务端冻结部署包清单至 `bin/core/linux/`）。
- [ ] **Step 2**：运行全量质量门禁与冒烟验证：
  - `uv run ruff check src tests`
  - `uv run pyright src tests`
  - `uv run pytest -v`
  - 启动 `client` 模式本地进程或运行打包后的 `bin/core/win/app-agent-core/app-agent-core.exe` 验证 `GET /health` 返回 200。

---

## 六、关键风险与防呆检查点
1. **依赖泄漏检查**：验证 `pyproject.toml` 中 `pymysql` 仅在 `server` 可选组、`pyinstaller` 仅在 `client` 可选组，防止互相污染容器或桌面安装包。
2. **SDK 隔离检查**：全仓 grep `from agents` 或 `import agents`，仅允许出现在 `src/app_agent_core/runtime/` 与对应单测中。
3. **跨端对齐检查**：在实施数据库 `V1` 脚本与 SSE 契约前，须与 `app-caption` 和 `app-caption-client` 同步确认字段拼写及路由前缀一致。
