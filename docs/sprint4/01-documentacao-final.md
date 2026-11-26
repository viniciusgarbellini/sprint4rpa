# 1. Documentação final da solução

> **Digital Twin de Motores Elétricos Industriais** — plataforma de RPA que
> coleta, organiza, interpreta e transforma em ação de manutenção os dados de
> motores elétricos de uma planta industrial.

Este documento descreve a solução **como ela está na entrega final**: objetivo,
arquitetura, componentes, funcionalidades, modelo de dados, tecnologias e as
decisões técnicas que a sustentam. A evolução em relação à Sprint 3 está em
[02 — Comparativo de evolução](02-comparativo-evolucao.md).

---

## 1.1 Problema e objetivo

**Contexto.** Em uma planta típica, os dados de um motor estão espalhados:
sensores IoT em unidades diferentes (°F, kV, hp, in/s), um sistema legado de
manutenção com o cadastro, planilhas de ronda preenchidas à mão, remessas CSV do
PCM, a placa física do motor e os limites técnicos em catálogos de fabricantes e
normas IEC. Sem padronização nem histórico, a manutenção é reativa: o problema é
percebido quando o motor já parou.

**Objetivo geral.** Construir, com conceitos de RPA, um Digital Twin que:

1. **colete e padronize** automaticamente os dados de todas as fontes;
2. **represente** cada ativo físico (TAG, localização, placa, limites técnicos);
3. **detecte** desvios e anomalias comparando o comportamento atual com o
   esperado (limites externos + baseline do próprio ativo + modelo de ML);
4. **aja** sem intervenção manual: registre a ocorrência, atualize o status de
   saúde, sugira a ação inicial, **abra a ordem de serviço e avise a equipe**.

| Objetivo definido nas sprints | Onde foi atendido |
|---|---|
| Coleta, padronização, persistência histórica e rastreabilidade (Sprint 1) | Camada 1 — `ingestion/` |
| Navegação planta → área → ativo, associação TAG/localização, placa → cadastro (Sprint 2) | Camada 2 — `registry/` + interface |
| Contexto técnico externo por scraping, baseline, ML, regras, status e apoio à decisão (Sprint 3) | Camada 3 — `scraping/`, `intelligence/`, `events/` |
| Consolidação, resultados mensuráveis e fechamento do ciclo até a ação (Sprint 4) | Camada 4 — `maintenance/`, `reporting/` + benchmark + CI |

---

## 1.2 Arquitetura final

### Visão de contexto

```mermaid
flowchart LR
    subgraph Fontes
        S[Sensores IoT<br/>simulador HTTP]
        L[Sistema legado<br/>cadastro + medições]
        F[Remessas CSV<br/>do PCM]
        M[Planilhas de ronda<br/>.xlsx]
        P[Imagem da placa<br/>do motor]
        W[Web: IEC 60085,<br/>IEC 60034-30, portal<br/>do fabricante]
    end

    subgraph Plataforma["Plataforma Digital Twin (um orquestrador, um banco)"]
        C1[Camada 1<br/>Coleta e normalização]
        C2[Camada 2<br/>Cadastro e navegação]
        C3[Camada 3<br/>Contexto + inteligência<br/>+ ocorrências]
        C4[Camada 4<br/>Manutenção e<br/>notificação]
        DB[(PostgreSQL 16)]
    end

    subgraph Pessoas
        O[Operador]
        T[Técnico de manutenção]
        A[Administrador]
    end

    S & L & F & M --> C1
    P & L --> C2
    W --> C3
    C1 & C2 & C3 & C4 <--> DB
    C4 -->|webhook / caixa de saída| T
    DB --> UI[Interface Streamlit<br/>login + papéis]
    UI --> O & T & A
```

### Camadas e componentes

