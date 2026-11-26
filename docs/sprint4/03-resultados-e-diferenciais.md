# 3. Resultados obtidos e diferenciais

Todos os números deste documento foram **gerados pela própria plataforma** e
estão versionados em [`evidencias/`](../../evidencias/). Nada foi digitado à
mão: cada tabela aponta o arquivo e o comando que a produz.

**Ambiente da execução de evidências (26/11/2026):** PostgreSQL 16.2 local,
simuladores de sensores e legado executados como processos (mesmo código dos
containers), portal do fabricante servido por HTTP e Wikipedia acessada ao vivo
(`SCRAPING_MODE=auto` → todas as fontes em modo `live`). Roteiro completo:
banco zerado → `seed` → dados de campo → ciclo completo → 4 cenários de falha
ao vivo → relatório → exportação de evidências.

---

## 3.1 Resultados por camada (execução real)

Fonte: [`evidencias/run_2026-11-26/SUMMARY.md`](../../evidencias/run_2026-11-26/SUMMARY.md)

| Camada | Resultado | Evidência |
|---|---|---|
| 1 — Coleta | **5 fontes** gravando no mesmo pipeline (sensor IoT, legado, CSV, planilha, histórico de seed); **4.491 leituras** normalizadas; remessa CSV com linha sem TAG descartada com log (`PARTIAL`) e linha em °F/in/s convertida | `camada1_coleta.txt`, `execucoes_rpa.txt` |
| 2 — Cadastro | **5/5 ativos** criados via RPAs (legado + placa) e vinculados TAG ↔ planta ↔ área; proveniência da placa registrada | `camada2_cadastro.txt` |
| 3 — Contexto | **176 registros** técnicos externos, as 4 fontes em modo `live` | `camada3_contexto.txt`, `data/external/coleta_manifest.json` |
| 3 — Ocorrências | **8 ocorrências**, **9 transições** de status automáticas, todas fechadas sozinhas quando a condição sumiu | `camada3_ocorrencias.txt` |
| 4 — Manutenção | **2 OS** abertas automaticamente (as duas falhas críticas), **13/13 notificações** entregues | `camada4_manutencao.txt` |
| KPIs | MTTA **0,2 min** · MTTR do alerta **2,2 min** · SLA de OS **100 %** · 0 OS atrasadas | `kpis.txt` |
| Auditoria | **184 execuções** de RPA registradas em 24 h, **10 bots**, nenhuma `FAILED` | `execucoes_rpa.txt` |

> Os tempos de MTTA/MTTR refletem a cadência **acelerada** da demonstração (um
> ciclo a cada ~12 s, ações da equipe executadas pelo roteiro `live_demo`). Em
> operação real, com ciclos de 1 minuto e pessoas reagindo, os valores seriam
> maiores; o que se demonstra é que os indicadores são medidos automaticamente.

---

## 3.2 Quatro falhas reais, do sensor até a ação

Comando: `python -m digitaltwin.tools.live_demo <TAG> <falha> <ciclos> 3`.
A falha é injetada **no simulador de sensores**; nada é escrito direto em
`alerts`, `assets` ou `work_orders`.

