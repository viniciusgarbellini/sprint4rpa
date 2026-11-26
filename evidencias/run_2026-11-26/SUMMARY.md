# Evidências de execução — versão final (Sprint 4)

Gerado em 2026-11-26 a partir do banco PostgreSQL da execução.

| Camada | Indicador | Valor |
|---|---|---|
| 1 — Coleta | fontes com leituras (8 dias) | **5** (file, legacy_api, manual, seed, sensor_iot) |
| 1 — Coleta | leituras normalizadas (8 dias) | **4491** |
| 2 — Cadastro | ativos com TAG ↔ planta ↔ área | **5/5** |
| 3 — Contexto | registros técnicos externos | **176** |
| 3 — Ocorrências | alertas registrados | **8** (ativos com crítico: MTR-001, MTR-002) |
| 3 — Ocorrências | transições automáticas de status | **9** |
| 4 — Manutenção | ordens de serviço abertas automaticamente | **2** |
| 4 — Manutenção | notificações entregues | **13/13** |
| KPIs | MTTA (min) · MTTR do alerta (min) · SLA cumprido | **0.2 · 2.2 · 100.0 %** |
| Auditoria | execuções de RPA registradas (24 h) | **184** em 10 bots |

Arquivos: `camada1_coleta.txt`, `camada2_cadastro.txt`, `camada3_contexto.txt`,
`camada3_ocorrencias.txt`, `camada4_manutencao.txt`, `kpis.txt`, `execucoes_rpa.txt`
e as linhas do tempo `linha_do_tempo_<TAG>_<falha>.md`.
