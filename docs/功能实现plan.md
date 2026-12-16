# app-agent-core 功能实现实施计划

> **适用范围**：通用智能体核心底座 `app-agent-core` 从脚手架走向可运行、可恢复、可审批、可观测的通用 Agent 运行时（`RUNTIME_MODE=server|client`）。
> **上级依据**：集合根 [AGENTS.md](../../AGENTS.md)、本工程 [AGENTS.md](../AGENTS.md)、本工程 [ARCHITECTURE.md](../ARCHITECTURE.md)、本工程 [脚手架plan.md](./脚手架plan.md)。
> **状态**：待执行（功能实现阶段；本计划只约束 `app-agent-core`，不修改业务工程与业务表）。
> **设计参照**：Codex 智能体思路——单次运行事件驱动、上下文单一事实来源、工具调用可中断可恢复、最小权限与人工审批、失败可观测且不静默吞错。

---

## 一、目标与边界

### 1.1 阶段目标

在现有脚手架之上补齐以下可验证能力：

1. **多轮会话上下文**：用户输入、助手输出、工具调用与工具结果可持久化，按预算自动摘要/截断，新运行能够携带历史上下文。
2. **真实工具执行层**：`server` 模式接入配置化 HTTP Tool 与只读工作区；`client` 模式补齐白名单文件读写/删除、受控命令执行；所有写/删/执行继续强制审批。
3. **完整审批闭环**：支持多审批项、审批幂等、重复提交冲突、过期处理、拒绝原因回传、审计留痕与重启后待审批恢复。
4. **运行生命周期**：取消信号真正传递到 `openai-agents` 的流式结果；超时、步数/工具预算、并发限流生效；运行事件可持久化、可增量回放、可按策略清理。
5. **断线恢复与重启恢复**：`resume` 不再只依赖进程内内存；`paused_approval` 运行在进程重启后仍可查询并提交审批；中断中的 `running` 运行明确标记失败，不伪装成功。
6. **模型适配增强**：模型错误分类、有限重试、超时、安全进度摘要（`thinking` 不暴露隐藏思维链）、工具输出统一截断。
7. **MCP 可配置接入**：按白名单接入 MCP 工具，默认对非只读工具要求审批，配置与密钥分离。
8. **可观测与审计**：结构化日志、指标计数、审批/工具审计、敏感字段脱敏；健康检查覆盖数据库可达性。
9. **交付门禁**：双端迁移同号对齐，`ruff` / `pyright` / `pytest` 全绿，打包产物可启动并通过健康检查与基础会话冒烟。

### 1.2 本阶段不做

- 不引入容量指挥官等具体业务词表、业务表或专用计算逻辑。
- 不反向依赖 `app-caption` 或读取 `caption_db`。
- 不在 `client` 模式执行任意宿主机命令，不绕过审批执行写/删/执行类工具。
- 不把模型 Key、内部 Token、业务凭证写入事件流、日志、审计详情或 SQLite 明文配置。
- 不在正式运行路径保留占位返回或静态假数据；测试替身仅允许存在于 `tests/`。
- 不一次性引入多套 Agent SDK；`agents.*` 仍只允许出现在 `runtime/` 与对应适配测试中。

### 1.3 设计原则

1. **事件驱动而非内存黑盒**：运行事件以 `(run_id, seq_no)` 唯一落库，SSE 与 `resume` 共享同一事实来源。
2. **上下文与执行分离**：上下文构建由 `runtime/context.py` 负责，SDK 适配由 `runtime/openai_executor.py` 负责，API 层只认识统一协议。
3. **最小权限、默认拒绝**：工具先做路径/命令/端点白名单校验，再进入审批；未知端点、越界路径、高危命令直接拒绝。
4. **审批可恢复、可审计**：审批项独立建模，不把 `paused_state_json` 当作唯一状态；审批决策必须幂等且可追踪。
5. **取消必须合作式收尾**：按 `openai-agents` 官方流式取消语义调用 `result.cancel()` 并排空清理流，不能只结束消费者循环。
6. **不泄露隐藏推理**：`thinking` 事件只输出用户可理解的阶段摘要，不输出模型内部思维链。
7. **失败显式化**：超时、模型错误、工具错误、审批过期都映射为固定 `error` 载荷与明确运行状态。

---

## 二、现状基线与缺口

以下基线来自当前代码，不在本阶段重复搭建脚手架：

| 能力域 | 当前实现 | 主要缺口 | 对应任务 |
| --- | --- | --- | --- |
| 协议与路由 | `api/routes.py` 已提供 `/health`、会话、流式运行、取消、审批、`resume`；`api/schemas.py` 固定 7 类事件 | `/health` 未检查数据库；`resume` 只读内存；审批多中断与幂等未闭环 | Task 3、4、7 |
| 执行器 | `runtime/openai_executor.py` 已封装 `Runner.run_streamed`、`RunState.from_string`、`approve/reject` | 未加载历史上下文；未调用 `result.cancel()`；无模型错误分类/重试；工具输出未统一截断 | Task 2、5 |
| 运行管理 | `runtime/manager.py` 维护 `RunRecord`、`seq_no`、事件队列、取消事件、`pending_approvals` | `runs` 与 `events` 全在内存且无上限；重启后不可恢复；无并发限流与预算；审批一次清空全部待审批项 | Task 3、4、7 |
| 存储 | V1 已有 `agent_session`、`agent_run`、`agent_message_step`；`AgentRepository` 提供基础 CRUD 与摘要截断 | 无完整对话消息、运行事件、审批、工具执行、审计表；`agent_message_step` 仅摘要，不能支撑多轮上下文与回放 | Task 1、2、3、4、8 |
| 工具 | `tools/path_guard.py` 已做路径穿越防护；`server_tools.py` 只读文件 + HTTP 占位；`client_tools.py` 读/写/命令占位 + 高危正则 | HTTP 占位不发请求；命令占位不执行；无删除工具；未按 `user_id/tenant_id/session_id` 隔离工作区；无命令 allowlist/超时/输出上限 | Task 6 |
| 配置 | `config/settings.py` 已约束 `127.0.0.1`、`client` 强制 SQLite、MySQL DSN 校验 | 缺上下文预算、审批 TTL、事件保留、并发上限、模型超时/重试、工具配置路径 | Task 1、5、6、7 |
| 可观测性 | 仅基础 `logging` | 无结构化日志、指标、审计、脱敏 | Task 8 |
| MCP | 未接入 | 无配置化 MCP 注册、工具白名单与审批策略 | Task 9 |
| 验证 | 现有单测覆盖鉴权、迁移、路径守卫、SSE/审批、执行器适配 | 缺多轮上下文、重启恢复、真实工具、取消清理、并发限流、脱敏与集成冒烟 | 各 Task 对应测试 |