```mermaid
flowchart TB
    subgraph C1["Camada 1 — Coleta (origem: Sprint 1)"]
        direction LR
        sb[sensor_bot] --> base
        ab[api_bot] --> base
        fb[file_bot] --> base
        mb[manual_bot] --> base
        base["IngestionBot<br/>bronze → normaliza SI → valida/score → silver"]
    end
    subgraph C2["Camada 2 — Cadastro e navegação (origem: Sprint 2)"]
        direction LR
        nb[nameplate_bot<br/>placa → cadastro]
        asb[association_bot<br/>TAG ↔ planta ↔ área]
    end
    subgraph C3["Camada 3 — Inteligência (origem: Sprint 3, evoluída)"]
        direction LR
        scr[scraping_bot<br/>limites técnicos externos]
        eb["event_bot<br/>baseline + Isolation Forest + regras<br/>+ confirmação 2-de-3 (Sprint 4)"]
    end
    subgraph C4["Camada 4 — Manutenção (Sprint 4)"]
        direction LR
        mtb[maintenance_bot<br/>OS + SLA + notificações]
        rb[report_bot<br/>relatório da frota]
    end
    C1 --> rc[(readings_clean)]
    C2 --> as[(assets / plants / areas)]
    scr --> ctx[(motor_catalog · thermal_classes<br/>efficiency_curve · troubleshooting_guide)]
    rc & as & ctx --> eb
    eb --> al[(alerts · asset_health_history<br/>assets.health_status)]
    al --> mtb
    mtb --> wo[(work_orders · notifications)]
    al & wo --> rb
```

Todos os dez bots herdam a mesma classe-base (`bots.AutomationBot`), que
garante `run_id`, auditoria em `execution_logs`, status SUCCESS/PARTIAL/FAILED e
isolamento de falhas. Um único orquestrador (`orchestrator.py`, APScheduler)
agenda os dez em cadências próprias.

### Implantação (Docker Compose)

| Serviço | Imagem / build | Porta | Papel |
|---|---|---|---|
| `postgres` | postgres:16-alpine | 5432 | banco único das quatro camadas |
| `portal` | python:3.12-slim (`http.server`) | 8000 | portal técnico do fabricante (alvo do scraping) |
| `legacy-api` | `services/legacy_api` (FastAPI) | 8001 | sistema legado: cadastro + medições |
| `sensor-sim` | `services/sensor_simulator` (FastAPI) | 8002 | sensores IoT com injeção de falhas |
| `app` | `Dockerfile` | — | orquestrador das 10 RPAs |
| `dashboard` | `Dockerfile` (Streamlit) | 8501 | interface operacional |

---

## 1.3 Fluxo de dados ponta a ponta

```mermaid
sequenceDiagram
    autonumber
    participant Sen as Sensor (simulador)
    participant C1 as sensor_bot
    participant DB as PostgreSQL
    participant EB as event_bot
    participant MB as maintenance_bot
    participant Eq as Equipe (interface / webhook)

    Sen->>C1: GET /readings (°F, kV, hp, in/s)
    C1->>DB: readings_raw (bronze, idempotente)
    C1->>DB: readings_clean (SI + score de qualidade)
    C1->>Sen: POST /ack (at-least-once)
    EB->>DB: janela histórica + contexto externo (v_asset_context)
    EB->>EB: baseline · Isolation Forest · 6 regras · confirmação 2-de-3
    EB->>DB: alerts (+ recomendação do guia) · health_status · histórico
    MB->>DB: alertas que pedem OS (CRÍTICO na hora; ALERTA persistente)
    MB->>DB: work_orders (prioridade e prazo do guia)
    MB->>DB: notifications (dedupe)
    MB->>Eq: entrega (arquivo + webhook), retentativa até 3x
    Eq->>DB: reconhece alerta · inicia/conclui OS (auditado)
```

Linha do tempo real desse fluxo, gerada pela plataforma: ver
[`evidencias/run_*/linha_do_tempo_MTR-001_sobreaquecimento.md`](../../evidencias/).

---

## 1.4 Funcionalidades

### Camada 1 — Coleta, normalização e histórico

