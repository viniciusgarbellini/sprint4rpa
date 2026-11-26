# Linha do tempo — falha `sobreaquecimento` em MTR-001

Execução real em 26/11/2026 04:40 UTC, gerada por
`python -m digitaltwin.tools.live_demo MTR-001 sobreaquecimento 10 3`.

**Falha injetada no simulador de sensores:** temperatura sobe ~3 °C por leitura (ventilação obstruída).
Nenhuma escrita direta em `alerts`, `assets` ou `work_orders`: o dado percorre
sensor → `sensor_bot` → normalização SI → `readings_clean` → `event_bot`
(regras + baseline + Isolation Forest + confirmação) → `maintenance_bot` (OS +
notificações). Cadência acelerada: um ciclo a cada 3 s.

| Ciclo | Tempo | Status do ativo | Temp (°C) | Vib (mm/s) | Corrente (A) | Tensão (V) | RPM | Alertas ativos | OS ativas | Notif. entregues |
|---|---|---|---|---|---|---|---|---|---|---|
| falha 1 |    44 s | OPERACAO_NORMAL | 70.6 | 2.37 | 98.9 | 440 | 3538 | — | — | 0 |
| falha 2 |    61 s | CRITICO_MANUTENCAO | 111.1 | 2.55 | 104.2 | 443 | 3534 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 3 |
| falha 3 |    74 s | CRITICO_MANUTENCAO | 119.3 | 2.48 | 100.1 | 444 | 3533 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| falha 4 |    86 s | CRITICO_MANUTENCAO | 119.5 | 2.55 | 105.5 | 439 | 3538 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| falha 5 |    98 s | CRITICO_MANUTENCAO | 117.6 | 2.41 | 109.3 | 436 | 3561 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| falha 6 |   111 s | CRITICO_MANUTENCAO | 117.9 | 2.49 | 105.2 | 440 | 3561 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| falha 7 |   123 s | CRITICO_MANUTENCAO | 119.2 | 2.65 | 94.5 | 437 | 3534 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| falha 8 |   135 s | CRITICO_MANUTENCAO | 117.9 | 2.30 | 104.6 | 442 | 3563 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| falha 9 |   148 s | CRITICO_MANUTENCAO | 118.2 | 2.63 | 95.1 | 442 | 3548 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| falha 10 |   160 s | CRITICO_MANUTENCAO | 119.7 | 2.53 | 101.3 | 442 | 3549 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| normal 1 |   174 s | CRITICO_MANUTENCAO | 65.1 | 2.73 | 98.2 | 440 | 3559 | CRITICO:SOBREAQUECIMENTO, ALERTA:COMPORTAMENTO_ANOMALO | OS-000001(ALTA) | 0 |
| normal 2 |   187 s | OPERACAO_NORMAL | 63.4 | 2.69 | 93.5 | 438 | 3566 | — | OS-000001(ALTA) | 1 |
| normal 3 |   199 s | OPERACAO_NORMAL | 64.1 | 2.28 | 94.8 | 437 | 3556 | — | OS-000001(ALTA) | 0 |
| normal 4 |   211 s | OPERACAO_NORMAL | 64.7 | 2.40 | 95.3 | 436 | 3536 | — | OS-000001(ALTA) | 0 |
| normal 5 |   224 s | OPERACAO_NORMAL | 63.8 | 2.55 | 109.0 | 436 | 3557 | — | OS-000001(ALTA) | 0 |

## Ações da equipe (via repositório, como a interface faz)

- operador reconheceu o alerta #2 (SOBREAQUECIMENTO)
- operador reconheceu o alerta #3 (COMPORTAMENTO_ANOMALO)
- tecnico iniciou a OS-000001
- tecnico concluiu a OS-000001: Causa tratada (sobreaquecimento); leituras normalizadas e confirmadas em campo.

## Notificações geradas neste cenário

| Hora (UTC) | Evento | Severidade | Título | Entrega |
|---|---|---|---|---|
| 04:41:43 | OS_ABERTA | CRITICO | OS-000001 aberta — MTR-001 — Temperatura acima do limite de alarme | SENT |
| 04:41:43 | ALERTA_CRITICO | CRITICO | [CRÍTICO] MTR-001 — SOBREAQUECIMENTO | SENT |
| 04:41:43 | STATUS_ALTERADO | CRITICO | MTR-001: Operação Normal → Crítico / Manutenção | SENT |
| 04:43:49 | STATUS_ALTERADO | INFO | MTR-001: Crítico / Manutenção → Operação Normal | SENT |