---

## 三、目标架构与目录

### 3.1 目标目录结构（增量）

~~~text
app-agent-core/
├── docs/
│   └── 功能实现plan.md                       # 本计划
├── migrations/
│   ├── mysql/
│   │   ├── V1__init_agent_core.sql
│   │   ├── V2__add_context_and_event_store.sql
│   │   └── V3__add_approval_tool_audit.sql
│   └── sqlite/
│       ├── V1__init_agent_core.sql
│       ├── V2__add_context_and_event_store.sql
│       └── V3__add_approval_tool_audit.sql
├── src/app_agent_core/
│   ├── config/settings.py                    # 扩展预算、TTL、并发、重试、工具配置
│   ├── db/
│   │   ├── repositories.py                   # 保留 session/run 基础仓储
│   │   ├── context_repository.py             # agent_message / agent_context_summary
│   │   ├── run_event_repository.py           # agent_run_event 追加与增量回放
│   │   ├── approval_repository.py            # agent_approval 持久化
│   │   └── audit_repository.py               # agent_tool_execution / agent_audit_log
│   ├── runtime/
│   │   ├── context.py                        # 上下文消息模型、预算与摘要
│   │   ├── tool_context.py                   # ContextVar：user/tenant/session/run 工具上下文
│   │   ├── approval.py                       # 审批协调器与多审批决策
│   │   ├── budget.py                         # 步数/工具调用/耗时预算
│   │   ├── recovery.py                       # 启动恢复与过期清理
│   │   ├── errors.py                         # 错误分类与可重试判断
│   │   ├── manager.py                        # 运行生命周期、持久化、取消、限流
│   │   └── openai_executor.py                # 上下文注入、取消、重试、事件映射
│   ├── tools/
│   │   ├── config_loader.py                  # 非敏感工具配置 JSON 加载
│   │   ├── http_tool.py                      # 配置化 HTTP Tool（allowlist + 超时 + 截断）
│   │   ├── command_runner.py                 # 无 shell 的受控命令执行器
│   │   ├── mcp_registry.py                   # MCP server 白名单与审批策略
│   │   ├── path_guard.py                     # 扩展工作区隔离解析
│   │   ├── server_tools.py                   # server 只读 + HTTP Tool
│   │   └── client_tools.py                   # client 读写/删除/命令
│   ├── api/
│   │   ├── ratelimit.py                      # 每用户/全局并发限制
│   │   ├── schemas.py                        # 审批结果、健康检查扩展
│   │   └── routes.py                         # 429/503、审批 202、重启恢复
│   └── observability/
│       ├── logging.py                        # 结构化日志
│       ├── metrics.py                        # 轻量指标计数
│       ├── audit.py                          # 审计写入
│       └── redact.py                         # 敏感字段脱敏
└── tests/
    ├── test_settings_extended.py
    ├── test_migrations_v2_v3.py
    ├── test_context_builder.py
    ├── test_run_event_recovery.py
    ├── test_approval_lifecycle.py
    ├── test_executor_resilience.py
    ├── test_server_tools.py
    ├── test_client_tools.py
    ├── test_command_runner.py
    ├── test_concurrency_and_health.py
    ├── test_observability_redaction.py
    ├── test_mcp_registry.py
    └── test_e2e_dual_mode.py
~~~

### 3.2 运行主链路

~~~text
POST /api/v1/runs/stream
  -> 校验 session 归属与并发预算
  -> ContextBuilder 读取摘要 + 历史消息 + 当前输入
  -> 持久化用户消息
  -> RunManager 设置 ToolContext 与 RunBudget
  -> OpenAIExecutor 携带上下文启动 Runner.run_streamed
  -> 每个 RuntimeEvent 生成 Envelope(seq_no 递增)
       -> 写入 agent_run_event（完整载荷）
       -> 写入 agent_message_step（摘要，兼容现有查询）
       -> 更新 agent_tool_execution / agent_audit_log（工具/审批相关）
       -> 推送给 SSE 订阅者
  -> 遇 approval：保存 paused_state + agent_approval，状态 paused_approval，结束本次流
  -> 审批决策集齐：RunState 恢复，继续执行
  -> done：持久化助手消息，按预算触发摘要，更新终态
  -> error/timeout/cancel：写入固定 error 事件与终态，释放并发名额
~~~

### 3.3 关键设计决策

