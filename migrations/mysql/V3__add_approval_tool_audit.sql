-- V3: 审批、工具执行与审计（MySQL，时间统一 UTC 毫秒 BIGINT）
CREATE TABLE agent_approval (
    approval_id       VARCHAR(128) PRIMARY KEY,
    run_id            VARCHAR(64) NOT NULL,
    session_id        VARCHAR(64) NOT NULL,
    user_id           VARCHAR(64) NOT NULL,
    tool_name         VARCHAR(128) NOT NULL,
    arguments_json    MEDIUMTEXT NOT NULL,
    risk_level        VARCHAR(16) NOT NULL,
    status            VARCHAR(32) NOT NULL,
    decision_reason   MEDIUMTEXT,
    expires_at        BIGINT NOT NULL,
    decided_at        BIGINT,
    created_at        BIGINT NOT NULL,
    INDEX idx_agent_approval_run_id (run_id),
    INDEX idx_agent_approval_user_id_status (user_id, status),
    INDEX idx_agent_approval_expires_at (expires_at),
    CONSTRAINT fk_agent_approval_run_id FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE agent_tool_execution (
    id                BIGINT AUTO_INCREMENT PRIMARY KEY,
    run_id            VARCHAR(64) NOT NULL,
    approval_id       VARCHAR(128),
    tool_name         VARCHAR(128) NOT NULL,
    arguments_json    MEDIUMTEXT NOT NULL,
    result_summary    MEDIUMTEXT NOT NULL,
    status            VARCHAR(32) NOT NULL,
    error_code        VARCHAR(64),
    started_at        BIGINT NOT NULL,
    finished_at       BIGINT,
    INDEX idx_agent_tool_execution_run_id (run_id),
    INDEX idx_agent_tool_execution_tool_name (tool_name),
    CONSTRAINT fk_agent_tool_execution_run_id FOREIGN KEY (run_id) REFERENCES agent_run (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE agent_audit_log (
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id       VARCHAR(64) NOT NULL,
    session_id    VARCHAR(64),
    run_id        VARCHAR(64),
    action        VARCHAR(64) NOT NULL,
    resource      VARCHAR(255) NOT NULL,
    detail_json   MEDIUMTEXT NOT NULL,
    created_at    BIGINT NOT NULL,
    INDEX idx_agent_audit_log_user_id_created_at (user_id, created_at),
    INDEX idx_agent_audit_log_run_id (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