| Cenário | Primeira detecção | Pior estado | OS | Volta ao normal | Linha do tempo |
|---|---|---|---|---|---|
| **Sobreaquecimento** — MTR-001 | 2º ciclo: 111 °C rompe o desligamento do fabricante (95 °C) → abre **na hora** | 🔴 Crítico | **OS-000001**, ALTA, prazo 8 h, aberta no mesmo ciclo; 3 notificações | 2º ciclo após a correção | [ver](../../evidencias/run_2026-11-26/linha_do_tempo_MTR-001_sobreaquecimento.md) |
| **Rolamento** — MTR-002 | 1º ciclo: **baseline/ML** (`COMPORTAMENTO_ANOMALO`) com vibração ainda em 3,45 mm/s — **antes** do limite de alerta (4,5) | 🔴 Crítico no 3º ciclo (8,9 mm/s > 7,1) | **OS-000002**, ALTA | 2º ciclo | [ver](../../evidencias/run_2026-11-26/linha_do_tempo_MTR-002_rolamento.md) |
| **Anomalia sutil** — MTR-005 | 1º ciclo: só o baseline/ML percebe (corrente +10 %, rotação −1,5 %, **tudo dentro dos limites**) | 🟡 Alerta | não — ALERTA só vira OS se persistir > 30 min (escalonamento) | 2º ciclo | [ver](../../evidencias/run_2026-11-26/linha_do_tempo_MTR-005_anomalia_sutil.md) |
| **Subtensão** — MTR-004 | 2º ciclo: 378 V fora da faixa ±10 % de 440 V (IEC 60034-1), confirmado 2-de-3 | 🟡 Alerta | não (mesma regra de escalonamento) | 2º ciclo | [ver](../../evidencias/run_2026-11-26/linha_do_tempo_MTR-004_subtensao.md) |

Comportamentos de projeto que as linhas do tempo comprovam:

- **Confirmação × segurança:** a subtensão esperou a 2ª leitura para abrir; o
  sobreaquecimento crítico abriu na primeira leitura que rompeu o desligamento.
- **Histerese:** no 1º ciclo após a correção o ativo continua crítico (a falha
  ainda está nas últimas leituras); só volta a normal quando some de todas.
- **OS não fecha sozinha:** depois da normalização a OS permanece aberta e
  sinalizada até o técnico concluir com notas (registrado em "Ações da equipe").
- **Escalonamento de severidade:** no rolamento, o alerta de vibração passou de
  ALERTA a CRÍTICO; a ocorrência foi reaberta para atenção e reconhecida de novo.

---

## 3.3 Benchmark do detector — o que antes era afirmado, agora é medido

Fonte: [`evidencias/benchmark/benchmark.md`](../../evidencias/benchmark/benchmark.md)
(`python -m digitaltwin.main benchmark`, semente fixa, sem banco e sem rede).
1.500 leituras de operação normal + 25 casos de falha (5 cenários × 5 motores),
com os limites reais coletados pelo robô de scraping.

| Configuração | Leituras normais com alarme falso | Aberturas falsas / 1.000 leituras | Falhas detectadas |
|---|---|---|---|
| Só regras (limites externos) | 0,0 % | 0,0 | 80 % (não vê a anomalia sutil) |
| Regras + baseline (z-score) | 0,0 % | 0,0 | 100 % |
| **Sprint 3** — regras + baseline + Isolation Forest (5 %) | 12,07 % | **102,0** | 100 % |
| **Final** — modelo calibrado (1 %) + confirmação 2-de-3 | 1,4 % | **4,7** | 100 % |

Grade de calibração (mesmos dados):

| Contaminação | Sem confirmação (aberturas/1.000) | Com confirmação 2-de-3 (aberturas/1.000) | Detecção |
|---|---|---|---|
| 5 % (Sprint 3) | 102,0 | 22,7 | 100 % |
| 2 % | 58,0 | 9,3 | 100 % |
| **1 % (final)** | 36,7 | **4,7** | 100 % |
| 0,5 % | 23,3 | 2,0 | 100 % |

**Leitura crítica dos resultados**

1. A configuração da Sprint 3 abriria **~102 alarmes falsos a cada 1.000
   leituras normais** — com coleta a cada minuto, cerca de 6 por hora por motor.
   Esse problema era invisível na demonstração da Sprint 3, que usava dados
   estáticos. A medição foi o que permitiu corrigi-lo.
2. Confirmação + calibração reduzem as aberturas falsas em **95 %** sem perder
   nenhuma detecção; o custo é +0,4 leitura de latência média.
3. Escolhemos 1 % e não 0,5 % porque, com ~170 amostras de treino por ativo,
   0,5 % equivale a um limiar definido por ~1 amostra — instável.
