# Benchmark do detector de anomalias

Gerado por `python -m digitaltwin.main benchmark` (semente 2026). 1500 leituras de operação normal e 25 casos de falha (5 cenários × 5 motores), com os limites reais coletados pelo robô de scraping.

## Resumo

| Configuração | Leituras com alarme falso | Aberturas falsas / 1.000 leituras | Falhas detectadas |
|---|---|---|---|
| Só regras (limites externos) | 0.0 % | 0.0 | 80.0 % |
| Regras + baseline (z-score) | 0.0 % | 0.0 | 100.0 % |
| Sprint 3 — regras + baseline + Isolation Forest (5 %) | 12.07 % | 102.0 | 100.0 % |
| **Final — modelo calibrado (1 %) + confirmação 2-de-3** | 1.4 % | 4.7 | 100.0 % |

## Detecção por cenário (detectados / casos · latência média em leituras)

| Cenário | Só regras (limites externos) | Regras + baseline (z-score) | Sprint 3 — regras + baseline + Isolation Forest (5 %) | Final — modelo calibrado (1 %) + confirmação 2-de-3 |
|---|---|---|---|---|
| sobreaquecimento | 5/5 · 10.2 | 5/5 · 6.2 | 5/5 · 5.4 | 5/5 · 6.8 |
| rolamento | 5/5 · 3.8 | 5/5 · 1.6 | 5/5 · 1.6 | 5/5 · 2.2 |
| sobrecarga | 5/5 · 3.8 | 5/5 · 1.0 | 5/5 · 1.0 | 5/5 · 1.0 |
| subtensao | 5/5 · 1.0 | 5/5 · 1.0 | 5/5 · 1.0 | 5/5 · 1.0 |
| anomalia_sutil | 0/5 · — | 5/5 · 1.0 | 5/5 · 1.0 | 5/5 · 1.0 |

## Calibração do Isolation Forest (contaminação × confirmação)

| Contaminação | Confirmação 2-de-3 | Leituras com alarme falso | Aberturas falsas / 1.000 | Detecção | Latência média |
|---|---|---|---|---|---|
| 5 % | não | 12.07 % | 102.0 | 100.0 % | 2.0 |
| 5 % | sim | 9.13 % | 22.7 | 100.0 % | 2.36 |
| 2 % | não | 6.33 % | 58.0 | 100.0 % | 2.04 |
| 2 % | sim | 3.4 % | 9.3 | 100.0 % | 2.4 |
| 1 % | não | 4.0 % | 36.7 | 100.0 % | 2.04 |
| 1 % | sim | 1.4 % | 4.7 | 100.0 % | 2.4 |
| 0.5 % | não | 2.47 % | 23.3 | 100.0 % | 2.08 |
| 0.5 % | sim | 0.6 % | 2.0 | 100.0 % | 2.44 |

## Quem detectou primeiro (configuração final)

- **sobreaquecimento**: COMPORTAMENTO_ANOMALO (5)
- **rolamento**: COMPORTAMENTO_ANOMALO (5)
- **sobrecarga**: COMPORTAMENTO_ANOMALO (5)
- **subtensao**: COMPORTAMENTO_ANOMALO (5), TENSAO_FORA_DE_FAIXA (5)
- **anomalia_sutil**: COMPORTAMENTO_ANOMALO (5)

## Como ler

- *Leituras com alarme falso*: fração das leituras normais em que havia algum alarme (não-INFO) ativo.
- *Aberturas falsas*: quantas vezes um alarme falso **abriu** — cada abertura viraria notificação e possivelmente OS. É a medida do "pisca-pisca".
- *Latência*: em quantas leituras a falha foi detectada (1 = já na primeira).
- Treino feito uma vez sobre 7 dias de histórico normal; em produção o `event_bot` retreina a cada ciclo (resultado equivalente para regime estável).
