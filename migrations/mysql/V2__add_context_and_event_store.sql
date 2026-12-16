-- V2: 上下文消息、运行事件与上下文摘要（MySQL，时间统一 UTC 毫秒 BIGINT）
CREATE TABLE agent_message (
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    session_id    VARCHAR(64) NOT NULL,
    run_id        VARCHAR(64) NOT NULL,
    user_id       VARCHAR(64) NOT NULL,
    role_type     VARCHAR(16) NOT NULL,
    content       MEDIUMTEXT NOT NULL,
    content_type  VARCHAR(32) NOT NULL,
    tool_call_id  VARCHAR(128),
    created_at    BIGINT NOT NULL,
    INDEX idx_agent_message_session_id_created_at (session_id, created_at),
    INDEX idx_agent_message_run_id (run_id),
    CONSTRAINT fk_agent_message_session_id FOREIGN KEY (session_id) REFERENCES agent_session (session_id),
    CONSTRAINT fk_agent_message_run_id FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE agent_run_event (
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id        VARCHAR(64) NOT NULL,
    seq_no        INT NOT NULL,
    event_type    VARCHAR(32) NOT NULL,
    payload_json  MEDIUMTEXT NOT NULL,
    created_at    BIGINT NOT NULL,
    UNIQUE INDEX idx_agent_run_event_run_id_seq_no (run_id, seq_no),
    INDEX idx_agent_run_event_created_at (created_at),
    CONSTRAINT fk_agent_run_event_run_id FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE agent_context_summary (
    id                     BIGINT AUTO_INCREMENT PRIMARY KEY,
    session_id             VARCHAR(64) NOT NULL,
    summary                MEDIUMTEXT NOT NULL,
    token_count            INT NOT NULL,
    source_until_seq_no    BIGINT NOT NULL,
    created_at             BIGINT NOT NULL,
    INDEX idx_agent_context_summary_session_id (session_id),
    CONSTRAINT fk_agent_context_summary_session_id FOREIGN KEY (session_id) REFERENCES agent_session (session_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
