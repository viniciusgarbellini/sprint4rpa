# Arquitetura — Sprint 3

## Visão geral

A Sprint 3 acrescenta uma **camada analítica** sobre a base das sprints
anteriores. Nada da coleta de sensores, do cadastro ou da navegação é reescrito:
a Sprint 3 conecta no mesmo PostgreSQL e adiciona duas frentes — o contexto
técnico externo (web scraping) e o ciclo automatizado de ocorrências.

```mermaid
flowchart LR
    subgraph EXT["Fontes externas (Pilar 1)"]
        W1[("🌐 IEC 60085<br/>classes térmicas")]
        W2[("🌐 IEC 60034-30<br/>rendimento IE3")]
        P[("🏭 Portal do fabricante<br/>catálogo + troubleshooting")]
    end

    subgraph RPA["RPAs (APScheduler)"]
        SB[ScrapingBot<br/>navega → extrai → valida → exporta]
        EB[EventBot<br/>baseline → modelo → regras → status]
    end

    subgraph INT["Inteligência"]
        BL[baseline.py<br/>média/desvio por ativo]
        DT[detector.py<br/>Isolation Forest]
        RU[rules.py<br/>motor de regras]
        RC[recommender.py<br/>apoio à decisão]
    end

    subgraph DB["PostgreSQL (mesma base das Sprints 1 e 2)"]
        TC[(thermal_classes)]
        EC[(efficiency_curve)]
        MC[(motor_catalog)]
        TG[(troubleshooting_guide)]
        AB[(asset_baselines)]
        AL[(alerts)]
        AH[(asset_health_history)]
        AS[(assets<br/>+ health_status)]
        RC1[(readings_clean — Sprint 1)]
        EL[(execution_logs)]
    end

    subgraph OUT["Saídas"]
        FILES[/"data/external/*.json + *.csv<br/>coleta_manifest.json"/]
        UI[Interface Streamlit<br/>status · alertas · ações]
    end

    W1 & W2 & P --> SB
    SB --> TC & EC & MC & TG
    SB --> FILES
    RC1 --> BL --> DT
    TC & EC & MC --> RU
    DT --> RU --> AL
    TG --> RC --> AL
    BL --> AB
    EB --> AL & AS & AH
    RU -.decide.-> EB
    AS --> UI
    AL --> UI
    SB & EB --> EL
```

## Componentes

| Módulo | Responsabilidade |
|---|---|
| `scraping/http_client.py` | rede: retry, timeout, cortesia, snapshot e modo offline |
| `scraping/parsers.py` | HTML → modelos validados (funções puras, testáveis sem rede) |
| `scraping/sources.py` | registro declarativo das fontes (URL, categoria, snapshot) |
| `scraping/exporter.py` | JSON + CSV + manifesto — a evidência da coleta |
| `scraping/bot.py` | RPA: navega, coleta, persiste, exporta e audita |
| `intelligence/baseline.py` | comportamento normal por ativo (média, desvio, p05/p95) |
| `intelligence/detector.py` | Isolation Forest + z-score → `AnomalyVerdict` |
| `events/rules.py` | cruza leitura × limites externos → ocorrências + status |
| `events/recommender.py` | anexa causas e ações do guia coletado |
| `events/bot.py` | RPA: ciclo completo por ativo, ponta a ponta |
| `repository.py` | todo o SQL das entidades novas, com proveniência |
| `orchestrator.py` | agenda as duas RPAs (cron), warm-up e shutdown gracioso |
| `app/streamlit_app.py` | interface: status, alertas, ações, contexto e histórico |
| `db.py` | conexão psycopg3 com retry + aplicador de migrations |

## Separação de responsabilidades (por que assim)

O corte dos módulos segue uma regra: **quem fala com o mundo externo não
interpreta, e quem interpreta não fala com o mundo externo.**

- `http_client` só sabe buscar bytes. Não conhece motor nem norma.
- `parsers` só sabe transformar HTML em modelo. Não abre conexão. Por isso os
  testes rodam contra o HTML gravado, sem rede.
- `bot` orquestra os dois e é o único que conhece o banco.

O mesmo vale no Pilar 2: `rules` e `recommender` são funções puras sobre modelos;
`bot` é quem lê e grava. É o que permite testar as seis regras e a política de
status com 30 testes que não sobem um container de banco.

## Fluxo de uma execução — RPA de scraping

```mermaid
sequenceDiagram
    autonumber
    participant Bot as ScrapingBot
    participant HTTP as http_client
    participant Web as Fonte (web / portal)
    participant FS as data/fixtures
    participant Prs as parsers
    participant Repo as Repository
    participant Out as data/external

    loop cada fonte
        Bot->>HTTP: fetch(url, fixture)
        HTTP->>Web: GET (retry x3, backoff)
        alt fonte respondeu
            Web-->>HTTP: HTML
            HTTP->>FS: grava snapshot (evidência)
        else rede falhou (modo auto)
            HTTP->>FS: lê snapshot → mode=offline
        end
        HTTP-->>Bot: FetchResult(html, mode)
        Bot->>Prs: parse_*(html)
        Prs-->>Bot: modelos Pydantic validados
        Bot->>Repo: upsert (+ source_url, mode, run_id)
    end
    Note over Bot: o catálogo tem um passo a mais:<br/>índice → descobre links → visita cada ficha
    Bot->>Out: JSON + CSV por fonte + manifesto
    Bot->>Repo: log_execution (execution_logs)
```

