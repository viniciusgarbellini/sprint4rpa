# 2. Comparativo de evolução — da Sprint 3 à entrega final

Este documento mostra **o que mudou entre a Sprint 3 e a apresentação final**,
com o "antes", o "depois", onde está no código e a evidência de cada avanço.

---

## 2.1 Linha do tempo do projeto

| Sprint | Data | Foco | Estado ao final |
|---|---|---|---|
| 1 | mai/2026 | Coleta, normalização, persistência e logs | 4 bots, bronze/silver, SCD2, auditoria — repositório `rpa-cs` |
| 2 | jun/2026 | Visualização operacional e representação do ativo | placa → cadastro, TAG ↔ localização, interface com login — `sprint2rpa` |
| 3 | ago/2026 | Inteligência operacional e apoio à decisão | scraping, baseline, Isolation Forest, regras, status, recomendação — `sprint3rpa` |
| **4** | **nov/2026** | **Consolidação e documentação final** | **plataforma única + camada de manutenção + resultados medidos — este repositório** |

---

## 2.2 Ponto de partida: o estado da Sprint 3

A Sprint 3 entregou o que o enunciado pedia (scraping + automação do ciclo de
ocorrências) e funcionava na demonstração. Ao consolidar o projeto e colocá-lo
para rodar **com dados chegando continuamente**, a equipe levantou os pontos
que limitavam a solução como um todo:

| # | Situação na Sprint 3 | Consequência |
|---|---|---|
| L1 | Três repositórios, três `docker-compose`, três interfaces, três orquestradores | para ver o fluxo coleta → decisão era preciso subir e integrar três stacks à mão |
| L2 | A stack da Sprint 3 não coletava: o histórico vinha do seed e a anomalia era **gravada direto no banco** | o ciclo nunca tinha sido exercitado com dado chegando de um sensor |
| L3 | O ciclo de eventos avaliava **só a leitura mais recente** | com coleta contínua, uma leitura ruidosa abre o alerta e a seguinte fecha ("pisca-pisca") |
| L4 | Isolation Forest com contaminação de 5 %, **nunca medida** | não se sabia quantos alarmes falsos o modelo gerava |
| L5 | O processo parava na **recomendação** | ninguém era avisado; nenhuma OS nascia; o alerta dependia de alguém olhar a tela |
| L6 | O status `ACKNOWLEDGED` existia no schema mas **não era usado**; e alerta reconhecido nunca fecharia (o fechamento só olhava `OPEN`) | o operador não tinha como assumir uma ocorrência |
| L7 | Todas as migrations eram **reexecutadas** a cada subida | inviável redefinir uma view numa migration nova |
| L8 | Três implementações diferentes do "esqueleto" de bot (auditoria, status, contagem) | comportamento divergente (ex.: lote vazio) e código triplicado |
| L9 | Simuladores da Sprint 1 geravam leituras **aleatórias uniformes** | não existe "normal" a aprender; ligar a inteligência neles geraria alarme o tempo todo |
| L10 | *Watermark* do `api_bot` só em memória | reinício do container repuxava tudo desde 1970 |
| L11 | Testes por sprint, sem CI; nenhum teste de integração com banco | regressões só apareceriam na demonstração |
| L12 | Sem indicadores de resultado (MTTA, SLA, alarme falso, latência) | resultados eram afirmados, não medidos |

---

## 2.3 Avanços realizados após a Sprint 3

