-- =============================================================================
-- Migration 004 — Camada 4 (Sprint 4) · Do alerta à ação de manutenção
-- =============================================================================
-- A Sprint 3 parava na RECOMENDAÇÃO: o alerta era registrado com a ação
-- sugerida, mas ninguém era avisado, nenhuma ordem de serviço nascia e o
-- operador não tinha como reconhecer a ocorrência. Esta migration acrescenta:
--
--   1. Ciclo de vida do alerta: reconhecimento pelo operador (ACKNOWLEDGED com
--      quem/quando/nota), quem/por que fechou e a contagem de confirmação.
--   2. work_orders       → ordens de serviço abertas automaticamente pela RPA
--                          de manutenção, com prioridade e prazo (SLA) vindos do
--                          guia de troubleshooting coletado por scraping.
--   3. notifications     → caixa de saída de notificações com deduplicação e
--                          retentativa (arquivo + webhook).
--   4. Views redefinidas → alertas reconhecidos continuam "ativos" no painel;
--                          painel de saúde passa a mostrar OS em aberto.
--   5. v_work_orders     → OS com o indicador de atraso calculado.
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 1. Ciclo de vida do alerta
-- -----------------------------------------------------------------------------
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS acknowledged_by VARCHAR(100);
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS acknowledged_at TIMESTAMPTZ;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS ack_note        TEXT;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS closed_by       VARCHAR(100);
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS close_reason    TEXT;
-- Quantas das últimas N leituras confirmaram a condição quando o alerta abriu.
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS confirmations   SMALLINT;
-- Última vez em que o ciclo de eventos ainda observou a condição.
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS last_seen_at    TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_alerts_active
    ON alerts(asset_tag, rule_code) WHERE status IN ('OPEN', 'ACKNOWLEDGED');


-- -----------------------------------------------------------------------------
-- 2. work_orders — ordens de serviço
-- -----------------------------------------------------------------------------
CREATE SEQUENCE IF NOT EXISTS work_order_seq START 1;

CREATE TABLE IF NOT EXISTS work_orders (
    id                  BIGSERIAL       PRIMARY KEY,
    code                VARCHAR(20)     UNIQUE NOT NULL,     -- ex.: OS-000001
    asset_id            INTEGER         REFERENCES assets(id) ON DELETE CASCADE,
    asset_tag           VARCHAR(50)     NOT NULL,
    alert_id            BIGINT          REFERENCES alerts(id) ON DELETE SET NULL,
    rule_code           VARCHAR(60),
    title               VARCHAR(200)    NOT NULL,
    description         TEXT,
    priority            VARCHAR(10)     NOT NULL
                        CHECK (priority IN ('ALTA', 'MEDIA', 'BAIXA')),
    origin              VARCHAR(12)     NOT NULL DEFAULT 'AUTOMATICA'
                        CHECK (origin IN ('AUTOMATICA', 'MANUAL')),
    status              VARCHAR(15)     NOT NULL DEFAULT 'ABERTA'
                        CHECK (status IN ('ABERTA', 'EM_ANDAMENTO', 'CONCLUIDA', 'CANCELADA')),
    due_at              TIMESTAMPTZ     NOT NULL,
    opened_at           TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    started_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,
    assigned_to         VARCHAR(100),
    resolution_notes    TEXT,
    closed_by           VARCHAR(100),
    -- Quando a condição que originou a OS normalizou sozinha. A OS NÃO é
    -- fechada automaticamente: a causa precisa ser verificada em campo.
    condition_cleared_at TIMESTAMPTZ,
    overdue_notified_at TIMESTAMPTZ,
    run_id              UUID,
    context             JSONB           NOT NULL DEFAULT '{}'::jsonb
);

-- No máximo UMA OS ativa por ativo + regra: a mesma ocorrência não gera OS
-- duplicada a cada ciclo da RPA.
CREATE UNIQUE INDEX IF NOT EXISTS uq_work_orders_active
    ON work_orders(asset_tag, rule_code)
    WHERE status IN ('ABERTA', 'EM_ANDAMENTO');

CREATE INDEX IF NOT EXISTS idx_work_orders_status ON work_orders(status, due_at);


