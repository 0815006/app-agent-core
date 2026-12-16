-- V3: 审批、工具执行与审计（SQLite，时间统一 UTC 毫秒 INTEGER）
CREATE TABLE agent_approval (
    approval_id       TEXT PRIMARY KEY,
    run_id            TEXT NOT NULL,
    session_id        TEXT NOT NULL,
    user_id           TEXT NOT NULL,
    tool_name         TEXT NOT NULL,
    arguments_json    TEXT NOT NULL,
    risk_level        TEXT NOT NULL,
    status            TEXT NOT NULL,
    decision_reason   TEXT,
    expires_at        INTEGER NOT NULL,
    decided_at        INTEGER,
    created_at        INTEGER NOT NULL,
    FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
);
CREATE INDEX idx_agent_approval_run_id ON agent_approval (run_id);
CREATE INDEX idx_agent_approval_user_id_status ON agent_approval (user_id, status);
CREATE INDEX idx_agent_approval_expires_at ON agent_approval (expires_at);

CREATE TABLE agent_tool_execution (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id            TEXT NOT NULL,
    approval_id       TEXT,
    tool_name         TEXT NOT NULL,
    arguments_json    TEXT NOT NULL,
    result_summary    TEXT NOT NULL,
    status            TEXT NOT NULL,
    error_code        TEXT,
    started_at        INTEGER NOT NULL,
    finished_at       INTEGER,
    FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
);
CREATE INDEX idx_agent_tool_execution_run_id ON agent_tool_execution (run_id);
CREATE INDEX idx_agent_tool_execution_tool_name ON agent_tool_execution (tool_name);

CREATE TABLE agent_audit_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       TEXT NOT NULL,
    session_id    TEXT,
    run_id        TEXT,
    action        TEXT NOT NULL,
    resource      TEXT NOT NULL,
    detail_json   TEXT NOT NULL,
    created_at    INTEGER NOT NULL
);
CREATE INDEX idx_agent_audit_log_user_id_created_at ON agent_audit_log (user_id, created_at);
CREATE INDEX idx_agent_audit_log_run_id ON agent_audit_log (run_id);
