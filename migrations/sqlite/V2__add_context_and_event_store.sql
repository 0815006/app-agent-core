-- V2: 上下文消息、运行事件与上下文摘要（SQLite，时间统一 UTC 毫秒 INTEGER）
CREATE TABLE agent_message (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    TEXT NOT NULL,
    run_id        TEXT NOT NULL,
    user_id       TEXT NOT NULL,
    role_type     TEXT NOT NULL,
    content       TEXT NOT NULL,
    content_type  TEXT NOT NULL,
    tool_call_id  TEXT,
    created_at    INTEGER NOT NULL,
    FOREIGN KEY (session_id) REFERENCES agent_session (session_id),
    FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
);
CREATE INDEX idx_agent_message_session_id_created_at ON agent_message (session_id, created_at);
CREATE INDEX idx_agent_message_run_id ON agent_message (run_id);

CREATE TABLE agent_run_event (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        TEXT NOT NULL,
    seq_no        INTEGER NOT NULL,
    event_type    TEXT NOT NULL,
    payload_json  TEXT NOT NULL,
    created_at    INTEGER NOT NULL,
    FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
);
CREATE UNIQUE INDEX idx_agent_run_event_run_id_seq_no ON agent_run_event (run_id, seq_no);
CREATE INDEX idx_agent_run_event_created_at ON agent_run_event (created_at);

CREATE TABLE agent_context_summary (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id             TEXT NOT NULL,
    summary                TEXT NOT NULL,
    token_count            INTEGER NOT NULL,
    source_until_seq_no    INTEGER NOT NULL,
    created_at             INTEGER NOT NULL,
    FOREIGN KEY (session_id) REFERENCES agent_session (session_id)
);
CREATE INDEX idx_agent_context_summary_session_id ON agent_context_summary (session_id);
