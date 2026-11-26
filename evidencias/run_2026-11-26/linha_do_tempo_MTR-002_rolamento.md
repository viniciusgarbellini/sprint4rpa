# Linha do tempo — falha `rolamento` em MTR-002

Execução real em 26/11/2026 04:44 UTC, gerada por
`python -m digitaltwin.tools.live_demo MTR-002 rolamento 10 3`.

**Falha injetada no simulador de sensores:** vibração cresce ~0,6 mm/s por leitura (desgaste de rolamento).
Nenhuma escrita direta em `alerts`, `assets` ou `work_orders`: o dado percorre
sensor → `sensor_bot` → normalização SI → `readings_clean` → `event_bot`
(regras + baseline + Isolation Forest + confirmação) → `maintenance_bot` (OS +
notificações). Cadência acelerada: um ciclo a cada 3 s.

| Ciclo | Tempo | Status do ativo | Temp (°C) | Vib (mm/s) | Corrente (A) | Tensão (V) | RPM | Alertas ativos | OS ativas | Notif. entregues |
|---|---|---|---|---|---|---|---|---|---|---|
| falha 1 |    17 s | ALERTA | 65.5 | 3.45 | 198.5 | 442 | 1781 | ALERTA:COMPORTAMENTO_ANOMALO | — | 1 |
| falha 2 |    30 s | ALERTA | 68.6 | 6.47 | 224.9 | 441 | 1772 | ALERTA:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | — | 0 |
| falha 3 |    42 s | CRITICO_MANUTENCAO | 70.5 | 8.89 | 230.3 | 442 | 1781 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 3 |
| falha 4 |    55 s | CRITICO_MANUTENCAO | 70.4 | 10.04 | 217.7 | 439 | 1772 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| falha 5 |    67 s | CRITICO_MANUTENCAO | 71.0 | 10.19 | 230.2 | 440 | 1787 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| falha 6 |    79 s | CRITICO_MANUTENCAO | 72.5 | 10.00 | 200.0 | 436 | 1776 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| falha 7 |    92 s | CRITICO_MANUTENCAO | 71.8 | 10.15 | 234.4 | 443 | 1777 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| falha 8 |   104 s | CRITICO_MANUTENCAO | 72.7 | 9.82 | 226.9 | 437 | 1787 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| falha 9 |   116 s | CRITICO_MANUTENCAO | 70.7 | 9.76 | 209.5 | 439 | 1783 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| falha 10 |   128 s | CRITICO_MANUTENCAO | 72.4 | 10.08 | 226.1 | 438 | 1776 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| normal 1 |   142 s | CRITICO_MANUTENCAO | 62.2 | 2.40 | 212.9 | 439 | 1775 | CRITICO:VIBRACAO_EXCESSIVA, ALERTA:COMPORTAMENTO_ANOMALO | OS-000002(ALTA) | 0 |
| normal 2 |   155 s | OPERACAO_NORMAL | 63.6 | 2.35 | 212.8 | 444 | 1779 | — | OS-000002(ALTA) | 1 |
| normal 3 |   167 s | OPERACAO_NORMAL | 63.8 | 2.46 | 236.0 | 440 | 1774 | — | OS-000002(ALTA) | 0 |
| normal 4 |   179 s | OPERACAO_NORMAL | 64.8 | 2.40 | 218.8 | 442 | 1771 | — | OS-000002(ALTA) | 0 |
| normal 5 |   191 s | OPERACAO_NORMAL | 64.1 | 2.38 | 207.8 | 440 | 1786 | — | OS-000002(ALTA) | 0 |

## Ações da equipe (via repositório, como a interface faz)

- operador reconheceu o alerta #4 (COMPORTAMENTO_ANOMALO)
- operador reconheceu o alerta #5 (VIBRACAO_EXCESSIVA)
- operador reconheceu o alerta #5 (VIBRACAO_EXCESSIVA)
- tecnico iniciou a OS-000002
- tecnico concluiu a OS-000002: Causa tratada (rolamento); leituras normalizadas e confirmadas em campo.

## Notificações geradas neste cenário

| Hora (UTC) | Evento | Severidade | Título | Entrega |
|---|---|---|---|---|
| 04:44:44 | STATUS_ALTERADO | ALERTA | MTR-002: Operação Normal → Alerta | SENT |
| 04:45:09 | OS_ABERTA | CRITICO | OS-000002 aberta — MTR-002 — Vibracao global (RMS) fora da zona admissivel | SENT |
| 04:45:09 | ALERTA_CRITICO | CRITICO | [CRÍTICO] MTR-002 — VIBRACAO_EXCESSIVA | SENT |
| 04:45:09 | STATUS_ALTERADO | CRITICO | MTR-002: Alerta → Crítico / Manutenção | SENT |
| 04:47:02 | STATUS_ALTERADO | INFO | MTR-002: Crítico / Manutenção → Operação Normal | SENT |
