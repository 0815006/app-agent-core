-- V1: agent_core_db 初始表结构（SQLite，时间统一 UTC 毫秒时间戳 INTEGER）
CREATE TABLE agent_session (
    session_id    TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    tenant_id     TEXT NOT NULL DEFAULT '',
    runtime_mode  TEXT NOT NULL,
    workspace_key TEXT NOT NULL DEFAULT '',
    created_at    INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL
);
CREATE INDEX idx_agent_session_user_id ON agent_session (user_id);

CREATE TABLE agent_run (
    run_id            TEXT PRIMARY KEY,
    session_id        TEXT NOT NULL,
    user_id           TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'running',
    step_count        INTEGER NOT NULL DEFAULT 0,
    paused_state_json TEXT,
    started_at        INTEGER NOT NULL,
    finished_at       INTEGER,
    FOREIGN KEY (session_id) REFERENCES agent_session (session_id)
);
CREATE INDEX idx_agent_run_session_id ON agent_run (session_id);
CREATE INDEX idx_agent_run_user_id ON agent_run (user_id);

CREATE TABLE agent_message_step (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL,
    seq_no          INTEGER NOT NULL,
    role_type       TEXT NOT NULL,
    event_type      TEXT NOT NULL,
    content_summary TEXT NOT NULL DEFAULT '',
    latency_ms      INTEGER NOT NULL DEFAULT 0,
    created_at      INTEGER NOT NULL,
    FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
);
CREATE UNIQUE INDEX idx_agent_message_step_run_id_seq_no ON agent_message_step (run_id, seq_no);
