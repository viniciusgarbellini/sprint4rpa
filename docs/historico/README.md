# Documentos técnicos das sprints anteriores

Preservados como foram entregues (registro da evolução). Caminhos de código
citados neles referem-se aos repositórios originais de cada sprint; na versão
final, o código correspondente está em `src/digitaltwin/` (mapa abaixo).

| Sprint | Documentos | Código original → versão final |
|---|---|---|
| 1 — Coleta | [arquitetura](sprint1/arquitetura.md) · [fluxo de dados](sprint1/fluxo-dados.md) · [decisões técnicas](sprint1/decisoes-tecnicas.md) · [roteiro do vídeo](sprint1/roteiro-video.md) | `src/bots`, `src/transform`, `src/db` → `digitaltwin/ingestion`, `digitaltwin/repository/ingestion.py`, `db/migrations/001` |
| 2 — Cadastro e navegação | [arquitetura](sprint2/arquitetura-sprint2.md) · [mapeamento Ativo-TAG-Localização](sprint2/mapeamento-ativo-tag-localizacao.md) · [pipeline placa → cadastro](sprint2/pipeline-placa-cadastro.md) | `src/sprint2/nameplate`, `association`, `app` → `digitaltwin/registry`, `digitaltwin/app`, `db/migrations/002` |
| 3 — Inteligência | [arquitetura](sprint3/arquitetura-sprint3.md) · [web scraping](sprint3/modulo-web-scraping.md) · [automação de ocorrências](sprint3/automacao-ocorrencias.md) · [decisões técnicas](sprint3/decisoes-tecnicas.md) · [roteiro do vídeo](sprint3/roteiro-video.md) | `src/sprint3/*` → `digitaltwin/scraping`, `intelligence`, `events`, `db/migrations/003` |

Evidências originais: [`evidencias/historico/`](../../evidencias/historico/).
