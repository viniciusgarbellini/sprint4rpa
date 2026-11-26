# 5. Roteiro da apresentação final (≈ 10 minutos)

Roteiro para a apresentação/vídeo da entrega final. Cada bloco diz **o que
mostrar**, **o comando** e **a frase-chave**. Antes de começar: `docker compose up
--build -d` e `docker compose run --rm app python -m digitaltwin.main seed`.

| # | Tempo | Bloco | O que mostrar | Frase-chave |
|---|---|---|---|---|
| 1 | 0:00–1:00 | Problema e objetivo | slide/README: dados espalhados, manutenção reativa | "Um Digital Twin que vai do dado bruto até a ordem de serviço, sem digitação." |
| 2 | 1:00–2:30 | Evolução S1 → S4 | `docs/sprint4/02-comparativo-evolucao.md` (tabela de evolução) | "Na Sprint 3 o sistema parava na recomendação; agora ele age e mede." |
| 3 | 2:30–3:30 | Arquitetura final | diagrama de camadas (doc 01) + `docker compose ps` (6 serviços) | "Três repositórios viraram uma plataforma: um banco, um orquestrador, dez RPAs." |
| 4 | 3:30–4:30 | Interface | login `operador`, Visão geral (5 ativos 🟢), página do ativo (séries + limites) | "Navegação da Sprint 2 com a inteligência da Sprint 3 numa tela só." |
| 5 | 4:30–7:00 | **Falha ao vivo** | `docker compose run --rm app python -m digitaltwin.main fault MTR-001 sobreaquecimento` → com auto-atualizar ligado, a temperatura sobe, o ativo vai a 🟡 e depois 🔴, aparece a OS e a notificação | "Ninguém escreveu no banco: a falha nasceu no sensor e percorreu o pipeline inteiro." |
| 6 | 7:00–8:00 | Ação humana | login `tecnico`: reconhecer o alerta, iniciar a OS; `clear MTR-001` → ativo volta a 🟢 sozinho; OS sinalizada "condição normalizou"; concluir com notas | "A OS não fecha sozinha: quem garante que a causa foi tratada é o técnico." |
| 7 | 8:00–9:00 | Resultados | `evidencias/benchmark/benchmark.md`: 102 → 4,7 aberturas falsas/1.000 leituras, 100 % de detecção; página Indicadores (MTTA, SLA) | "Medimos o que antes só afirmávamos — e corrigimos o que a medição mostrou." |
| 8 | 9:00–10:00 | Pendências e próximo passo | doc 04: OCR real, dados reais, RUL | "O próximo passo é prever quando o limite será atingido, não só detectar." |

## Comandos de apoio

```bash
# estado das RPAs
docker compose logs -f app | grep -E "event_bot|maintenance_bot"

# notificações entregues (caixa de saída)
tail -f data/outbox/notifications.jsonl

# relatório da frota
docker compose run --rm app python -m digitaltwin.main report   # → reports/*.html

# benchmark (sem banco)
docker compose run --rm app python -m digitaltwin.main benchmark

# testes
docker compose run --rm app pytest
```

## Plano B (sem simulador / sem rede)

```bash
docker compose run --rm app python -m digitaltwin.main anomaly MTR-001 critico
docker compose run --rm app python -m digitaltwin.main normalize MTR-001
```
Grava leituras direto na camada silver (como a Sprint 3) e roda as RPAs de
ocorrências e manutenção em seguida — o resultado na interface é o mesmo.