1. **工具上下文通过 `ContextVar` 注入**：工具在启动时装配一次，但每次运行必须知道当前 `user_id`、`tenant_id`、`session_id`、`run_id`。`RunManager._consume` 在运行任务内设置 `current_tool_context()`，工具通过它解析用户隔离工作区与写审计，避免把归属信息塞进模型参数。
2. **双写兼容、逐步收敛**：`agent_run_event` 存完整事件供回放；`agent_message_step` 保留摘要以兼容现有表与测试。写入时同一事务完成，避免 `seq_no` 与 `step_count` 不一致。
3. **重启恢复边界**：只有 `paused_approval` 且存在 `paused_state_json` 的运行可在重启后继续审批；`running` 运行无法恢复模型中间态，启动时标记为 `failed` 并追加 `RUN_INTERRUPTED` 错误事件，避免长期悬挂。
4. **审批批量决策**：同一 `RunState` 可能包含多个 interruption；按 `openai-agents` 官方文档，先收集全部审批决策，再对每个 interruption 调用 `approve/reject`，最后以 `Runner.run_streamed(agent, state)` 恢复一次。实现前用官方文档与适配测试锁定该行为。
5. **取消清理**：按 `openai-agents` 文档，提前退出流时必须调用 `result.cancel()`、关闭事件迭代器并排空清理流；取消不能撤销已经发生的工具副作用，因此审计必须记录实际执行状态。
6. **失败关闭**：MCP 未配置白名单、HTTP 端点未配置、命令不在 allowlist、路径越界、审批过期均拒绝执行，不尝试“猜测用户意图”。

---

## 四、协议、配置与存储契约增量

### 4.1 HTTP 与 SSE 契约增量

保持 7 类事件与公共信封不变，仅补充事件载荷约定：

| 事件 | 增量约定 |
| --- | --- |
| `thinking` | `{"text": "阶段摘要"}`；只输出用户可理解进度，不输出隐藏思维链 |
| `tool_call` | 增加 `call_id`、`tool_name`、`arguments`；参数中的敏感字段由脱敏器处理后再入库/日志 |
| `tool_result` | 增加 `tool_name`、`call_id`、`output`、`is_error`、`duration_ms`；`output` 不超过 `max_tool_output_chars` |
| `approval` | 增加 `expires_at`；保留 `approval_id/tool_name/arguments/risk_level/summary`；`paused_state` 永不出现在 SSE 载荷 |
| `message` | 增加 `message_id`、`final`；最终消息落 `agent_message` |
| `error` | 保持 `{"code","message","retryable"}`；错误码见 4.4 |
| `done` | 保持 `{"status":"completed"}`；失败/取消不伪造 `done` |

HTTP 行为增量：

- `GET /health`：数据库可访问返回 `200 {"status":"ok","db":"ok",...}`；数据库不可访问返回 `503 {"status":"degraded","db":"unavailable",...}`，不泄露 DSN。
- `POST /api/v1/runs/{run_id}/approval`：
  - 同一 `approval_id` 重复提交相同决策：幂等返回当前状态，不重复恢复；
  - 同一 `approval_id` 提交不同决策：`409`；
  - 审批已过期：`409`，错误码 `APPROVAL_EXPIRED`；
  - 同一 `paused_state` 仍有未决审批：`202` 返回 `{"run_id","status":"paused_approval","pending_approval_ids":[...]}`；
  - 全部审批集齐：`200 text/event-stream` 返回恢复后的增量流。
- `GET /api/v1/runs/{run_id}/resume?after_seq_no=N`：优先从 `agent_run_event` 读取 `seq_no > N` 的事件；进程内无记录时从数据库恢复运行视图。
- `POST /api/v1/runs/stream`：超出并发限制返回 `429` 与 `Retry-After`；会话归属仍按 `user_id` 校验，跨用户返回 `404/403`。

### 4.2 配置项增量

在 `config/settings.py` 增加以下字段（均为非敏感配置；密钥仍只通过环境变量注入）：

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `max_concurrent_runs_per_user` | `2` | 单用户同时运行上限 |
| `max_concurrent_runs_global` | `8` | 全局同时运行上限 |
| `max_tool_calls_per_run` | `30` | 单次运行工具调用预算 |
| `approval_ttl_sec` | `900` | 待审批过期时间 |
| `event_retention_days` | `30` | 终态运行事件保留天数 |
| `max_events_per_run` | `1000` | 单运行内存缓存上限（DB 仍按保留策略） |
| `context_window_tokens` | `24000` | 上下文总预算 |
| `context_summary_trigger_tokens` | `16000` | 触发摘要的估算阈值 |
| `model_timeout_sec` | `60` | 单次模型请求超时 |
| `model_max_retries` | `2` | 可重试模型错误最大重试次数 |
| `model_retry_backoff_ms` | `500` | 指数退避基数 |
| `tool_config_path` | `""` | 非敏感工具配置 JSON 路径（HTTP 端点、MCP 白名单） |
| `allowed_commands` | `[]` | `client` 模式允许的命令可执行文件白名单；空列表表示禁用命令工具 |

校验要求：`client` 模式仍强制 SQLite 与宿主传入数据库路径；`server` 模式仍禁止非 `127.0.0.1` 绑定；`tool_config_path` 只能指向允许目录内的非敏感 JSON，加载失败阻断启动。

### 4.3 数据库迁移 V2 / V3

V2、V3 必须同时提供 `mysql/` 与 `sqlite/` 同号脚本；时间字段统一 MySQL `BIGINT` / SQLite `INTEGER`（UTC 毫秒），布尔语义用 `TINYINT(1)` / `INTEGER`。索引名保持全库唯一并带表名前缀。

**V2：上下文与事件存储**