| Funcionalidade | Detalhe |
|---|---|
| 4 RPAs de coleta | sensores IoT (pull + ack), sistema legado (REST), pasta de drop CSV (com arquivamento e `.failed`), planilhas `.xlsx` de ronda |
| Normalização SI | °F/K → °C, kV/mV → V, mA → A, W/hp/MW → kW, m/s/in/s → mm/s, ISO 8601/epoch → UTC |
| Qualidade do dado | flags `missing`, `out_of_range`, `errors`, `future_timestamp` + `quality_score` 0–1 |
| Camadas bronze/silver | `readings_raw` (payload original, imutável) → `readings_clean` |
| Idempotência | `UNIQUE (source, source_id)` e `UNIQUE (raw_id)` |
| Histórico do cadastro | SCD tipo 2 em `assets_history` (quem mudou, quando e por quê) |
| *Watermark* persistente (Sprint 4) | o `api_bot` retoma do último dado recebido mesmo após reinício |

### Camada 2 — Cadastro e navegação

| Funcionalidade | Detalhe |
|---|---|
| Placa → cadastro | pipeline imagem → texto → campos (regex tolerante a ruído) → `assets`, com proveniência em `asset_nameplates` |
| Associação TAG ↔ localização | RPA lê o layout da planta, faz upsert de planta/área e vincula a TAG; pendências registradas |
| Navegação | planta → área → ativo e busca por TAG |
| Controle de acesso | login com papéis `operador`, `manutencao` (Sprint 4) e `admin`; matriz de permissões; `access_logs` |

### Camada 3 — Contexto externo, inteligência e ocorrências

| Funcionalidade | Detalhe |
|---|---|
| Web scraping | 4 fontes (IEC 60085 e IEC 60034-30 ao vivo na web, catálogo e troubleshooting do portal do fabricante); o robô **navega** índice → fichas; modo `auto/live/offline` com snapshots |
| Evidência da coleta | JSON + CSV por fonte + manifesto em `data/external/` |
| Baseline por ativo | média, desvio, p05/p95 por métrica (janela de 7 dias, teto de 2.000 leituras) |
| Isolation Forest | por ativo, multivariado, contaminação calibrada em 1 % (Sprint 4) |
| Motor de regras | 6 regras: sobreaquecimento, vibração (ISO 10816-3), corrente × fator de serviço, tensão (IEC 60034-1), comportamento anômalo, rendimento (IE3) |
| Confirmação / histerese (Sprint 4) | abre com 2 de 3 leituras (ou na hora se romper limite crítico), mantém enquanto aparecer, fecha quando some |
| Status de saúde | Operação Normal / Alerta / Crítico–Manutenção, com histórico de transições |
| Apoio à decisão | recomendação montada a partir do guia coletado (sem `if` com texto no código) |

### Camada 4 — Manutenção, notificação e indicadores (Sprint 4)

| Funcionalidade | Detalhe |
|---|---|
| Ordens de serviço automáticas | CRÍTICO → OS imediata; ALERTA que persiste > 30 min → OS (escalonamento); uma OS ativa por ativo+regra |
| SLA | prioridade e prazo vindos do guia de troubleshooting; OS vencida é escalada por notificação |
| Notificações | alerta crítico, mudança de status, OS aberta, OS vencida; deduplicadas; canais arquivo (sempre) + webhook (Slack/Teams/Discord) |
| Ciclo de vida humano | operador **reconhece** o alerta (nota + auditoria); técnico **inicia/conclui/cancela** a OS |
| Indicadores | MTTA, MTTR do alerta, SLA de OS, OS atrasadas, notificações entregues, ocorrências por regra |
| Relatório da frota | HTML autocontido + JSON gerados diariamente (passagem de turno) |
| Benchmark do detector | cenários rotulados, taxa de alarme falso, detecção e latência por configuração |

---

## 1.5 Modelo de dados

Quatro migrations versionadas, aplicadas uma única vez cada (controle em
`schema_migrations`):

