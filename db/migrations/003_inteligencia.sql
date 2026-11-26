-- =============================================================================
-- Migration 003 — Camada 3 (origem: Sprint 3) · Inteligência operacional
-- =============================================================================
--   Contexto externo (web scraping): thermal_classes, efficiency_curve,
--   motor_catalog, troubleshooting_guide — sempre com a proveniência.
--   Ciclo de eventos: asset_baselines, alerts, asset_health_history e as
--   colunas de saúde em assets. Views: v_asset_context, v_active_alerts,
--   v_asset_health.
-- Na versão consolidada a seção "0. garantia mínima" da Sprint 3 foi removida:
-- as tabelas-base vêm das migrations 001 e 002.
-- =============================================================================

-- =============================================================================
-- PILAR 1 — Dados técnicos externos capturados por web scraping
-- =============================================================================
-- Todas as tabelas desta seção guardam a PROVENIÊNCIA da coleta
-- (source, source_url, scrape_mode, run_id, scraped_at): sem isso não há como
-- auditar de onde veio o limite que disparou um alerta.

-- -----------------------------------------------------------------------------
-- 1. thermal_classes — classes térmicas de isolamento (IEC 60085)
--    Fornece o LIMITE DE TOLERÂNCIA DE TEMPERATURA por classe (F, H, B…).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS thermal_classes (
    id                  SERIAL          PRIMARY KEY,
    iec_class           VARCHAR(20)     UNIQUE NOT NULL,   -- ex.: '155'
    old_iec_class       VARCHAR(20),                       -- ex.: 'F'
    nema_letter         VARCHAR(20),
    max_hotspot_c       NUMERIC(6,1)    NOT NULL,          -- ex.: 155.0
    typical_materials   TEXT,
    source              VARCHAR(60)     NOT NULL,
    source_url          VARCHAR(400)    NOT NULL,
    scrape_mode         VARCHAR(10)     NOT NULL DEFAULT 'live'
                        CHECK (scrape_mode IN ('live','offline')),
    run_id              UUID,
    scraped_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 2. efficiency_curve — curva de rendimento nominal mínimo (IEC 60034-30, IE3)
--    Uma linha por (potência, polos, frequência). É a "curva de eficiência
--    nominal" citada no enunciado, usada para avaliar o rendimento declarado.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS efficiency_curve (
    id              SERIAL          PRIMARY KEY,
    power_kw        NUMERIC(10,2)   NOT NULL,
    poles           SMALLINT        NOT NULL,
    frequency_hz    SMALLINT        NOT NULL,
    efficiency_pct  NUMERIC(5,2)    NOT NULL CHECK (efficiency_pct BETWEEN 0 AND 100),
    standard        VARCHAR(60)     NOT NULL DEFAULT 'IEC 60034-30 / IE3',
    source          VARCHAR(60)     NOT NULL,
    source_url      VARCHAR(400)    NOT NULL,
    scrape_mode     VARCHAR(10)     NOT NULL DEFAULT 'live'
                    CHECK (scrape_mode IN ('live','offline')),
    run_id          UUID,
    scraped_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    UNIQUE (power_kw, poles, frequency_hz)
);

CREATE INDEX IF NOT EXISTS idx_eff_lookup ON efficiency_curve(poles, frequency_hz, power_kw);