-- -----------------------------------------------------------------------------
-- 3. notifications — caixa de saída com deduplicação e retentativa
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notifications (
    id              BIGSERIAL       PRIMARY KEY,
    event_type      VARCHAR(40)     NOT NULL,
    dedupe_key      VARCHAR(200)    UNIQUE NOT NULL,
    asset_tag       VARCHAR(50),
    severity        VARCHAR(10)     NOT NULL DEFAULT 'INFO'
                    CHECK (severity IN ('INFO', 'ALERTA', 'CRITICO')),
    title           VARCHAR(200)    NOT NULL,
    body            TEXT            NOT NULL,
    status          VARCHAR(10)     NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN ('PENDING', 'SENT', 'PARTIAL', 'FAILED')),
    channels        JSONB           NOT NULL DEFAULT '{}'::jsonb,
    attempts        SMALLINT        NOT NULL DEFAULT 0,
    last_error      TEXT,
    payload         JSONB           NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    sent_at         TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_notifications_pending
    ON notifications(status) WHERE status IN ('PENDING', 'FAILED', 'PARTIAL');


-- -----------------------------------------------------------------------------
-- 4. Views redefinidas (alerta reconhecido continua ativo)
-- -----------------------------------------------------------------------------
DROP VIEW IF EXISTS v_active_alerts;
CREATE VIEW v_active_alerts AS
SELECT
    al.id,
    al.asset_tag,
    al.rule_code,
    al.severity,
    al.source,
    al.metric,
    al.value,
    al.limit_value,
    al.message,
    al.recommendation,
    al.detected_at,
    al.last_seen_at,
    al.confirmations,
    al.status,
    al.acknowledged_by,
    al.acknowledged_at,
    al.ack_note,
    wo.code AS work_order
FROM alerts al
LEFT JOIN work_orders wo
       ON wo.alert_id = al.id AND wo.status IN ('ABERTA', 'EM_ANDAMENTO')
WHERE al.status IN ('OPEN', 'ACKNOWLEDGED')
ORDER BY
    CASE al.severity WHEN 'CRITICO' THEN 0 WHEN 'ALERTA' THEN 1 ELSE 2 END,
    al.detected_at DESC;

DROP VIEW IF EXISTS v_asset_health;
CREATE VIEW v_asset_health AS
SELECT
    a.id                AS asset_id,
    a.tag,
    a.name,
    a.model,
    p.name              AS plant_name,
    ar.name             AS area_name,
    a.health_status,
    a.health_reason,
    a.health_updated_at,
    (SELECT COUNT(*) FROM alerts al
      WHERE al.asset_tag = a.tag AND al.status IN ('OPEN', 'ACKNOWLEDGED')
        AND al.severity = 'CRITICO')                          AS open_critical,
    (SELECT COUNT(*) FROM alerts al
      WHERE al.asset_tag = a.tag AND al.status IN ('OPEN', 'ACKNOWLEDGED')
        AND al.severity = 'ALERTA')                           AS open_alerta,
    (SELECT COUNT(*) FROM alerts al
      WHERE al.asset_tag = a.tag AND al.status IN ('OPEN', 'ACKNOWLEDGED')
        AND al.severity = 'INFO')                             AS open_info,
    (SELECT COUNT(*) FROM work_orders wo
      WHERE wo.asset_tag = a.tag
        AND wo.status IN ('ABERTA', 'EM_ANDAMENTO'))          AS open_work_orders,
    (SELECT MAX(rc.measured_at) FROM readings_clean rc
      WHERE rc.asset_tag = a.tag)                             AS last_reading_at
FROM assets a
LEFT JOIN plants p  ON p.id = a.plant_id
LEFT JOIN areas  ar ON ar.id = a.area_id
ORDER BY
    CASE a.health_status
        WHEN 'CRITICO_MANUTENCAO' THEN 0
        WHEN 'ALERTA' THEN 1
        ELSE 2
    END,
    a.tag;


-- -----------------------------------------------------------------------------
-- 5. v_work_orders — OS com indicador de atraso (SLA)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_work_orders AS
SELECT
    wo.*,
    (wo.status IN ('ABERTA', 'EM_ANDAMENTO') AND wo.due_at < NOW()) AS overdue,
    CASE
        WHEN wo.completed_at IS NOT NULL THEN wo.completed_at <= wo.due_at
    END                                                            AS within_sla
FROM work_orders wo
ORDER BY
    CASE wo.status WHEN 'ABERTA' THEN 0 WHEN 'EM_ANDAMENTO' THEN 1 ELSE 2 END,
    CASE wo.priority WHEN 'ALTA' THEN 0 WHEN 'MEDIA' THEN 1 ELSE 2 END,
    wo.due_at;
