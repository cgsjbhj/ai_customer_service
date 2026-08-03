-- =====================================================================
-- 聊天记录分析报告 — 建表 DDL (PostgreSQL)
-- 含：departments / staffs / chat_analysis_reports / chat_analysis_reply_events
-- 与 Alembic 迁移 b1c2d3e4f5a6 等价，可用于 dev 库手动建表
-- =====================================================================

-- ---------- 1. departments ----------
CREATE TABLE IF NOT EXISTS departments (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(64) NOT NULL,
    code        VARCHAR(32),
    sort_order  INTEGER     NOT NULL DEFAULT 0,
    is_active   BOOLEAN     NOT NULL DEFAULT TRUE,
    is_deleted  INTEGER     NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_departments_name UNIQUE (name)
);
CREATE INDEX IF NOT EXISTS ix_departments_name ON departments (name);

-- ---------- 2. staffs ----------
CREATE TABLE IF NOT EXISTS staffs (
    id            SERIAL PRIMARY KEY,
    wx_user_id    VARCHAR(64) NOT NULL,
    name          VARCHAR(64) NOT NULL,
    department_id INTEGER,
    is_active     BOOLEAN     NOT NULL DEFAULT TRUE,
    employee_no   VARCHAR(64),
    joined_at     DATE,
    remark        VARCHAR(255),
    is_deleted    INTEGER     NOT NULL DEFAULT 0,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_staffs_wx_user_id UNIQUE (wx_user_id),
    CONSTRAINT fk_staffs_department FOREIGN KEY (department_id)
        REFERENCES departments (id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS ix_staffs_department_id ON staffs (department_id);
CREATE INDEX IF NOT EXISTS ix_staffs_name           ON staffs (name);

-- ---------- 3. chat_analysis_reports (一行/天) ----------
CREATE TABLE IF NOT EXISTS chat_analysis_reports (
    id                    SERIAL PRIMARY KEY,
    report_date           DATE            NOT NULL,
    status                VARCHAR(16)     NOT NULL DEFAULT 'pending',
    source_fingerprint    VARCHAR(64)     NOT NULL,
    scan_window_start     TIMESTAMPTZ     NOT NULL,
    scan_window_end       TIMESTAMPTZ     NOT NULL,
    overview_json         JSON,
    staff_snapshot_json   JSON,
    customer_volume_json  JSON,
    topics_json           JSON,
    unresolved_json       JSON,
    compliments_json      JSON,
    model_name            VARCHAR(255),
    prompt_version        VARCHAR(32)     NOT NULL DEFAULT 'v1',
    retry_count           INTEGER         NOT NULL DEFAULT 0,
    last_error            TEXT,
    generated_at          TIMESTAMPTZ,
    is_deleted            INTEGER         NOT NULL DEFAULT 0,
    created_at            TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT uq_chat_analysis_reports_report_date UNIQUE (report_date)
);
CREATE INDEX IF NOT EXISTS ix_chat_analysis_reports_report_date ON chat_analysis_reports (report_date);
CREATE INDEX IF NOT EXISTS ix_chat_analysis_reports_status      ON chat_analysis_reports (status);

-- ---------- 4. chat_analysis_reply_events (一行/每个客户问→员工答 回合) ----------
CREATE TABLE IF NOT EXISTS chat_analysis_reply_events (
    id                       SERIAL PRIMARY KEY,
    report_date              DATE         NOT NULL,
    roomid                   VARCHAR(255) NOT NULL,
    room_name                VARCHAR(255),
    customer_wx_user_id      VARCHAR(64)  NOT NULL,
    customer_name            VARCHAR(255),
    question_msgid           VARCHAR(255) NOT NULL,
    question_msgtime         BIGINT       NOT NULL,
    question_content         TEXT,
    reply_msgid              VARCHAR(255),
    reply_msgtime            BIGINT,
    reply_duration_seconds   INTEGER,
    responder_type           SMALLINT,
    staff_id                 INTEGER,
    staff_name               VARCHAR(64),
    department_id            INTEGER,
    bucket                   VARCHAR(16)  NOT NULL,
    is_deleted               INTEGER      NOT NULL DEFAULT 0,
    created_at               TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT fk_chat_analysis_reply_events_staff      FOREIGN KEY (staff_id)
        REFERENCES staffs (id) ON DELETE SET NULL,
    CONSTRAINT fk_chat_analysis_reply_events_department FOREIGN KEY (department_id)
        REFERENCES departments (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_chat_analysis_reply_events_report_date         ON chat_analysis_reply_events (report_date);
CREATE INDEX IF NOT EXISTS ix_chat_analysis_reply_events_staff_id            ON chat_analysis_reply_events (staff_id);
CREATE INDEX IF NOT EXISTS ix_chat_analysis_reply_events_department_id       ON chat_analysis_reply_events (department_id);
CREATE INDEX IF NOT EXISTS ix_chat_analysis_reply_events_customer_wx_user_id ON chat_analysis_reply_events (customer_wx_user_id);
CREATE INDEX IF NOT EXISTS ix_chat_analysis_reply_events_bucket              ON chat_analysis_reply_events (bucket);