| Migration | Origem | Tabelas / views |
|---|---|---|
| `001_base_coleta.sql` | Sprint 1 | `assets`, `assets_history`, `readings_raw`, `readings_clean`, `execution_logs`, `v_assets_current` |
| `002_navegacao_cadastro.sql` | Sprint 2 | `plants`, `areas`, `asset_nameplates`, `access_logs`, `v_asset_location`, `v_navigation` |
| `003_inteligencia.sql` | Sprint 3 | `thermal_classes`, `efficiency_curve`, `motor_catalog`, `troubleshooting_guide`, `asset_baselines`, `alerts`, `asset_health_history`, `v_asset_context`, `v_active_alerts`, `v_asset_health` |
| `004_manutencao_notificacao.sql` | Sprint 4 | colunas de ciclo de vida em `alerts`, `work_orders`, `notifications`, `v_work_orders`, views redefinidas |

```mermaid
erDiagram
    plants ||--o{ areas : contem
    areas ||--o{ assets : localiza
    assets ||--o{ assets_history : "versões (SCD2)"
    assets ||--o{ asset_nameplates : "placa"
    assets ||--o{ readings_clean : mede
    readings_raw ||--|| readings_clean : normaliza
    motor_catalog ||--o{ assets : "limites por modelo"
    thermal_classes ||--o{ motor_catalog : "classe de isolamento"
    assets ||--o{ alerts : gera
    troubleshooting_guide ||--o{ alerts : "recomendação (rule_code)"
    assets ||--o{ asset_health_history : transições
    alerts ||--o| work_orders : origina
    assets ||--o{ work_orders : recebe
    work_orders ||--o{ notifications : avisa
```

---

## 1.6 Tecnologias

| Camada | Tecnologia | Por quê |
|---|---|---|
| Linguagem | Python **3.12** (única, igual no Docker e no `pyproject.toml`) | feedback da Sprint 1: sem ambiguidade de versão |
| Estrutura | src-layout, `enum.StrEnum`, `X \| None`, `collections.abc` | estrutura moderna de módulos (feedback da Sprint 1) |
| Validação | Pydantic 2 + pydantic-settings | contrato na fronteira; configuração 12-factor |
| Persistência | PostgreSQL 16 + psycopg 3 | ACID para rastreabilidade, JSONB para payload bruto e contexto |
| Agendamento | APScheduler (cron) | uma cadência por RPA, sem infraestrutura extra |
| Scraping | requests + Tenacity + BeautifulSoup | retry exponencial, timeout, User-Agent identificável |
| ML | scikit-learn (Isolation Forest) | não supervisionado (não há histórico rotulado de falhas), multivariado, treino em ms |
| Imagem | Pillow | geração e leitura da placa do motor |
| Planilhas | openpyxl | RPA de ronda |
| Simuladores | FastAPI + Uvicorn | sensores IoT e sistema legado como serviços HTTP reais |
| Interface | Streamlit + Plotly | navegação, dashboards e ações do operador |
| Logs | Loguru (JSON) | auditável por `run_id` |
| Qualidade | pytest (142 testes), ruff, GitHub Actions | CI com lint, testes, benchmark e integração com PostgreSQL |
| Implantação | Docker + Compose | stack única reprodutível |

---

## 1.7 Decisões técnicas da versão final