| # | Avanço | Antes (Sprint 3) | Depois (final) | Onde | Evidência |
|---|---|---|---|---|---|
| A1 | **Consolidação em plataforma única** (L1) | 3 repos, 3 stacks, 3 UIs | 1 repo, 1 pacote `digitaltwin`, 1 banco, 1 compose (6 serviços), 1 orquestrador (10 RPAs), 1 interface | `src/digitaltwin/`, `docker-compose.yml`, `orchestrator.py` | [01 §1.2](01-documentacao-final.md#12-arquitetura-final) |
| A2 | **Pipeline ponta a ponta real** com falhas injetadas no equipamento simulado (L2, L9) | anomalia escrita em `readings_clean` | falha progressiva no simulador → `sensor_bot` → normalização → eventos → OS → aviso; 5 modos de falha | `services/sensor_simulator/app.py`, `tools/faults.py`, `tools/live_demo.py` | linhas do tempo em `evidencias/run_*/` |
| A3 | **Confirmação de ocorrências com histerese** (L3) | 1 leitura decide | abre com 2 de 3 leituras (ou na hora se romper limite crítico), fecha quando some de todas | `events/rules.py::confirm`, `events/bot.py` | benchmark: 102 → 22,7 aberturas falsas/1.000 só com a confirmação |
| A4 | **Calibração do Isolation Forest medida** (L4) | contaminação 5 % sem avaliação | 1 %, escolhida pela grade de calibração do benchmark | `config.py`, `intelligence/evaluation.py` | benchmark: 102 → **4,7** (−95 %), detecção 100 % mantida |
| A5 | **Camada 4: ordens de serviço automáticas com SLA** (L5) | — | CRÍTICO → OS imediata; ALERTA persistente → OS; prioridade/prazo do guia coletado; uma OS ativa por ativo+regra; OS vencida escalada | `maintenance/policy.py`, `maintenance/bot.py`, migration 004 | `evidencias/run_*/camada4_manutencao.txt` |
| A6 | **Notificações multicanal** com deduplicação e retentativa (L5) | — | alerta crítico, mudança de status, OS aberta/vencida → arquivo + webhook (Slack/Teams/Discord) | `maintenance/notifier.py`, tabela `notifications` | `data/outbox/notifications.jsonl`, `camada4_manutencao.txt` |
| A7 | **Ciclo de vida humano do alerta e da OS** (L6) | sem reconhecimento | operador reconhece (nota + auditoria); técnico inicia/conclui/cancela OS; alerta reconhecido também fecha sozinho; OS não fecha sem o técnico | `repository/intelligence.py`, `repository/maintenance.py`, `app/streamlit_app.py`, `app/auth.py` (papel `manutencao`) | `camada3_ocorrencias.txt` (colunas `acknowledged_by`, `closed_by`) |
| A8 | **Indicadores e relatório da frota** (L12) | — | MTTA, MTTR, SLA, OS atrasadas, notificações; relatório HTML/JSON diário | `repository/maintenance.py::kpis`, `reporting/fleet_report.py` | `evidencias/run_*/kpis.txt`, `relatorio_frota_*.html` |
| A9 | **Benchmark do detector** (L4, L12) | — | 1.500 leituras normais + 25 casos de falha rotulados; 4 configurações; grade de calibração | `intelligence/evaluation.py` | [`evidencias/benchmark/benchmark.md`](../../evidencias/benchmark/benchmark.md) |
| A10 | **Versionamento do schema** (L7) | todos os `.sql` a cada subida | `schema_migrations` com checksum; cada migration roda uma vez, em transação, com *advisory lock* | `db.py` | CI aplica as migrations duas vezes |
| A11 | **Classe-base única das RPAs** (L8) | 3 esqueletos | `AutomationBot` para os 10 bots; `IngestionBot` para os 4 de coleta | `bots.py`, `ingestion/base.py` | `tests/test_bots_base.py` |
| A12 | **Coleta retomável e simuladores realistas** (L9, L10) | aleatório; memória | regime físico por motor; legado com grade determinística; *watermark* lido do banco | `services/*`, `ingestion/api_bot.py` | `tests/test_simulators.py` |
| A13 | **Qualidade contínua** (L11) | 54 testes (S3), sem CI | 142 testes + integração de interface; ruff; GitHub Actions com PostgreSQL 16 | `tests/`, `.github/workflows/ci.yml` | pipeline do CI |
| A14 | **Modernização do código da Sprint 1** (feedback) | `from src.…`, `from __future__`, `typing.List` | pacote `digitaltwin.ingestion`, Python 3.12, tipagem moderna | `src/digitaltwin/ingestion/` | `ruff` (regra UP) passa limpo |

---

## 2.4 Antes × depois do fluxo

**Sprint 3 (demonstração):**

```mermaid
flowchart LR
    T[inject_anomaly<br/>grava no banco] --> RC[(readings_clean)]
    RC --> EB[event_bot<br/>última leitura]
    EB --> AL[(alerts + recomendação)]
    AL --> UI[tela]
    UI -.->|alguém precisa ver| Pessoa
```

**Versão final:**

```mermaid
flowchart LR
    Sen[sensor com falha<br/>progressiva] --> SB[sensor_bot] --> N[normalização SI<br/>+ qualidade] --> RC[(readings_clean)]
    RC --> EB[event_bot<br/>baseline · ML calibrado · regras<br/>confirmação 2-de-3]
    EB --> AL[(alerts · status)]
    AL --> MB[maintenance_bot]
    MB --> WO[(OS com SLA)]
    MB --> NT[notificação<br/>arquivo + webhook] --> Eq[equipe]
    Eq -->|reconhece · executa OS| AL & WO
    AL & WO --> KPI[KPIs + relatório]
```

---

## 2.5 Comparativo quantitativo

| Indicador | Sprint 3 | Final | Fonte |
|---|---|---|---|
| Repositórios para o fluxo completo | 3 | 1 | — |
| Serviços no compose | 4 (só S3) | 6 (todas as camadas) | `docker-compose.yml` |
| RPAs agendadas pelo mesmo orquestrador | 2 | 10 | `orchestrator.py` |
| Tabelas no schema | 16 (somando S1–S3) | 18 + controle de migrations (`schema_migrations`) | `db/migrations/` |
| Linhas de código Python (src) | 3.985 (S3) · 7.699 somando S1–S3 em 3 repos | 7.972 em 1 repo (com a camada nova) | `wc -l` |
| Testes automatizados | 54 (S3) · 102 somando S1–S3 | **142** + 4 de integração | `pytest` |
| Aberturas de alarme falso / 1.000 leituras normais | 102,0 | **4,7** | benchmark |
| Leituras normais com algum alarme falso | 12,07 % | **1,4 %** | benchmark |
| Falhas detectadas (25 casos) | 100 % | 100 % | benchmark |
| Latência média de detecção | 2,0 leituras | 2,4 leituras | benchmark (custo da confirmação) |
| Do alerta crítico à OS aberta | manual (não existia) | automático, no mesmo ciclo | linha do tempo `sobreaquecimento` |
| Equipe avisada | não | sim (arquivo + webhook) | `camada4_manutencao.txt` |

> **Sobre a latência:** a confirmação 2-de-3 custa em média +0,4 leitura para
> detectar (uma leitura = 1 minuto no benchmark). É o preço consciente de cortar
> 95 % das aberturas falsas. Limites críticos de regra não pagam esse preço:
> abrem na hora.

---

## 2.6 O que foi mantido (e por quê)

Nem tudo mudou — e isso também é uma decisão. Foram mantidos sem alteração de
comportamento: os parsers de scraping e seus snapshots, o motor de regras e os
limiares das seis regras, o baseline estatístico, o recomendador baseado no
guia, a normalização SI e o score de qualidade da Sprint 1, o pipeline da placa
e a associação TAG ↔ localização da Sprint 2. Os **102 testes** dessas partes
foram portados e continuam passando no repositório final, o que comprova que a
consolidação não quebrou o que já funcionava.
