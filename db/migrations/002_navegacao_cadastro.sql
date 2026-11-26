-- =============================================================================
-- Migration 002 — Camada 2 (origem: Sprint 2) · Navegação e cadastro do ativo
-- =============================================================================
-- Hierarquia planta → área → ativo, vínculo Ativo ↔ TAG ↔ Localização,
-- proveniência da extração da placa do motor e auditoria de acesso.
-- Na versão consolidada a seção "0. garantia mínima das tabelas-base" da
-- Sprint 2 foi removida: as tabelas-base vêm da migration 001.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. plants — Plantas industriais (topo da hierarquia de navegação)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS plants (
    id          SERIAL          PRIMARY KEY,
    code        VARCHAR(30)     UNIQUE NOT NULL,   -- ex.: 'PLT-SP'
    name        VARCHAR(200)    NOT NULL,          -- ex.: 'Planta São Paulo'
    city        VARCHAR(120),
    created_at  TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 2. areas — Áreas/setores dentro de uma planta (nível intermediário)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS areas (
    id          SERIAL          PRIMARY KEY,
    plant_id    INTEGER         NOT NULL REFERENCES plants(id) ON DELETE CASCADE,
    code        VARCHAR(30)     NOT NULL,          -- ex.: 'A-BOMBAS'
    name        VARCHAR(200)    NOT NULL,          -- ex.: 'Bombeamento'
    created_at  TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    UNIQUE (plant_id, code)
);

CREATE INDEX IF NOT EXISTS idx_areas_plant ON areas(plant_id);

-- -----------------------------------------------------------------------------
-- 3. assets — vínculo com a localização hierárquica
--    Mantém a coluna legada `location` (texto livre da Sprint 1) e adiciona
--    o vínculo estruturado plant_id / area_id usado na navegação.
-- -----------------------------------------------------------------------------
ALTER TABLE assets ADD COLUMN IF NOT EXISTS plant_id INTEGER REFERENCES plants(id);
ALTER TABLE assets ADD COLUMN IF NOT EXISTS area_id  INTEGER REFERENCES areas(id);

CREATE INDEX IF NOT EXISTS idx_assets_plant ON assets(plant_id);
CREATE INDEX IF NOT EXISTS idx_assets_area  ON assets(area_id);

-- -----------------------------------------------------------------------------
-- 4. asset_nameplates — Rastreio da extração da placa do motor (provenance)
--    Cada execução da RPA de placa registra aqui de onde vieram os dados que
--    preencheram o cadastro (imagem de origem, texto "OCR", campos extraídos,
--    confiança e quem/o quê executou). Atende rastreabilidade + Digital Twin.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS asset_nameplates (
    id              BIGSERIAL       PRIMARY KEY,
    asset_id        INTEGER         REFERENCES assets(id) ON DELETE CASCADE,
    tag             VARCHAR(50)     NOT NULL,
    source_image    VARCHAR(300)    NOT NULL,      -- caminho/nome da imagem da placa
    ocr_text        TEXT,                          -- texto lido da imagem (OCR)
    extracted       JSONB           NOT NULL,      -- campos estruturados extraídos
    ocr_confidence  NUMERIC(3,2)    CHECK (ocr_confidence BETWEEN 0 AND 1),
    extracted_by    VARCHAR(100)    NOT NULL DEFAULT 'nameplate_bot',
    extracted_at    TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nameplates_tag ON asset_nameplates(tag, extracted_at DESC);

-- -----------------------------------------------------------------------------
-- 5. access_logs — Auditoria de acesso/consulta (controle de acesso)
--    Registra login e consultas operacionais na interface. Atende o requisito
--    não-funcional "rastreabilidade e controle no acesso às informações".
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS access_logs (
    id          BIGSERIAL       PRIMARY KEY,
    username    VARCHAR(100)    NOT NULL,
    role        VARCHAR(30)     NOT NULL,
    action      VARCHAR(60)     NOT NULL,          -- LOGIN | LOGIN_FAIL | VIEW_ASSET | SEARCH_TAG | RUN_RPA
    target      VARCHAR(200),                      -- ex.: TAG consultada
    at          TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_access_logs_at ON access_logs(at DESC);

-- -----------------------------------------------------------------------------
-- 6. View: v_asset_location — Mapeamento Ativo ↔ TAG ↔ Localização
--    Núcleo da consistência exigida na avaliação: uma linha por ativo com sua
--    TAG e sua localização hierárquica resolvida (planta + área).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_asset_location AS
SELECT
    a.id                AS asset_id,
    a.tag,
    a.name,
    a.status,
    p.id                AS plant_id,
    p.code              AS plant_code,
    p.name              AS plant_name,
    ar.id               AS area_id,
    ar.code             AS area_code,
    ar.name             AS area_name,
    a.location          AS location_legacy
FROM assets a
LEFT JOIN plants p ON p.id = a.plant_id
LEFT JOIN areas  ar ON ar.id = a.area_id;

-- -----------------------------------------------------------------------------
-- 7. View: v_navigation — Contagem de ativos por planta/área (árvore de navegação)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_navigation AS
SELECT
    p.id    AS plant_id,
    p.code  AS plant_code,
    p.name  AS plant_name,
    ar.id   AS area_id,
    ar.code AS area_code,
    ar.name AS area_name,
    COUNT(a.id) AS asset_count
FROM plants p
LEFT JOIN areas  ar ON ar.plant_id = p.id
LEFT JOIN assets a  ON a.area_id = ar.id
GROUP BY p.id, p.code, p.name, ar.id, ar.code, ar.name
ORDER BY p.name, ar.name;