| # | Decisão | Alternativas consideradas | Justificativa |
|---|---|---|---|
| D1 | **Consolidar as três sprints em um repositório, um pacote e um banco** | manter três stacks separadas | o fluxo só existe ponta a ponta; três stacks impediam demonstrar coleta → ação e triplicavam infraestrutura |
| D2 | **Classe-base única de RPA** (`AutomationBot`) | manter os três esqueletos | três implementações da mesma auditoria divergiam em detalhes (status de lote vazio, metadados); uma garante o mesmo contrato para os 10 bots |
| D3 | **Controle de versão do schema** (`schema_migrations`) | reaplicar todos os `.sql` a cada subida | a migration 004 redefine views da 003; reaplicar tudo quebraria. Cada arquivo roda uma vez, com checksum |
| D4 | **Confirmação 2-de-3 com histerese** | avaliar só a última leitura (Sprint 3); média móvel | com coleta contínua, a avaliação pontual faz o alerta "piscar". Exceção: limite crítico de regra abre na hora (segurança) |
| D5 | **Contaminação do Isolation Forest 5 % → 1 %** | manter 5 %; remover o modelo | o benchmark mostrou 102 aberturas falsas/1.000 leituras com 5 %; com 1 % + confirmação, 4,7, sem perder detecção ([03](03-resultados-e-diferenciais.md)) |
| D6 | **OS não fecha sozinha** quando o sinal normaliza | fechar automaticamente | normalizar o sinal não prova que a causa foi tratada; a OS é sinalizada (`condition_cleared_at`) e o técnico encerra com notas |
| D7 | **Notificação desacoplada em caixa de saída** com `dedupe_key` | enviar direto no `event_bot` | detecção não depende da rede; retentativa e deduplicação em um só lugar; arquivo como canal à prova de falha |
| D8 | **Falhas injetadas no simulador**, não no banco | escrever a leitura anômala direto em `readings_clean` (Sprint 3) | a demonstração percorre o pipeline real inteiro; a ferramenta antiga continua como modo sem simulador |
| D9 | **Simulador com regime físico por ativo** | leituras aleatórias uniformes (Sprint 1) | dado aleatório não tem "normal" a aprender; o mesmo regime alimenta histórico, simulador e benchmark |
| D10 | **Prioridade e prazo da OS vindos do guia coletado** | tabela fixa no código | mesma filosofia da recomendação da Sprint 3: conteúdo externo muda o SLA sem mexer no Python |

As decisões das sprints anteriores (PostgreSQL relacional, bronze/silver,
SCD tipo 2, portal próprio como alvo do scraping, Isolation Forest, regra sem
limite não dispara etc.) continuam válidas e estão documentadas em
[`docs/historico/`](../historico/).

---

## 1.8 Estrutura do repositório

```
.
├── README.md                     ← porta de entrada (como rodar, demonstração)
├── docker-compose.yml            ← stack única (6 serviços)
├── Dockerfile · requirements.txt · pyproject.toml · .env.example
├── .github/workflows/ci.yml      ← lint + testes + benchmark + integração PostgreSQL
├── db/migrations/                ← 001 (S1) · 002 (S2) · 003 (S3) · 004 (S4)
├── services/
│   ├── sensor_simulator/         ← sensores IoT + injeção de falhas
│   └── legacy_api/               ← sistema legado (cadastro + medições)
├── portal/site/                  ← portal do fabricante (alvo do scraping)
├── src/digitaltwin/
│   ├── config.py · db.py · logger.py · models.py · bots.py
│   ├── orchestrator.py · main.py (CLI)
│   ├── ingestion/    base · normalizer · validator · sensor/api/file/manual_bot
│   ├── registry/     nameplate_extractor · nameplate_bot · association_bot
│   ├── scraping/     http_client · parsers · sources · exporter · bot
│   ├── intelligence/ baseline · detector · evaluation (benchmark)
│   ├── events/       rules (+ confirmação) · recommender · bot
│   ├── maintenance/  policy · notifier · bot
│   ├── reporting/    fleet_report
│   ├── repository/   audit · ingestion · registry · intelligence · maintenance
│   ├── app/          streamlit_app · auth
│   └── tools/        seed_demo · live_demo · faults · inject_anomaly ·
│                     gen_field_data · gen_nameplates · export_evidence
├── data/             external/ (evidência do scraping) · fixtures/ · associations/
├── tests/            16 arquivos, 142 testes (sem banco e sem rede)
├── evidencias/       execução real da versão final + benchmark + histórico S1/S3
└── docs/
    ├── sprint4/      ← documentação desta entrega
    └── historico/    ← documentos técnicos das Sprints 1, 2 e 3
```