| 表 | 关键字段 | 约束/索引 |
| --- | --- | --- |
| `agent_message` | `id`、`session_id`、`run_id`、`user_id`、`role_type`、`content`、`content_type`、`tool_call_id`、`created_at` | 自增主键；索引 `idx_agent_message_session_id_created_at`、`idx_agent_message_run_id`；FK 指向 session/run |
| `agent_run_event` | `id`、`run_id`、`seq_no`、`event_type`、`payload_json`、`created_at` | 唯一索引 `idx_agent_run_event_run_id_seq_no`；索引 `idx_agent_run_event_created_at`；FK 指向 run |
| `agent_context_summary` | `id`、`session_id`、`summary`、`token_count`、`source_until_seq_no`、`created_at` | 索引 `idx_agent_context_summary_session_id`；FK 指向 session |

**V3：审批、工具执行与审计**

| 表 | 关键字段 | 约束/索引 |
| --- | --- | --- |
| `agent_approval` | `approval_id`、`run_id`、`session_id`、`user_id`、`tool_name`、`arguments_json`、`risk_level`、`status`、`decision_reason`、`expires_at`、`decided_at`、`created_at` | 主键 `approval_id`；索引 `idx_agent_approval_run_id`、`idx_agent_approval_user_id_status`、`idx_agent_approval_expires_at` |
| `agent_tool_execution` | `id`、`run_id`、`approval_id`、`tool_name`、`arguments_json`、`result_summary`、`status`、`error_code`、`started_at`、`finished_at` | 索引 `idx_agent_tool_execution_run_id`、`idx_agent_tool_execution_tool_name` |
| `agent_audit_log` | `id`、`user_id`、`session_id`、`run_id`、`action`、`resource`、`detail_json`、`created_at` | 索引 `idx_agent_audit_log_user_id_created_at`、`idx_agent_audit_log_run_id` |

### 4.4 统一错误码

| 错误码 | 触发场景 | `retryable` |
| --- | --- | --- |
| `MODEL_TIMEOUT` | 模型请求超时 | `true` |
| `MODEL_RATE_LIMITED` | 模型限流 | `true` |
| `MODEL_UNAVAILABLE` | 模型连接失败/5xx | `true` |
| `MODEL_INVALID_REQUEST` | 请求参数或模型配置错误 | `false` |
| `RUN_TIMEOUT` | 整次运行超时 | `true` |
| `RUN_BUDGET_EXCEEDED` | 步数/工具调用预算耗尽 | `false` |
| `RUN_CONCURRENCY_LIMITED` | 并发限制 | `true` |
| `RUN_INTERRUPTED` | 进程重启时运行中断 | `true` |
| `TOOL_PATH_DENIED` | 路径越界/符号链接逃逸 | `false` |
| `TOOL_DANGEROUS_COMMAND` | 高危命令黑名单命中 | `false` |
| `TOOL_TIMEOUT` | 工具执行超时 | `true` |
| `TOOL_VALIDATION_FAILED` | 参数、端点或命令白名单校验失败 | `false` |
| `APPROVAL_EXPIRED` | 审批超时 | `false` |
| `APPROVAL_CONFLICT` | 同一审批项冲突决策 | `false` |
| `INTERNAL_ERROR` | 未分类内部错误 | `false` |

---

## 五、分步实施任务

> 每个 Task 独立提交；先写失败测试，再实现到测试通过；提交前执行对应测试与 `ruff` / `pyright`。涉及 `openai-agents` 新 API 时先用 `context7` 核对官方文档，并以适配层测试锁定行为。

### Task 1：配置扩展与 V2/V3 双端迁移

**Files**
- `src/app_agent_core/config/settings.py`
- `migrations/mysql/V2__add_context_and_event_store.sql`
- `migrations/sqlite/V2__add_context_and_event_store.sql`
- `migrations/mysql/V3__add_approval_tool_audit.sql`
- `migrations/sqlite/V3__add_approval_tool_audit.sql`
- `tests/test_settings_extended.py`
- `tests/test_migrations_v2_v3.py`

**Interfaces**
- `Settings` 增加 4.2 字段与校验；`tool_config_path` 为空时不加载工具配置。
- 迁移文件沿用 `V<N>__<snake_case>.sql`，不修改 V1 已执行脚本。

**Steps**
- [ ] **Step 1**：编写 `test_settings_extended.py`，覆盖默认值、`client` 强制 SQLite、`tool_config_path` 非允许路径拒绝、并发/预算字段边界。
- [ ] **Step 2**：编写 V2/V3 双端脚本，字段类型、索引名、外键与 4.3 表一致；SQLite 自增主键使用 `INTEGER PRIMARY KEY AUTOINCREMENT`。
- [ ] **Step 3**：编写 `test_migrations_v2_v3.py`，验证 V1→V2→V3 顺序执行、重复启动幂等、checksum 篡改阻断、MySQL/SQLite 版本号集合一致、时间列类型正确。
- [ ] **Step 4**：实现 `Settings` 扩展并运行迁移测试。

