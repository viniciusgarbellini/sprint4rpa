# Digital Twin de Motores Elétricos Industriais — Versão Final (Sprint 4)

**RMs:** 561864 · 563217 · 561681 · 561711 · 564504

> Plataforma de RPA que leva o dado de um motor industrial **do sensor até a
> ordem de serviço**, sem digitação: coleta e padroniza (Sprint 1), representa o
> ativo na planta (Sprint 2), detecta desvios com contexto técnico externo e ML
> (Sprint 3) e — na versão final — **confirma a ocorrência, abre a OS, avisa a
> equipe e mede os próprios resultados** (Sprint 4).

| Sprint | Repositório | Entrega |
|---|---|---|
| 1 | [rpa-cs](https://github.com/viniciusgarbellini/rpa-cs) | coleta multi-fonte, normalização SI, bronze/silver, auditoria |
| 2 | [sprint2rpa](https://github.com/viniciusgarbellini/sprint2rpa) | placa → cadastro, TAG ↔ localização, interface com login |
| 3 | [sprint3rpa](https://github.com/viniciusgarbellini/sprint3rpa) | web scraping, baseline, Isolation Forest, regras, status, apoio à decisão |
| **4** | **este repositório** | **consolidação das três + camada de manutenção + resultados medidos** |

---

## 📚 Documentação da Sprint 4 (entregáveis)

| Entregável do enunciado | Documento |
|---|---|
| Documentação final do projeto (objetivos, arquitetura, funcionalidades, tecnologias) | [docs/sprint4/01-documentacao-final.md](docs/sprint4/01-documentacao-final.md) |
| Comparativo de evolução (Sprint 3 → final, com evidências) | [docs/sprint4/02-comparativo-evolucao.md](docs/sprint4/02-comparativo-evolucao.md) |
| Resultados e diferenciais | [docs/sprint4/03-resultados-e-diferenciais.md](docs/sprint4/03-resultados-e-diferenciais.md) |
| Pendências e melhorias futuras (inclui "Ir além") | [docs/sprint4/04-pendencias-e-melhorias.md](docs/sprint4/04-pendencias-e-melhorias.md) |
| Roteiro da apresentação final | [docs/sprint4/05-roteiro-apresentacao.md](docs/sprint4/05-roteiro-apresentacao.md) |
| Evidências de execução | [evidencias/](evidencias/) — execução real, linhas do tempo, benchmark |
| Documentos técnicos das sprints anteriores | [docs/historico/](docs/historico/) |

---

## Em números

| | Sprint 3 | **Versão final** |
|---|---|---|
| Repositórios / stacks para ver o fluxo inteiro | 3 / 3 | **1 / 1** |
| RPAs orquestradas juntas | 2 | **10** |
| Fluxo coberto | leitura já gravada → alerta + recomendação | **sensor → normalização → alerta confirmado → OS → notificação → KPI** |
| Aberturas de alarme falso por 1.000 leituras normais ¹ | 102,0 | **4,7** (−95 %) |
| Falhas detectadas nos 25 cenários rotulados ¹ | 100 % | **100 %** |
| Testes automatizados | 54 | **142** (+ integração com PostgreSQL no CI) |

¹ [`evidencias/benchmark/benchmark.md`](evidencias/benchmark/benchmark.md) — mesmo
conjunto de dados, configuração da Sprint 3 × configuração final.

---

## Arquitetura

```mermaid
flowchart LR
    subgraph C1["Camada 1 · Coleta"]
        sensor[sensor_bot] & api[api_bot] & file[file_bot] & manual[manual_bot]
    end
    subgraph C2["Camada 2 · Cadastro"]
        placa[nameplate_bot] & assoc[association_bot]
    end
    subgraph C3["Camada 3 · Inteligência"]
        scr[scraping_bot] --> ev[event_bot<br/>baseline · ML · regras<br/>confirmação 2-de-3]
    end
    subgraph C4["Camada 4 · Manutenção"]
        mt[maintenance_bot<br/>OS · SLA · avisos] --> rp[report_bot]
    end
    C1 --> DB[(PostgreSQL)]
    C2 --> DB
    DB --> ev --> DB
    DB --> mt
    mt -->|webhook / arquivo| Equipe
    DB --> UI[Interface Streamlit<br/>operador · técnico · admin]
```

Detalhes: [01 — Documentação final](docs/sprint4/01-documentacao-final.md).

---

## Como rodar

### Com Docker (recomendado)

Pré-requisitos: Docker + Compose v2; portas livres 5432, 8000, 8001, 8002, 8501.

```bash
cp .env.example .env
docker compose up --build -d                                   # 6 serviços
docker compose run --rm app python -m digitaltwin.main seed    # cadastro + 7 dias + contexto
```

Abra **http://localhost:8501** e entre com:

| Usuário | Senha | Papel | Pode |
|---|---|---|---|
| `operador` | `operador123` | operador | consultar, reconhecer ocorrências |
| `tecnico` | `tecnico123` | manutenção | + iniciar/concluir ordens de serviço |
| `admin` | `admin123` | admin | + disparar RPAs, enviar placa, injetar falhas |

### Sem Docker (venv + PostgreSQL local)

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # ajuste POSTGRES_* e as URLs
# simuladores (dois terminais)
python services/legacy_api/app.py
python services/sensor_simulator/app.py
# plataforma
PYTHONPATH=src python -m digitaltwin.main seed
PYTHONPATH=src python -m digitaltwin.main run       # orquestrador
PYTHONPATH=src streamlit run src/digitaltwin/app/streamlit_app.py
```

---

## Demonstração: uma falha do sensor até a OS

```bash
# 1) o motor começa a superaquecer (falha progressiva no simulador de sensores)
docker compose run --rm app python -m digitaltwin.main fault MTR-001 sobreaquecimento

#    em ~1–3 minutos, sem nenhuma intervenção:
#    🟢 → 🟡 ALERTA → 🔴 CRÍTICO · OS-000001 (ALTA, prazo 8 h) · notificações entregues

# 2) a causa é resolvida no equipamento
docker compose run --rm app python -m digitaltwin.main clear MTR-001
#    o ativo volta a 🟢 sozinho; a OS fica sinalizada para o técnico encerrar com notas
```

Outras falhas: `rolamento`, `sobrecarga`, `subtensao`, `anomalia_sutil` (dentro
dos limites do fabricante — só o baseline/ML percebem). A linha do tempo real
desses cenários está em [`evidencias/`](evidencias/).

Notificações: `data/outbox/notifications.jsonl` (sempre) e o webhook definido em
`NOTIFY_WEBHOOK_URL` (Slack, Teams, Discord…).

---

## Comandos

```text
python -m digitaltwin.main <comando>

  init                     aplica migrations pendentes
  run                      orquestrador (10 RPAs agendadas)
  once <bot>               uma RPA: api sensor file manual nameplate association
                           scraping events maintenance report
  cycle                    um ciclo completo do pipeline
  seed                     dados de demonstração (via RPAs)
  fault <TAG> <modo>       injeta falha no simulador · clear <TAG> encerra
  anomaly [TAG] [perfil]   modo sem simulador (critico | alerta) · normalize [TAG]
  benchmark                avalia o detector em cenários rotulados (sem banco)
  report                   relatório da frota (HTML + JSON) em reports/
  evidence                 exporta evidências em evidencias/run_<data>/
```

---

## Qualidade

```bash
docker compose run --rm app pytest            # 142 testes, sem banco e sem rede
docker compose run --rm app ruff check src tests services
docker compose run --rm app python -m digitaltwin.main benchmark
```

O CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) roda lint, testes e
benchmark e, num segundo job com PostgreSQL 16, aplica as migrations duas vezes
(idempotência), faz o seed, provoca uma ocorrência crítica ponta a ponta
(alerta → status → OS), confere a normalização automática e abre todas as
páginas da interface com os três papéis.

---

## Como os feedbacks foram tratados

| Feedback | Tratamento na versão final |
|---|---|
| **Sprint 1** — confusão de versões do Python e estrutura antiga de módulos | Python **3.12** único (`pyproject.toml` + `Dockerfile`); todo o código da Sprint 1 foi portado para o pacote `digitaltwin` em src-layout, sem `from __future__`, sem `typing.List/Optional`, imports absolutos do pacote (antes `from src.…`) |
| **Sprint 2** — faltou documentação; atenção ao enunciado | este README mapeia cada entregável da Sprint 4 a um documento; cada critério de avaliação tem seção própria nos documentos 02–04; evidências geradas pela própria plataforma |

---

## Licença
Projeto acadêmico — uso livre para fins educacionais.