4. **Achado honesto:** nestes cenários, "regras + baseline" já atinge 0 % de
   alarme falso e 100 % de detecção; o Isolation Forest não acrescentou
   detecção. Ele foi mantido (calibrado) por ser multivariado e porque, nas
   linhas do tempo, foi o primeiro a sinalizar o rolamento; a decisão definitiva
   depende de dados reais rotulados ([04 — M2](04-pendencias-e-melhorias.md#43-melhorias-futuras)).

---

## 3.4 Qualidade e robustez

| Item | Resultado |
|---|---|
| Testes automatizados | **142** passando (102 portados das Sprints 1–3 + 40 novos), sem banco e sem rede, ~5 s |
| Teste de interface | 3 papéis × 7 páginas abertas sem erro (`tests/test_interface_integration.py`, Streamlit AppTest) |
| Lint | `ruff check` limpo (inclui as regras de modernização `UP` — feedback da Sprint 1) |
| CI | GitHub Actions: lint + testes + benchmark; job com PostgreSQL 16 que aplica migrations 2×, faz seed, provoca ocorrência crítica ponta a ponta e confere normalização e interface |
| Idempotência | migrations reaplicadas sem efeito; `seed` reexecutável; leituras, alertas, OS e notificações com chaves de deduplicação |
| Falhas isoladas | uma linha inválida → `PARTIAL` (visto no `file_bot`); um ativo com erro não para o ciclo; exceção em um bot não derruba o orquestrador nem o registro em `execution_logs` |
| Fontes externas fora do ar | scraping cai para os snapshots (`offline`) e segue; sistema legado fora do ar no seed → cadastro de referência aplicado com SCD2 |

---

## 3.5 Benefícios proporcionados

| Para quem | Benefício |
|---|---|
| Operador | uma tela com a frota inteira, o porquê de cada estado, a ação sugerida e o reconhecimento em um clique |
| Técnico de manutenção | OS já aberta, priorizada e com prazo, com a recomendação do fabricante; aviso no canal da equipe |
| Supervisão | KPIs (MTTA, MTTR, SLA) e relatório diário automáticos — passagem de turno sem planilha |
| Engenharia de confiabilidade | histórico bruto e limpo, baseline por ativo e benchmark reprodutível para calibrar o detector |
| TI | uma stack, um banco, auditoria de cada execução e de cada ação humana |

---

## 3.6 Diferenciais da solução

1. **Fecha o ciclo completo de RPA — do dado à ação.** Coleta, padroniza,
   interpreta, decide, **abre a OS, avisa e mede**, sem digitação. A maioria das
   soluções para no dashboard ou no alerta.
2. **Resultados medidos, não afirmados.** Benchmark reprodutível com cenários
   rotulados, grade de calibração e uma correção de projeto (contaminação
   5 % → 1 % + confirmação) **motivada pela medição**, com −95 % de alarmes
   falsos.
3. **Inteligência explicável e com contexto externo.** Cada alerta diz contra
   qual limite disparou e de onde ele veio (catálogo, IEC 60085, IEC 60034-30,
   com URL e modo de coleta); o z-score aponta a métrica que saiu do padrão.
4. **Conteúdo separado do código.** Recomendação, prioridade e prazo da OS
   vêm do guia coletado por scraping: mudar o guia muda o comportamento sem
   alterar uma linha de Python.
5. **Segurança acima de ruído, com histerese.** Limite crítico abre na hora;
   desvios estatísticos precisam se confirmar; nada fecha antes da hora — e a
   OS só fecha com a verificação humana.
6. **Demonstração honesta ponta a ponta.** A falha nasce no equipamento
   simulado e percorre o mesmo caminho que um dado real percorreria.
7. **Rastreabilidade total.** Proveniência de cada dado externo, versão de
   cada cadastro (SCD2), `run_id` em cada execução, auditoria de cada clique,
   deduplicação de cada aviso.
8. **Engenharia de produto.** Stack única em Docker, migrations versionadas,
   classe-base comum das RPAs, 142 testes e CI com banco real.