**Verify**
~~~powershell
uv run pytest tests/test_settings_extended.py tests/test_migrations_v2_v3.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): add context, event, approval and audit schema`

### Task 2：多轮上下文持久化与上下文构建

**Files**
- `src/app_agent_core/db/context_repository.py`
- `src/app_agent_core/runtime/context.py`
- `src/app_agent_core/runtime/protocol.py`
- `src/app_agent_core/runtime/manager.py`
- `src/app_agent_core/runtime/openai_executor.py`
- `tests/test_context_builder.py`
- `tests/conftest.py`

**Interfaces**
- `ContextMessage(role_type: str, content: str, tool_call_id: str | None = None)`
- `ContextRepository.append_message(session_id, run_id, user_id, role_type, content, content_type="text", tool_call_id=None)`
- `ContextRepository.list_messages(session_id, limit) -> list[dict[str, Any]]`
- `ContextRepository.save_summary(session_id, summary, token_count, source_until_seq_no)`
- `ContextBuilder.build(session_id, user_input) -> list[ContextMessage]`
- `AgentExecutor.run_stream(..., *, context: Sequence[ContextMessage] | None = None)`；`resume_stream` 同样增加可选 `context`。

**Steps**
- [ ] **Step 1**：先写 `test_context_builder.py`：首轮只有当前输入；第二轮携带上一轮 user/assistant 消息；超过预算触发摘要，上下文 = 最新摘要 + 摘要后消息 + 当前输入；不同用户消息不可串读。
- [ ] **Step 2**：实现 `ContextRepository` 与 `ContextBuilder`；token 估算先用可配置的字符启发式并封装成函数，后续可替换为真实 tokenizer。
- [ ] **Step 3**：在 `RunManager.start_run` 持久化用户消息并在 `_consume` 完成时持久化最终 `message`；工具调用/结果写入 `agent_message`（带 `tool_call_id`）。
- [ ] **Step 4**：扩展 `AgentExecutor` 与 `OpenAIExecutor`，由适配层把 `ContextMessage` 转为 SDK 可接受输入；更新 `scripted_executor` 夹具兼容新签名。
- [ ] **Step 5**：运行上下文测试与既有 SSE/审批回归，确认公共协议不变。

**Verify**
~~~powershell
uv run pytest tests/test_context_builder.py tests/test_sse_and_approval.py tests/test_openai_executor_adapter.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): persist and build multi-turn context`

### Task 3：运行事件落库、重启恢复与保留策略

**Files**
- `src/app_agent_core/db/run_event_repository.py`
- `src/app_agent_core/runtime/recovery.py`
- `src/app_agent_core/runtime/manager.py`
- `src/app_agent_core/api/routes.py`
- `src/app_agent_core/main.py`
- `tests/test_run_event_recovery.py`

**Interfaces**
- `RunEventRepository.append(run_id, seq_no, event_type, payload)`
- `RunEventRepository.list_after(run_id, after_seq_no) -> list[dict[str, Any]]`
- `RunEventRepository.max_seq_no(run_id) -> int`
- `RunEventRepository.purge_terminal_before(cutoff_ms)`
- `RunRecoveryService.recover_on_startup()`：恢复 `paused_approval` 视图；把无活跃任务的 `running` 标记为 `failed` 并追加 `RUN_INTERRUPTED`。

**Steps**
- [ ] **Step 1**：先写 `test_run_event_recovery.py`：正常完成后 `resume?after_seq_no=N` 返回完整增量；模拟重启后 `paused_approval` 仍可查询待审批；重启后 `running` 变为 `failed` 且错误事件序号连续；清理只删除超过保留期的终态运行。
- [ ] **Step 2**：实现 `RunEventRepository`，`RunManager._emit` 在同一事务内写事件与 `agent_message_step`，并保证 `seq_no` 唯一。
- [ ] **Step 3**：`resume` 路由优先查运行内存；无记录时从 `agent_run` / `agent_run_event` / `agent_approval` 组装 `ResumeResponse`。
- [ ] **Step 4**：在 `main.py` lifespan 中执行 `RunRecoveryService.recover_on_startup`，并启动低频清理任务；关闭时取消清理任务并等待退出。
- [ ] **Step 5**：为内存 `record.events` 增加 `max_events_per_run` 上限，数据库仍保留完整事件供回放。

**Verify**
~~~powershell
uv run pytest tests/test_run_event_recovery.py tests/test_sse_and_approval.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): persist run events and recover runs on restart`

### Task 4：审批闭环（多审批、幂等、过期与审计）

**Files**
- `src/app_agent_core/runtime/approval.py`
- `src/app_agent_core/db/approval_repository.py`
- `src/app_agent_core/runtime/manager.py`
- `src/app_agent_core/runtime/openai_executor.py`
- `src/app_agent_core/api/schemas.py`
- `src/app_agent_core/api/routes.py`
- `tests/test_approval_lifecycle.py`

**Interfaces**
- `ApprovalRepository.create(pending)`、`get(approval_id)`、`decide(approval_id, decision, reason, decided_at)`、`list_pending(run_id)`、`expire_before(now_ms)`
- `ApprovalCoordinator.submit(user_id, run_id, approval_id, decision, reason) -> ApprovalOutcome`
- `ApprovalOutcome` 取值：`pending`（仍有未决项）、`resume`（全部集齐）、`idempotent`、`conflict`、`expired`、`not_found`。

**Steps**
- [ ] **Step 1**：先用 `context7` 核对 `openai-agents` 多 interruption 的 `RunState.approve/reject` 语义；编写适配测试证明多个审批项全部决策后才恢复一次。
- [ ] **Step 2**：先写 `test_approval_lifecycle.py`：两项审批逐个提交、相同决策重复提交幂等、冲突决策 409、过期 409、拒绝原因传入 `reject`、重启后待审批可继续、审计表有记录。
- [ ] **Step 3**：实现 `agent_approval` 仓储与 `ApprovalCoordinator`；`RunManager.submit_approval` 改为记录单项决策，不再首次提交即清空全部 `pending_approvals`。
- [ ] **Step 4**：路由按 4.1 返回 `202 JSON` 或 `200 SSE`；过期审批写审计并把运行标记为 `failed`，追加 `APPROVAL_EXPIRED` 错误事件。
- [ ] **Step 5**：审批审计只记录 `approval_id`、工具名、风险等级、决策与脱敏参数摘要，不记录密钥。

**Verify**
~~~powershell
uv run pytest tests/test_approval_lifecycle.py tests/test_sse_and_approval.py tests/test_openai_executor_adapter.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): complete approval lifecycle with persistence and idempotency`

