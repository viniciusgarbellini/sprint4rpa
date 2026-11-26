# Linha do tempo — falha `anomalia_sutil` em MTR-005

Execução real em 26/11/2026 04:47 UTC, gerada por
`python -m digitaltwin.tools.live_demo MTR-005 anomalia_sutil 8 3`.

**Falha injetada no simulador de sensores:** corrente +10 % e rotação −1,5 %, tudo DENTRO dos limites.
Nenhuma escrita direta em `alerts`, `assets` ou `work_orders`: o dado percorre
sensor → `sensor_bot` → normalização SI → `readings_clean` → `event_bot`
(regras + baseline + Isolation Forest + confirmação) → `maintenance_bot` (OS +
notificações). Cadência acelerada: um ciclo a cada 3 s.

| Ciclo | Tempo | Status do ativo | Temp (°C) | Vib (mm/s) | Corrente (A) | Tensão (V) | RPM | Alertas ativos | OS ativas | Notif. entregues |
|---|---|---|---|---|---|---|---|---|---|---|
| falha 1 |    19 s | ALERTA | 64.4 | 2.61 | 42.5 | 401 | 1452 | ALERTA:COMPORTAMENTO_ANOMALO | — | 1 |
| falha 2 |    34 s | ALERTA | 63.2 | 2.74 | 49.9 | 404 | 1448 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 3 |    47 s | ALERTA | 62.3 | 2.44 | 46.9 | 398 | 1445 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 4 |    60 s | ALERTA | 63.0 | 2.73 | 43.5 | 400 | 1444 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 5 |    73 s | ALERTA | 64.5 | 2.26 | 50.4 | 403 | 1444 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 6 |    87 s | ALERTA | 62.6 | 2.71 | 44.1 | 399 | 1442 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 7 |    99 s | ALERTA | 63.3 | 2.31 | 49.0 | 398 | 1451 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 8 |   112 s | ALERTA | 63.8 | 2.29 | 47.7 | 401 | 1444 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| normal 1 |   127 s | ALERTA | 64.0 | 2.62 | 41.0 | 403 | 1477 | ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| normal 2 |   140 s | OPERACAO_NORMAL | 63.4 | 2.42 | 39.5 | 399 | 1470 | — | — | 1 |
| normal 3 |   153 s | OPERACAO_NORMAL | 62.5 | 2.43 | 40.5 | 398 | 1466 | — | — | 0 |
| normal 4 |   166 s | OPERACAO_NORMAL | 62.5 | 2.49 | 44.4 | 403 | 1477 | — | — | 0 |
| normal 5 |   178 s | OPERACAO_NORMAL | 64.1 | 2.57 | 43.3 | 399 | 1466 | — | — | 0 |

## Ações da equipe (via repositório, como a interface faz)

- operador reconheceu o alerta #6 (COMPORTAMENTO_ANOMALO)

## Notificações geradas neste cenário

| Hora (UTC) | Evento | Severidade | Título | Entrega |
|---|---|---|---|---|
| 04:47:58 | STATUS_ALTERADO | ALERTA | MTR-005: Operação Normal → Alerta | SENT |
| 04:49:59 | STATUS_ALTERADO | INFO | MTR-005: Alerta → Operação Normal | SENT |
