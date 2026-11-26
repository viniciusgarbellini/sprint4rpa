# Evidências

Tudo aqui foi gerado pela própria plataforma (nenhum número digitado à mão).

| Pasta / arquivo | Conteúdo | Como reproduzir |
|---|---|---|
| [`run_2026-11-26/`](run_2026-11-26/) | execução limpa da versão final: banco zerado → seed → dados de campo → ciclo → 4 falhas ao vivo → relatório | ver [docs/sprint4/03](../docs/sprint4/03-resultados-e-diferenciais.md) |
| `run_2026-11-26/SUMMARY.md` | resumo por camada + KPIs | `python -m digitaltwin.main evidence` |
| `run_2026-11-26/linha_do_tempo_*.md` | ciclo a ciclo de cada falha: leituras, status, alertas, OS, notificações e ações da equipe | `python -m digitaltwin.tools.live_demo <TAG> <falha>` |
| [`benchmark/`](benchmark/) | taxa de alarme falso, detecção e latência por configuração + grade de calibração | `python -m digitaltwin.main benchmark` |
| [`historico/`](historico/) | evidências originais das Sprints 1 e 3 | — |

A caixa de saída de notificações da execução está em [`run_2026-11-26/notificacoes_outbox.jsonl`](run_2026-11-26/notificacoes_outbox.jsonl).
O relatório da frota gerado na mesma execução está em
[`run_2026-11-26/relatorio_frota_2026-11-26.html`](run_2026-11-26/relatorio_frota_2026-11-26.html).
