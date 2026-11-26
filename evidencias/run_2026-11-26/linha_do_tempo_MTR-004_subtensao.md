# Linha do tempo — falha `subtensao` em MTR-004

Execução real em 26/11/2026 04:50 UTC, gerada por
`python -m digitaltwin.tools.live_demo MTR-004 subtensao 8 3`.

**Falha injetada no simulador de sensores:** tensão cai para 86 % da nominal, corrente sobe 8 %.
Nenhuma escrita direta em `alerts`, `assets` ou `work_orders`: o dado percorre
sensor → `sensor_bot` → normalização SI → `readings_clean` → `event_bot`
(regras + baseline + Isolation Forest + confirmação) → `maintenance_bot` (OS +
notificações). Cadência acelerada: um ciclo a cada 3 s.

| Ciclo | Tempo | Status do ativo | Temp (°C) | Vib (mm/s) | Corrente (A) | Tensão (V) | RPM | Alertas ativos | OS ativas | Notif. entregues |
|---|---|---|---|---|---|---|---|---|---|---|
| falha 1 |    20 s | OPERACAO_NORMAL | 63.9 | 2.38 | 70.3 | 378 | 1180 | — | — | 0 |
| falha 2 |    34 s | ALERTA | 64.6 | 2.27 | 73.4 | 380 | 1188 | ALERTA:COMPORTAMENTO_ANOMALO, ALERTA:TENSAO_FORA_DE_FAIXA | — | 1 |
| falha 3 |    47 s | ALERTA | 64.8 | 2.61 | 68.9 | 379 | 1186 | ALERTA:COMPORTAMENTO_ANOMALO, ALERTA:TENSAO_FORA_DE_FAIXA | — | 0 |
| falha 4 |    60 s | ALERTA | 62.9 | 2.27 | 71.0 | 378 | 1182 | ALERTA:TENSAO_FORA_DE_FAIXA, ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 5 |    73 s | ALERTA | 64.0 | 2.73 | 70.4 | 377 | 1186 | ALERTA:COMPORTAMENTO_ANOMALO, ALERTA:TENSAO_FORA_DE_FAIXA | — | 0 |
| falha 6 |    85 s | ALERTA | 63.9 | 2.36 | 70.6 | 381 | 1186 | ALERTA:TENSAO_FORA_DE_FAIXA, ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 7 |    98 s | ALERTA | 65.2 | 2.40 | 72.6 | 379 | 1186 | ALERTA:COMPORTAMENTO_ANOMALO, ALERTA:TENSAO_FORA_DE_FAIXA | — | 0 |
| falha 8 |   110 s | ALERTA | 63.1 | 2.43 | 65.0 | 378 | 1186 | ALERTA:TENSAO_FORA_DE_FAIXA, ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| normal 1 |   125 s | ALERTA | 62.7 | 2.61 | 67.4 | 436 | 1181 | ALERTA:COMPORTAMENTO_ANOMALO, ALERTA:TENSAO_FORA_DE_FAIXA | — | 0 |
| normal 2 |   138 s | OPERACAO_NORMAL | 63.4 | 2.67 | 58.4 | 438 | 1190 | — | — | 1 |
| normal 3 |   150 s | OPERACAO_NORMAL | 64.6 | 2.67 | 62.6 | 439 | 1179 | — | — | 0 |
| normal 4 |   163 s | OPERACAO_NORMAL | 64.6 | 2.51 | 60.3 | 438 | 1179 | — | — | 0 |
| normal 5 |   175 s | OPERACAO_NORMAL | 62.5 | 2.65 | 66.8 | 443 | 1186 | — | — | 0 |

## Ações da equipe (via repositório, como a interface faz)

- operador reconheceu o alerta #8 (COMPORTAMENTO_ANOMALO)
- operador reconheceu o alerta #7 (TENSAO_FORA_DE_FAIXA)

## Notificações geradas neste cenário

| Hora (UTC) | Evento | Severidade | Título | Entrega |
|---|---|---|---|---|
| 04:51:13 | STATUS_ALTERADO | ALERTA | MTR-004: Operação Normal → Alerta | SENT |
| 04:52:57 | STATUS_ALTERADO | INFO | MTR-004: Alerta → Operação Normal | SENT |
