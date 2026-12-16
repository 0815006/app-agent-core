# app-agent-core 工程规则（叠加集合根 AGENTS.md）

> 公共架构原则、统一协议字段、SQL 迁移通则及安全红线见集合根 [AGENTS.md](../AGENTS.md)，本文档仅约定本工程增量规范与 Python 落地细节。

## 定位
- 通用 Python 智能体核心（FastAPI + `openai-agents`），一套代码支持双模式 `RUNTIME_MODE=server|client`，启动时按模式挂载工具注册表。
- 严禁掺入容量指挥官等具体业务逻辑；业务能力一律通过工具配置注入，用户资料由业务侧维护，本工程只感知业务中立的 `user_id` / `tenant_id`。

## Python 工程标准与依赖管理
- **工具链与版本锁定**：强制使用 **Python 3.12** 与 **`uv`** 管理依赖及虚拟环境（根目录提交 `.python-version` 锁定 `3.12`）；采用标准 `src/` 包结构，并在 `pyproject.toml` 中明确 `[build-system]`（如 `hatchling` / `uv_build`）。
- **锁文件与可复现构建**：
  - `uv.lock` 必须纳入 Git 版本控制，严禁手工维护 `requirements.txt` 作为依赖真相源，严禁手动修改锁文件；增删依赖统一通过 `uv add` / `uv remove`。
  - CI、服务端部署及桌面打包必须执行冻结安装（如 `uv sync --frozen --no-dev`），确保环境 100% 可复现。
- **依赖分组隔离（PEP 621 / PEP 735）**：
  - `[project.dependencies]` 仅声明双模式共用的直接运行依赖（声明合理版本范围，禁止堆砌传递依赖）。
  - `[project.optional-dependencies]` 按运行形态拆分 `server`（如 MySQL 驱动）与 `client`（如 `pyinstaller` 打包工具），防止 MySQL 驱动打入客户端或打包工具进入服务端容器。
  - `[dependency-groups]` 的 `dev` 组存放 `pytest`、`ruff`、类型检查（`pyright`/`mypy`）等研发期工具，生产环境与客户端交付物严格排除。
  - 禁止在 `pyproject.toml` 或源配置中硬编码私有仓库鉴权 Token 与本地绝对路径（`file://`）。
- **目录结构与质量门禁**：提交前须通过 `ruff` 检查与 `pytest` 验证；客户端打包采用 PyInstaller `--onedir` 模式。
  - `src/app_agent_core/api/`：FastAPI 路由、内部 Token 鉴权中间件、统一 SSE 事件输出（对外契约固定）。
  - `src/app_agent_core/runtime/`：SDK 适配层（会话循环、流式事件映射、取消与超时）。`openai-agents` 原始类型与原始事件严禁泄漏到 `api/` 之外。
  - `src/app_agent_core/tools/`：工具注册中心，按 `server`/`client` 模式动态加载工具集及声明式业务工具（如 MCP Server / 配置化 HTTP Tool）。
  - `src/app_agent_core/db/`：`connection.py`（MySQL 连接池 / SQLite WAL+超时+外键）与 `migrator.py`（`schema_migrations` 版本检查与升级）。
  - `src/app_agent_core/config/`：运行模式、模型端点、工作区白名单、预算与步数限制。
  - `migrations/{mysql,sqlite}/`、`tests/`、`deploy/`。
- 更换/新增 SDK（如 `claude-agent-sdk`、`google-adk`）只允许在 `runtime/` 新增执行器实现，不得影响 `api/` 协议与上下游工程。
- 编写涉及 `openai-agents` 的代码前，先检索最新官方文档确认 API，严禁凭记忆写过时用法。

## 鉴权、协议与安全细则
- 内部鉴权与归属透传：
  - `server` 模式：仅监听 `127.0.0.1`，请求须校验内部 Token（如 `X-Internal-Token`），并从透传请求头/上下文读取 `user_id`（对应业务用户表主键）及 `tenant_id` 用于会话归属与目录隔离。
  - `client` 模式：仅监听 `127.0.0.1:动态端口`，请求须校验启动时主进程注入的随机一次性 `AGENT_CORE_TOKEN`。
- 路径与命令安全：
  - 所有文件/目录工具必须做规范化防路径穿越校验，确认真实路径落在用户授权白名单或 `user_id/session_id` 沙箱根内（拒绝 `..`、符号链接逃逸与越界绝对路径）。
  - `client` 模式本机命令执行除检查工作目录外，须拦截明显危险指令与越界敏感路径参数，且所有写/删/执行命令必须先发 `approval` 事件等待人工确认放行。

## 存储与迁移细则
- 独占 `agent_core_db`：遵循根文档时间全用 **UTC 毫秒时间戳**（MySQL `BIGINT` / SQLite `INTEGER`）与 `schema_migrations` 迁移规范。
- 首批核心表（业务中立）：
  - `agent_session`（`session_id`、`user_id`、`tenant_id`、`runtime_mode`、`workspace_key`、`created_at`、`updated_at`）
  - `agent_run`（`run_id`、`session_id`、`user_id`、`status`: `running|completed|failed|cancelled`、`step_count`、`started_at`、`finished_at`）
  - `agent_message_step`（`run_id`、`seq_no`、`role_type`、`content_summary`、`latency_ms`、`created_at`）
- `client` 模式必须读取宿主传入的 `AGENT_CORE_DB_PATH` 与 `DB_DIALECT=sqlite`，不得自造数据库路径。

架构详情见本目录 [ARCHITECTURE.md](ARCHITECTURE.md)。