### Task 5：执行器增强（取消、超时、重试与安全事件）

**Files**
- `src/app_agent_core/runtime/errors.py`
- `src/app_agent_core/runtime/openai_executor.py`
- `src/app_agent_core/runtime/manager.py`
- `src/app_agent_core/runtime/protocol.py`
- `tests/test_executor_resilience.py`
- `tests/test_openai_executor_adapter.py`

**Interfaces**
- `AgentExecutor.cancel(run_id: str) -> None`；`OpenAIExecutor` 维护 `_active_results: dict[str, Any]`。
- `classify_model_error(exc: Exception) -> ModelError(code, message, retryable)`
- `RetryPolicy`：仅对 `retryable=true` 的模型错误做指数退避重试；已产生 `tool_call` 或工具副作用后不自动重放整次运行。

**Steps**
- [ ] **Step 1**：先写 `test_executor_resilience.py`：可重试错误后成功；不可重试错误只调用一次；取消时调用 `result.cancel()` 并排空清理流；超时产出 `RUN_TIMEOUT`；工具输出超过上限被截断；`thinking` 不含内部推理文本。
- [ ] **Step 2**：实现 `errors.py` 与 `RetryPolicy`；重试前检查是否已进入工具调用阶段，避免重复副作用。
- [ ] **Step 3**：`OpenAIExecutor` 保存当前 `result`，按官方取消示例在 `cancel` 中调用 `result.cancel()`、关闭迭代器并消费清理流；运行结束/异常时从 `_active_results` 移除。
- [ ] **Step 4**：`RunManager.cancel` 调用 `executor.cancel(run_id)` 并写入取消终态；`asyncio.timeout` 与模型请求超时统一映射到 4.4 错误码。
- [ ] **Step 5**：工具结果在进入 `RuntimeEvent` 前按 `max_tool_output_chars` 截断并附 `is_error/duration_ms`。

**Verify**
~~~powershell
uv run pytest tests/test_executor_resilience.py tests/test_openai_executor_adapter.py tests/test_sse_and_approval.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): harden executor cancellation, timeout and retries`

### Task 6：真实工具系统与用户隔离工作区

**Files**
- `src/app_agent_core/runtime/tool_context.py`
- `src/app_agent_core/tools/config_loader.py`
- `src/app_agent_core/tools/http_tool.py`
- `src/app_agent_core/tools/command_runner.py`
- `src/app_agent_core/tools/path_guard.py`
- `src/app_agent_core/tools/server_tools.py`
- `src/app_agent_core/tools/client_tools.py`
- `src/app_agent_core/tools/registry.py`
- `tests/test_server_tools.py`
- `tests/test_client_tools.py`
- `tests/test_command_runner.py`

**Interfaces**
- `ToolContext(user_id, tenant_id, session_id, run_id, workspace_key)`；`current_tool_context()` 在 `RunManager` 运行任务中注入。
- `resolve_scoped_path(raw_path, allowed_roots, context) -> Path`：在 `path_guard` 基础上按 `user_id/tenant_id/session_id` 解析隔离目录。
- `HttpEndpointConfig(key, method, url, headers_env, timeout_sec, max_response_chars)`；`build_http_tools(settings) -> list[Any]`。
- `CommandResult(status, exit_code, stdout, stderr, duration_ms, truncated)`；`run_command(argv, cwd, timeout_sec, max_output_chars) -> CommandResult`。

**Steps**
- [ ] **Step 1**：先写 `test_server_tools.py`：只读文件不能越出当前用户工作区；未知 `endpoint_key` 拒绝；`httpx.MockTransport` 下 GET/POST 成功、超时、响应超限截断；`server` 不装配任何命令工具。
- [ ] **Step 2**：先写 `test_client_tools.py` 与 `test_command_runner.py`：写/删/执行工具带 `needs_approval=True`；删除仅允许单文件或空目录，禁止递归；命令含 `| && ; > <` 等 shell 元字符拒绝；可执行文件必须在 `allowed_commands`；`cwd` 必须在授权目录；超时/输出上限生效。
- [ ] **Step 3**：实现 `ToolContext` 与 `resolve_scoped_path`；`RunManager` 在 `_consume` 中设置/重置上下文，确保并发运行不串用户。
- [ ] **Step 4**：实现配置化 HTTP Tool：只允许 `tool_config_path` 中声明的端点与 GET/POST；请求头通过环境变量引用注入，日志只记录 `endpoint_key` 与耗时。
- [ ] **Step 5**：实现 `command_runner`：使用 `asyncio.create_subprocess_exec(*argv, shell=False)`，禁止 `shell=True`；命令字符串先做元字符校验与 `shlex.split`，再校验 allowlist；不继承敏感环境变量。
- [ ] **Step 6**：`client_tools` 增加 `delete_local_path`；`server_tools` 移除 HTTP 占位，`client_tools` 移除命令占位。

**Verify**
~~~powershell
uv run pytest tests/test_server_tools.py tests/test_client_tools.py tests/test_command_runner.py tests/test_path_guard.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): implement scoped real tools and controlled command runner`

### Task 7：并发限流、运行预算与健康检查

**Files**
- `src/app_agent_core/api/ratelimit.py`
- `src/app_agent_core/runtime/budget.py`
- `src/app_agent_core/runtime/manager.py`
- `src/app_agent_core/api/routes.py`
- `src/app_agent_core/main.py`
- `src/app_agent_core/api/schemas.py`
- `tests/test_concurrency_and_health.py`