-- -----------------------------------------------------------------------------
-- 3. motor_catalog — ficha técnica por MODELO, vinda do portal do fabricante
--    Traz os LIMITES OPERACIONAIS que o motor de regras usa como referência.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS motor_catalog (
    id                      SERIAL          PRIMARY KEY,
    model                   VARCHAR(100)    UNIQUE NOT NULL,
    manufacturer            VARCHAR(100)    NOT NULL,
    product_line            VARCHAR(200),

    rated_power_kw          NUMERIC(10,2),
    rated_voltage_v         NUMERIC(10,2),
    rated_current_a         NUMERIC(10,2),
    rated_rpm               INTEGER,
    poles                   SMALLINT,
    frequency_hz            SMALLINT,
    insulation_class        VARCHAR(10),
    ip_rating               VARCHAR(10),
    service_factor          NUMERIC(4,2),
    efficiency_pct          NUMERIC(5,2),
    ie_class                VARCHAR(10),

    temp_alarm_c            NUMERIC(6,1),
    temp_trip_c             NUMERIC(6,1),
    vibration_alert_mm_s    NUMERIC(6,2),
    vibration_critical_mm_s NUMERIC(6,2),
    voltage_tolerance_pct   NUMERIC(5,2),
    overload_pct            NUMERIC(5,2),
    vibration_criteria      TEXT,

    source                  VARCHAR(60)     NOT NULL,
    source_url              VARCHAR(400)    NOT NULL,
    scrape_mode             VARCHAR(10)     NOT NULL DEFAULT 'live'
                            CHECK (scrape_mode IN ('live','offline')),
    run_id                  UUID,
    scraped_at              TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 4. troubleshooting_guide — sintoma → causas prováveis → ações iniciais
--    Base do APOIO INICIAL À DECISÃO. `code` é a chave de integração com o
--    motor de regras (o rule_code emitido é o mesmo código do guia).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS troubleshooting_guide (
    id                  SERIAL          PRIMARY KEY,
    code                VARCHAR(60)     UNIQUE NOT NULL,
    symptom             TEXT            NOT NULL,
    probable_causes     JSONB           NOT NULL DEFAULT '[]'::jsonb,
    recommended_actions JSONB           NOT NULL DEFAULT '[]'::jsonb,
    priority            VARCHAR(20),
    target_hours        INTEGER,
    source              VARCHAR(60)     NOT NULL,
    source_url          VARCHAR(400)    NOT NULL,
    scrape_mode         VARCHAR(10)     NOT NULL DEFAULT 'live'
                        CHECK (scrape_mode IN ('live','offline')),
    run_id              UUID,
    scraped_at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);


-- =============================================================================
-- PILAR 2 — Automação do ciclo de eventos
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 5. asset_baselines — baseline estatístico de operação normal, por métrica
--    Recalculado a cada ciclo a partir da janela histórica de readings_clean.
--    É o "esperado" contra o qual os desvios são medidos.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS asset_baselines (
    id              SERIAL          PRIMARY KEY,
    asset_tag       VARCHAR(50)     NOT NULL,
    metric          VARCHAR(40)     NOT NULL,
    mean_value      NUMERIC(12,4)   NOT NULL,
    stddev_value    NUMERIC(12,4)   NOT NULL,
    p05_value       NUMERIC(12,4),
    p95_value       NUMERIC(12,4),
    samples         INTEGER         NOT NULL,
    window_hours    INTEGER         NOT NULL,
    computed_at     TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    UNIQUE (asset_tag, metric)
);

-- -----------------------------------------------------------------------------
-- 6. alerts — LOG HISTÓRICO das ocorrências operacionais
--    Cada desvio detectado vira uma linha, com a regra que disparou, o valor
--    medido, o limite de referência (externo), a recomendação inicial e o
--    contexto completo em JSONB para auditoria.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alerts (
    id              BIGSERIAL       PRIMARY KEY,
    asset_id        INTEGER         REFERENCES assets(id) ON DELETE CASCADE,
    asset_tag       VARCHAR(50)     NOT NULL,
    rule_code       VARCHAR(60)     NOT NULL,
    severity        VARCHAR(10)     NOT NULL CHECK (severity IN ('INFO','ALERTA','CRITICO')),
    source          VARCHAR(10)     NOT NULL CHECK (source IN ('RULE','ML','BASELINE')),
    metric          VARCHAR(40),
    value           NUMERIC(12,4),
    limit_value     NUMERIC(12,4),
    anomaly_score   NUMERIC(10,6),
    message         TEXT            NOT NULL,
    recommendation  TEXT,
    context         JSONB           NOT NULL DEFAULT '{}'::jsonb,
    status          VARCHAR(15)     NOT NULL DEFAULT 'OPEN'
                    CHECK (status IN ('OPEN','ACKNOWLEDGED','CLOSED')),
    detected_at     TIMESTAMPTZ     NOT NULL,
    run_id          UUID            NOT NULL,
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    closed_at       TIMESTAMPTZ,
    -- Idempotência: um mesmo desvio, na mesma leitura, não vira dois alertas.
    UNIQUE (asset_tag, rule_code, detected_at)
);

CREATE INDEX IF NOT EXISTS idx_alerts_tag_time ON alerts(asset_tag, detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_open ON alerts(status, severity) WHERE status = 'OPEN';

-- -----------------------------------------------------------------------------
-- 7. assets.health_status — estado de saúde ATUAL exibido na interface
--    Atualizado automaticamente pelo EventBot, sem intervenção manual.
-- -----------------------------------------------------------------------------
ALTER TABLE assets ADD COLUMN IF NOT EXISTS health_status VARCHAR(30)
    NOT NULL DEFAULT 'OPERACAO_NORMAL';
ALTER TABLE assets ADD COLUMN IF NOT EXISTS health_reason TEXT;
ALTER TABLE assets ADD COLUMN IF NOT EXISTS health_updated_at TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'assets_health_status_check'
    ) THEN
        ALTER TABLE assets ADD CONSTRAINT assets_health_status_check
            CHECK (health_status IN ('OPERACAO_NORMAL','ALERTA','CRITICO_MANUTENCAO'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_assets_health ON assets(health_status);

-- -----------------------------------------------------------------------------
-- 8. asset_health_history — histórico das MUDANÇAS de status (rastreabilidade)
--    Só grava quando o estado muda: o histórico conta a "vida" do ativo.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS asset_health_history (
    id              BIGSERIAL       PRIMARY KEY,
    asset_id        INTEGER         REFERENCES assets(id) ON DELETE CASCADE,
    asset_tag       VARCHAR(50)     NOT NULL,
    previous_status VARCHAR(30),
    new_status      VARCHAR(30)     NOT NULL,
    reason          TEXT,
    changed_by      VARCHAR(60)     NOT NULL DEFAULT 'event_bot',
    run_id          UUID,
    changed_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_health_hist_tag ON asset_health_history(asset_tag, changed_at DESC);


-- =============================================================================
-- Views de apoio
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 9. v_asset_context — o ENRIQUECIMENTO em uma única consulta.
--    Junta o ativo (dado da placa física, Sprint 2) com o contexto técnico
--    externo coletado por scraping: limites do catálogo do fabricante e o
--    limite de temperatura da classe de isolamento (IEC 60085).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_asset_context AS
SELECT
    a.id                        AS asset_id,
    a.tag,
    a.name,
    a.manufacturer,
    a.model,
    a.rated_power_kw,
    a.rated_voltage_v,
    a.rated_current_a,
    a.rated_rpm,
    a.health_status,
    a.health_reason,
    a.health_updated_at,
    p.name                      AS plant_name,
    ar.name                     AS area_name,
    c.model                     AS catalog_model,
    c.poles,
    c.frequency_hz,
    c.insulation_class,
    c.ip_rating,
    c.service_factor,
    c.efficiency_pct,
    c.ie_class,
    c.temp_alarm_c,
    c.temp_trip_c,
    c.vibration_alert_mm_s,
    c.vibration_critical_mm_s,
    c.voltage_tolerance_pct,
    c.overload_pct,
    c.vibration_criteria,
    c.source_url                AS catalog_source_url,
    t.max_hotspot_c             AS insulation_limit_c,
    t.source_url                AS insulation_source_url
FROM assets a
LEFT JOIN plants p            ON p.id = a.plant_id
LEFT JOIN areas  ar           ON ar.id = a.area_id
LEFT JOIN motor_catalog c     ON UPPER(c.model) = UPPER(a.model)
LEFT JOIN thermal_classes t   ON UPPER(t.old_iec_class) = UPPER(c.insulation_class);

-- -----------------------------------------------------------------------------
-- 10. v_active_alerts — ocorrências abertas, mais severas primeiro
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_active_alerts AS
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
    al.status
FROM alerts al
WHERE al.status = 'OPEN'
ORDER BY
    CASE al.severity WHEN 'CRITICO' THEN 0 WHEN 'ALERTA' THEN 1 ELSE 2 END,
    al.detected_at DESC;

-- -----------------------------------------------------------------------------
-- 11. v_asset_health — painel de saúde da planta (uma linha por ativo)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_asset_health AS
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
    COUNT(al.id) FILTER (WHERE al.status = 'OPEN' AND al.severity = 'CRITICO') AS open_critical,
    COUNT(al.id) FILTER (WHERE al.status = 'OPEN' AND al.severity = 'ALERTA')  AS open_alerta,
    COUNT(al.id) FILTER (WHERE al.status = 'OPEN' AND al.severity = 'INFO')    AS open_info
FROM assets a
LEFT JOIN plants p  ON p.id = a.plant_id
LEFT JOIN areas  ar ON ar.id = a.area_id
LEFT JOIN alerts al ON al.asset_tag = a.tag
GROUP BY a.id, a.tag, a.name, a.model, p.name, ar.name,
         a.health_status, a.health_reason, a.health_updated_at
ORDER BY
    CASE a.health_status
        WHEN 'CRITICO_MANUTENCAO' THEN 0
        WHEN 'ALERTA' THEN 1
        ELSE 2
    END,
    a.tag;