## Fluxo de uma execução — RPA de ocorrências

```mermaid
sequenceDiagram
    autonumber
    participant Bot as EventBot
    participant Repo as Repository
    participant BL as baseline
    participant DT as detector
    participant RU as rules
    participant RC as recommender

    Bot->>Repo: assets_with_context() (v_asset_context)
    loop cada ativo
        Bot->>Repo: readings_window(tag, 168 h)
        Bot->>BL: compute_baselines
        Bot->>Repo: upsert_baseline
        Bot->>DT: fit(histórico) + evaluate(última leitura)
        DT-->>Bot: AnomalyVerdict (score + z-scores)
        Bot->>Repo: efficiency_minimum(kW, polos, Hz)
        Bot->>RU: evaluate(leitura, contexto, veredito, referência)
        RU-->>Bot: lista de alertas (mais severo primeiro)
        loop cada alerta
            Bot->>Repo: troubleshooting_by_code(rule_code)
            Bot->>RC: enrich(alerta, guia)
            Bot->>Repo: insert_alert (ON CONFLICT DO NOTHING)
        end
        Bot->>Repo: close_resolved_alerts(tag, códigos ativos)
        Bot->>RU: decide_health(alertas, status anterior)
        Bot->>Repo: update_health (+ histórico se mudou)
    end
    Bot->>Repo: log_execution (execution_logs)
```

## Modelo de dados acrescentado

```mermaid
erDiagram
    assets ||--o{ alerts : "gera"
    assets ||--o{ asset_health_history : "historia"
    assets ||--o{ readings_clean : "mede"
    assets }o--|| motor_catalog : "model = model"
    motor_catalog }o--|| thermal_classes : "insulation_class = old_iec_class"
    alerts }o--|| troubleshooting_guide : "rule_code = code"
    assets ||--o{ asset_baselines : "aprende"

    assets {
        int id PK
        string tag UK
        string model
        string health_status "NOVO"
        text health_reason "NOVO"
        timestamptz health_updated_at "NOVO"
    }
    motor_catalog {
        string model UK
        numeric temp_alarm_c
        numeric temp_trip_c
        numeric vibration_alert_mm_s
        numeric vibration_critical_mm_s
        numeric voltage_tolerance_pct
        string source_url
        string scrape_mode
    }
    thermal_classes {
        string iec_class UK
        string old_iec_class
        numeric max_hotspot_c
    }
    efficiency_curve {
        numeric power_kw
        smallint poles
        smallint frequency_hz
        numeric efficiency_pct
    }
    troubleshooting_guide {
        string code UK
        text symptom
        jsonb probable_causes
        jsonb recommended_actions
    }
    alerts {
        bigint id PK
        string asset_tag
        string rule_code
        string severity
        string source
        numeric value
        numeric limit_value
        text recommendation
        string status
        timestamptz detected_at
    }
    asset_baselines {
        string asset_tag
        string metric
        numeric mean_value
        numeric stddev_value
        int samples
    }
```

A view **`v_asset_context`** é o coração do enriquecimento: uma linha por ativo
já com os limites do catálogo e o limite da classe de isolamento resolvidos. É
ela que o motor de regras consome — nenhuma regra faz JOIN por conta própria.

## Execução local (sem Docker)

Requer Python 3.12, um PostgreSQL acessível e o portal servido localmente.

```powershell
python -m venv .venv ; .\.venv\Scripts\activate       # Windows
pip install -r requirements.txt
$env:PYTHONPATH = "src"
$env:PORTAL_BASE_URL = "http://localhost:8000"

# terminal 1 — o portal que o robô navega
python -m http.server 8000 --directory portal/site

# terminal 2 — as automações
python -m sprint3.main seed
streamlit run src/sprint3/app/streamlit_app.py
```

> No Linux/Mac: `source .venv/bin/activate` e `export PYTHONPATH=src`.
> Sem portal no ar, use `SCRAPING_MODE=offline` — o robô lê os snapshots.

## Escalabilidade

| Eixo | Hoje (MVP) | Evolução |
|---|---|---|
| Fontes de scraping | 3 fontes declaradas em `sources.py` | nova fonte = 1 entrada + 1 parser; nenhum `if` novo no bot |
| Páginas com JavaScript | HTML estático via requests | trocar `_get_live` por Playwright — o resto do pipeline não muda |
| Modelo de anomalia | Isolation Forest por ativo, treinado a cada ciclo | modelo persistido + retreino agendado; a fronteira `AnomalyVerdict` já isola |
| Volume de ativos | laço sequencial (5 ativos, ~2,6 s) | paralelizar por ativo; o processamento já é independente |
| Volume de RPAs | 1 processo + APScheduler | Celery/Prefect mantendo as classes de bot |
| Regras | 6 regras em código, limites em banco | limiares por ativo (override em `motor_catalog`) sem tocar no código |
| Notificação | log histórico + interface | mesmo `Alert` publicado em e-mail/Teams a partir de `events/bot.py` |