**Interfaces**
- `RunLimiter.try_acquire(user_id) -> Lease | None`；`Lease.release()`。
- `RunBudget.consume_tool_call()`、`RunBudget.check_timeout()`；超出时抛出 `RunBudgetExceeded`。
- `HealthResponse` 增加 `db: Literal["ok","degraded"]`。

**Steps**
- [ ] **Step 1**：先写 `test_concurrency_and_health.py`：同一用户第三个并发运行返回 429 与 `Retry-After`；全局上限生效；运行结束/失败/取消均释放名额；超过工具调用预算产出 `RUN_BUDGET_EXCEEDED`；数据库不可达时 `/health` 返回 503 且不泄露 DSN。
- [ ] **Step 2**：实现 `RunLimiter`，在 `start_run` 前获取、在 `_consume` 的 `finally` 释放；审批暂停期间释放名额，恢复时重新获取。
- [ ] **Step 3**：实现 `RunBudget` 并接入工具调用计数与运行耗时；预算耗尽写入固定 `error` 并置 `failed`。
- [ ] **Step 4**：`/health` 执行轻量 `SELECT 1`（带超时），成功 200，失败 503；保留 `runtime_mode` 与 `version`。

**Verify**
~~~powershell
uv run pytest tests/test_concurrency_and_health.py tests/test_sse_and_approval.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): enforce run limits, budgets and database-aware health`

### Task 8：结构化日志、指标、审计与脱敏

**Files**
- `src/app_agent_core/observability/redact.py`
- `src/app_agent_core/observability/logging.py`
- `src/app_agent_core/observability/metrics.py`
- `src/app_agent_core/observability/audit.py`
- `src/app_agent_core/db/audit_repository.py`
- `src/app_agent_core/runtime/manager.py`
- `src/app_agent_core/tools/server_tools.py`
- `src/app_agent_core/tools/client_tools.py`
- `tests/test_observability_redaction.py`

**Interfaces**
- `redact_mapping(data: Mapping[str, Any]) -> dict[str, Any]`：对 `api_key/token/secret/password/authorization/cookie` 等键名递归掩码为 `***`。
- `log_event(event: str, *, user_id=None, session_id=None, run_id=None, **fields)`：JSON 结构化输出。
- `MetricsRecorder`：`inc_run_started/finished`、`inc_tool_call`、`inc_approval`、`observe_duration`。
- `AuditService.record(action, user_id, session_id=None, run_id=None, resource="", detail=None)`。

**Steps**
- [ ] **Step 1**：先写 `test_observability_redaction.py`：嵌套字典、列表、异常文本中的 Token/Key 被掩码；默认日志不含用户消息全文与工具参数原文；审批与工具执行产生审计记录。
- [ ] **Step 2**：实现 `redact_mapping` 与 `log_event`；日志只记录事件类型、耗时、错误码、长度摘要，不记录提示词/模型输出正文。
- [ ] **Step 3**：实现 `MetricsRecorder`（进程内计数器即可，不新增外部依赖）并接入运行开始/结束、工具调用、审批提交。
- [ ] **Step 4**：实现 `AuditService` 与 `audit_repository`；工具执行写入 `agent_tool_execution` 与 `agent_audit_log`，参数/结果先脱敏再截断。

**Verify**
~~~powershell
uv run pytest tests/test_observability_redaction.py tests/test_approval_lifecycle.py tests/test_client_tools.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): add structured observability, metrics and audit redaction`

### Task 9：MCP 工具接入（白名单与审批策略）

**Files**
- `src/app_agent_core/tools/mcp_registry.py`
- `src/app_agent_core/tools/config_loader.py`
- `src/app_agent_core/tools/registry.py`
- `src/app_agent_core/config/settings.py`
- `tests/test_mcp_registry.py`

**Interfaces**
- `McpServerConfig(name, transport, url, command, args, allowed_tools, approval_policy, env_refs)`
- `build_mcp_tools(settings, context) -> list[Any]`；未配置时返回空列表，不阻塞启动。
- 优先使用 `openai-agents` 官方 `agents.mcp` 适配（`MCPServerStdio` / `MCPServerStreamableHttp` 等）；具体构造参数实现前用 `context7` 核对当前锁定版本。

**Steps**
- [ ] **Step 1**：先用 `context7` 核对 `openai-agents` MCP 的 `tool_filter` 与 `require_approval` 当前 API，记录到实现注释/测试说明。
- [ ] **Step 2**：先写 `test_mcp_registry.py`：未配置不装配；只允许 `allowed_tools`；非只读工具默认 `require_approval="always"`；只读白名单工具可按配置免审批；未知传输方式/缺失环境变量引用阻断启动；client 本地 MCP 不绕过路径守卫。
- [ ] **Step 3**：实现 `McpServerConfig` 加载与校验；工具名统一加 `mcp__<server>__<tool>` 前缀，避免与内置工具冲突。
- [ ] **Step 4**：接入 `build_tools`；server 与 client 的工具注册仍通过 `RUNTIME_MODE` 隔离，MCP 连接在 lifespan 中启动、关闭时清理。
- [ ] **Step 5**：测试使用假 MCP server/adapter，不访问真实网络；正式代码不得保留假工具。

**Verify**
~~~powershell
uv run pytest tests/test_mcp_registry.py tests/test_server_tools.py tests/test_client_tools.py -q
uv run ruff check src tests
uv run pyright src tests
~~~

**Commit**：`feat(core): add allowlisted MCP tool registry with approval policy`

### Task 10：集成冒烟、打包与全量门禁

