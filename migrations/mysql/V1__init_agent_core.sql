-- V1: agent_core_db 初始表结构（MySQL 8.4，时间统一 UTC 毫秒时间戳 BIGINT）
CREATE TABLE agent_session (
    session_id    VARCHAR(64) PRIMARY KEY,
    user_id       VARCHAR(64) NOT NULL,
    tenant_id     VARCHAR(64) NOT NULL DEFAULT '',
    runtime_mode  VARCHAR(16) NOT NULL,
    workspace_key VARCHAR(255) NOT NULL DEFAULT '',
    created_at    BIGINT NOT NULL,
    updated_at    BIGINT NOT NULL,
    INDEX idx_agent_session_user_id (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE agent_run (
    run_id            VARCHAR(64) PRIMARY KEY,
    session_id        VARCHAR(64) NOT NULL,
    user_id           VARCHAR(64) NOT NULL,
    status            VARCHAR(32) NOT NULL DEFAULT 'running',
    step_count        INT NOT NULL DEFAULT 0,
    paused_state_json MEDIUMTEXT,
    started_at        BIGINT NOT NULL,
    finished_at       BIGINT,
    INDEX idx_agent_run_session_id (session_id),
    INDEX idx_agent_run_user_id (user_id),
    CONSTRAINT fk_agent_run_session_id FOREIGN KEY (session_id) REFERENCES agent_session (session_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE agent_message_step (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id          VARCHAR(64) NOT NULL,
    seq_no          INT NOT NULL,
    role_type       VARCHAR(32) NOT NULL,
    event_type      VARCHAR(32) NOT NULL,
    content_summary TEXT NOT NULL,
    latency_ms      BIGINT NOT NULL DEFAULT 0,
    created_at      BIGINT NOT NULL,
    UNIQUE INDEX idx_agent_message_step_run_id_seq_no (run_id, seq_no),
    CONSTRAINT fk_agent_message_step_run_id FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