**Files**
- `tests/test_e2e_dual_mode.py`
- `deploy/build-core-win.ps1`
- `deploy/build-core-linux.sh`
- `README.md`
- `ARCHITECTURE.md`

**Interfaces**
- 冒烟测试通过 `create_app(..., executor_factory=scripted_executor(...))` 覆盖双模式完整链路：创建会话→多轮流式→审批→恢复→`resume` 回放→重启恢复。
- 打包脚本继续输出到 `bin/core/<platform>/`，不把产物写入安装包目录。

**Steps**
- [ ] **Step 1**：编写 `test_e2e_dual_mode.py`，覆盖 server/client 鉴权差异、7 类事件、审批多步、重启后恢复、并发限制与健康检查。
- [ ] **Step 2**：确认 Windows PyInstaller `--onedir` 打包包含 `migrations/`；启动打包产物后验证 `GET /health`、创建会话、未授权访问返回 401/403。
- [ ] **Step 3**：更新 `README.md` 与 `ARCHITECTURE.md`，补充新增配置、V2/V3 迁移、MCP 与审批行为；不写入真实密钥或本机绝对路径。
- [ ] **Step 4**：运行全量门禁与打包脚本，确认 `bin/` 仍被 `.gitignore` 排除。

**Verify**
~~~powershell
uv sync --frozen --group dev
uv run ruff check src tests
uv run pyright src tests
uv run pytest -v
powershell -File deploy/build-core-win.ps1
~~~

**Commit**：`test(core): add dual-mode e2e smoke and update delivery docs`

---

## 六、里程碑与依赖

| 里程碑 | 包含 Task | 退出条件 |
| --- | --- | --- |
| M1：上下文与可恢复运行 | Task 1–4 | 多轮上下文可持久化；事件可回放；重启后待审批可继续；审批幂等/过期/审计测试通过 |
| M2：可靠执行与真实工具 | Task 5–7 | 取消/超时/重试生效；HTTP/文件/命令工具真实可用且默认拒绝；并发限流与健康检查通过 |
| M3：可观测与可交付 | Task 8–10 | 日志/指标/审计脱敏通过；MCP 白名单可配置；双模式集成冒烟与打包门禁通过 |

依赖关系：Task 2 依赖 Task 1 的表结构；Task 3 依赖 Task 2 的消息/事件模型；Task 4 依赖 Task 3 的持久化与恢复；Task 6 依赖 Task 5 的取消/超时基础；Task 8 贯穿各 Task 的埋点；Task 9 依赖 Task 6 的工具上下文与审批策略；Task 10 最后执行。

---

## 七、关键风险与防呆检查点

1. **SDK 行为变化**：`openai-agents` 的流式取消、多 interruption、MCP 构造参数可能随版本变化。实现前用 `context7` 核对锁定版本，且只在 `runtime/` / `tools/mcp_registry.py` 适配，不把 SDK 类型泄漏到 `api/`。
2. **取消清理顺序**：仅 `task.cancel()` 或 `stream.aclose()` 不足以停止后台运行；必须按官方示例调用 `result.cancel()` 并排空清理流，记录工具是否已产生副作用。
3. **审批状态一致性**：`agent_run.status`、`agent_approval.status`、`pending_approvals` 与 `paused_state_json` 必须同步更新；审批决策与运行恢复应在同一事务边界内避免“已批准但未恢复”。
4. **重启恢复边界**：`running` 运行不可伪造为成功；恢复策略必须明确为“标记失败 + 追加 `RUN_INTERRUPTED`”，只有 `paused_approval` 允许继续。
5. **工作区隔离**：工具必须从 `ToolContext` 读取当前用户/租户/会话，不得只依赖启动时全局 `workspace_roots`；符号链接、`..`、绝对路径与跨用户路径均拒绝。
6. **命令执行安全**：禁止 `shell=True`；先拦截 shell 元字符与高危命令，再校验可执行文件 allowlist；命令超时、输出上限、环境变量白名单缺一不可。
7. **密钥与内容脱敏**：事件、日志、审计、异常文本都不得出现模型 Key、内部 Token、业务凭证；工具参数与结果入库前统一脱敏和截断。
8. **迁移不可篡改**：V1 已执行脚本严禁修改；V2/V3 必须双端同号且 checksum 校验通过；MySQL/SQLite 时间与布尔类型遵循根规范。
9. **数据体积**：`agent_run_event` 与 `agent_message` 会持续增长；保留策略必须只清理终态且过期运行，待审批运行在审批 TTL 内不得被清理。
10. **并发隔离**：`ContextVar`、事件队列、限流租约必须按 run 隔离；测试必须包含两个用户/两个运行交错的场景。

---

## 八、最终验收标准

- [ ] `uv run ruff check src tests` 通过。
- [ ] `uv run pyright src tests` 通过。
- [ ] `uv run pytest -v` 全量通过，覆盖多轮上下文、事件回放、重启恢复、多审批、取消清理、重试、真实工具、并发限流、脱敏与 MCP 白名单。
- [ ] MySQL 与 SQLite V1/V2/V3 版本号连续一致，`schema_migrations` checksum 校验生效。
- [ ] `server` 模式仍只监听 `127.0.0.1`、校验内部 Token 与 `user_id` 归属、禁宿主机 Shell。
- [ ] `client` 模式写/删/执行工具全部触发审批，高危命令与越界路径直接拒绝，未授权请求返回 401/403。
- [ ] 进程重启后，`paused_approval` 运行可查询并继续；中断的 `running` 运行明确失败，不悬挂。
- [ ] 打包产物可启动并通过 `/health`、会话创建与基础流式冒烟；`bin/` 不进入版本库。

