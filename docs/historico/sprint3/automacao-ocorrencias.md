# Pilar 2 — Automação do Ciclo de Ocorrências (mapa mental)

> **Entregável do enunciado:** "Scripts e workflows de RPA responsáveis pelo
> motor de regras, registro automático de eventos no banco de dados e
> atualização de status do ativo."
>
> **Critério de avaliação:** "Sucesso da automação em atualizar o ecossistema do
> Digital Twin (banco de dados e simulação de status na interface) **de ponta a
> ponta** ao detectar uma falha."

---

## 1. Mapa mental do ciclo

```mermaid
flowchart LR
    R(("Ciclo de<br/>Ocorrências"))

    R --> B["1 · Baseline e desvios"]
    B --> B1["Janela de 7 dias de readings_clean"]
    B --> B2["Média, desvio, p05 e p95 por métrica"]
    B --> B3["Z-score: o ativo contra ele mesmo"]
    B --> B4["Persistido em asset_baselines"]

    R --> M["2 · Modelo de anomalia"]
    M --> M1["Isolation Forest por ativo"]
    M --> M2["Não supervisionado e multivariado"]
    M --> M3["AnomalyVerdict é o contrato<br/>com a automação"]
    M --> M4["Sem histórico suficiente:<br/>degrada para baseline"]

    R --> G["3 · Motor de regras"]
    G --> G1["SOBREAQUECIMENTO<br/>VIBRACAO_EXCESSIVA<br/>CORRENTE_ELEVADA"]
    G --> G2["TENSAO_FORA_DE_FAIXA<br/>COMPORTAMENTO_ANOMALO<br/>BAIXO_RENDIMENTO"]
    G --> G3["Os limites vêm do scraping"]
    G --> G4["Sem limite, a regra não dispara"]

    R --> E["4 · Registro do evento"]
    E --> E1["Tabela alerts é o log histórico"]
    E --> E2["Idempotente por<br/>tag + regra + instante da leitura"]
    E --> E3["Guarda valor, limite e contexto"]
    E --> E4["run_id liga ao execution_logs"]

    R --> D["5 · Apoio à decisão"]
    D --> D1["rule_code é a chave<br/>do guia coletado"]
    D --> D2["Causas prováveis e ações iniciais"]
    D --> D3["Prioridade e prazo alvo"]
    D --> D4["Nenhuma recomendação<br/>escrita em código"]

    R --> S["6 · Status de saúde"]
    S --> S1["OPERACAO_NORMAL<br/>ALERTA<br/>CRITICO_MANUTENCAO"]
    S --> S2["Atualizado sem intervenção manual"]
    S --> S3["Transições em asset_health_history"]
    S --> S4["Alertas resolvidos fecham sozinhos"]

    classDef ramo fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef folha fill:#f5f5f5,stroke:#9e9e9e;
    class B,M,G,E,D,S ramo;
    class B1,B2,B3,B4,M1,M2,M3,M4,G1,G2,G3,G4,E1,E2,E3,E4,D1,D2,D3,D4,S1,S2,S3,S4 folha;
```

## 2. O ciclo em sete passos

Para **cada ativo**, a cada execução da `event_bot`:

```
1. Baseline    readings_clean (168 h) ──► média, desvio, p05, p95 ──► asset_baselines
2. Modelo      histórico ──► Isolation Forest ──► avalia a última leitura
                                                  └─► AnomalyVerdict
3. Contexto    v_asset_context ──► limites do catálogo + IEC 60085
               efficiency_curve ──► mínimo IE3 do porte do motor
4. Regras      leitura × limites × veredito ──► lista de ocorrências
5. Registro    para cada ocorrência: busca o guia pelo rule_code,
               monta a recomendação e grava em `alerts`
6. Encerramento  alertas abertos cuja condição sumiu ──► status CLOSED
7. Status      política de severidade ──► assets.health_status
               (+ asset_health_history se mudou)
```

E ao final, uma linha em `execution_logs` com `run_id`, duração, contagens e
metadados (`alerts_novos`, `alerts_encerrados`, `mudancas_de_status`,
`ativos_criticos`).

## 3. Baseline: o "esperado" de cada ativo

O enunciado pede a **definição de baseline e desvios** antes dos alertas. O
baseline aqui é estatístico e **por ativo**: média, desvio-padrão e percentis
5/95 de cada métrica na janela de 7 dias.

Por que por ativo, e não um limiar global: dois motores da mesma planta operam
em regimes diferentes — carga, ciclo, ambiente. Um limiar único geraria alarme
falso no motor naturalmente mais quente e ficaria em silêncio no motor que está
degradando devagar dentro da própria faixa. O baseline mede o desvio do
equipamento **em relação a ele mesmo**.

Baseline e limite técnico são complementares e ambos são usados:

| | Origem | Responde |
|---|---|---|
| **Limite técnico** | web scraping | "isto é inaceitável" |
| **Baseline** | histórico do ativo | "isto mudou" |

Métrica com menos de `BASELINE_MIN_SAMPLES` (30) amostras não recebe baseline —
com poucos pontos o z-score fica instável e vira alarme falso.

## 4. O modelo de ML

**Isolation Forest** (scikit-learn), treinado por ativo sobre a janela histórica.

Por que este algoritmo:

- **Não supervisionado.** Não existe histórico rotulado de falhas na planta —
  classificadores supervisionados estão descartados nesta fase do projeto.
- **Multivariado.** Detecta a *combinação* anômala (corrente alta com rotação
  baixa) que nenhum limite por métrica isolada percebe.
- **Barato.** Treina em milissegundos por ativo, o que permite retreinar a cada
  ciclo do RPA sem infraestrutura dedicada de ML.

O detector devolve um `AnomalyVerdict` — e é esse o **contrato** com a
automação. A `event_bot` não sabe qual algoritmo roda dentro; trocar o Isolation
Forest por um autoencoder muda um arquivo.

O veredito combina duas visões, por um motivo prático:

| Campo | O que dá |
|---|---|
| `ml_score` / `is_anomaly` | a visão multivariada do modelo |
| `deviations` (z-score por métrica) | **explicabilidade** — diz *qual* métrica saiu do padrão |

O score sozinho diria "esta leitura é estranha"; o operador precisa saber *o
quê* está estranho. Por isso o alerta gerado traz `maior desvio em rpm (z=-11.21)`
e não apenas um número de anomalia.

**Degradação graciosa:** com histórico curto demais (< 20 amostras ou < 2
métricas), o detector devolve `ml_available=False` e o ciclo segue só com
baseline e regras. Ele **não inventa anomalia** por falta de dado — há teste
específico para isso.

Reprodutibilidade: `random_state=42`. Duas execuções sobre o mesmo histórico
produzem o mesmo score — também travado em teste.

## 5. Motor de regras

Seis regras. Cada uma emite um `rule_code` que é **exatamente** o código do guia
de troubleshooting coletado do portal.

| `rule_code` | Condição | Origem do limite | Severidade |
|---|---|---|---|
| `SOBREAQUECIMENTO` | `temp ≥ alarme` | catálogo | ALERTA |
| `SOBREAQUECIMENTO` | `temp ≥ min(trip, limite da classe)` | catálogo + IEC 60085 | CRITICO |
| `VIBRACAO_EXCESSIVA` | `vib > limite de alerta` | catálogo (ISO 10816-3) | ALERTA |
| `VIBRACAO_EXCESSIVA` | `vib > limite crítico` | catálogo (ISO 10816-3) | CRITICO |
| `CORRENTE_ELEVADA` | `I > In × FS` | placa (Sprint 2) × catálogo | ALERTA |
| `CORRENTE_ELEVADA` | `I > In × (FS + 0,15)` | placa × catálogo | CRITICO |
| `TENSAO_FORA_DE_FAIXA` | fora de `Un ± tolerância` | catálogo (IEC 60034-1) | ALERTA |
| `COMPORTAMENTO_ANOMALO` | `is_anomaly` do veredito | modelo + baseline | ALERTA |
| `BAIXO_RENDIMENTO` | rendimento declarado < mínimo IE3 | IEC 60034-30 | INFO |

Três decisões importantes:

**a) Regra sem limite não dispara.** Se o contexto externo não chegou (scraping
ainda não rodou, ou o modelo do ativo não casou com nenhuma ficha), a regra é
pulada e a ausência é registrada no log e mostrada na interface como "contexto
externo incompleto". Alertar contra um valor inventado seria pior que não
alertar.

**b) O menor limite vence na temperatura.** O limite de desligamento do
fabricante e o limite da classe de isolamento (IEC 60085) são referências
diferentes; a regra usa o menor dos dois que estiver definido e diz na mensagem
qual foi usado.

**c) `BAIXO_RENDIMENTO` é INFO, não ALERTA.** É uma constatação de eficiência
energética, não uma condição de falha — por isso **não** degrada o status do
ativo. Um motor IE2 num parque IE3 merece entrar no plano de substituição, não
acionar a manutenção corretiva.

Cada regra roda no seu próprio `try/except`: uma regra que quebre não impede a
avaliação das outras cinco sobre a mesma leitura.

## 6. Registro do evento (log histórico)

A tabela `alerts` é o log histórico pedido no enunciado. Cada linha guarda o
suficiente para reconstruir a decisão meses depois:

```sql
asset_tag, rule_code, severity, source ('RULE'|'ML'|'BASELINE'),
metric, value, limit_value, anomaly_score,
message, recommendation, context (JSONB), status, detected_at, run_id
```

**Idempotência:** `UNIQUE (asset_tag, rule_code, detected_at)`. Reexecutar o
ciclo sobre a mesma leitura não duplica o evento — o insert usa
`ON CONFLICT DO NOTHING`. Isso importa porque a `event_bot` roda a cada 2 min e
nem sempre há leitura nova.

**Ciclo de vida:** ao final de cada avaliação, os alertas abertos do ativo cujo
`rule_code` **não** está entre os detectados agora são fechados
(`status='CLOSED'`, `closed_at=NOW()`). Sem isso, um alerta de sobreaquecimento
ficaria aberto para sempre e o ativo nunca voltaria a `OPERACAO_NORMAL`.

## 7. Apoio inicial à decisão

O enunciado pede sugerir ações "com base no **cruzamento** entre os dados dos
sensores e o contexto técnico obtido". O cruzamento é literal:

```
leitura do sensor ─┐
                   ├─► motor de regras ─► rule_code ─┐
limites (scraping)─┘                                 ├─► troubleshooting_guide
                                                     │      (scraping)
                                                     ▼
                                        causas prováveis + ações iniciais
                                        + prioridade + prazo alvo
```

**Nenhuma recomendação está escrita no código Python.** O `recommender` recebe o
alerta e o registro do guia — coletado da web — e monta o texto. Trocar o guia
no portal muda a recomendação sem tocar em uma linha de código.

Exemplo real de saída:

```
[CRITICO] SOBREAQUECIMENTO: Temperatura 105.0 °C atingiu o limite de
          desligamento do fabricante (95.0 °C).
   → Sintoma: Temperatura acima do limite de alarme.
     Causas prováveis: Sobrecarga mecanica; ventilacao obstruida; tensao
     desequilibrada; rolamento em fim de vida; temperatura ambiente elevada.
     Ações iniciais: 1) Reduzir carga para no maximo 100% da nominal.
     2) limpar tampa defletora e aletas. 3) medir desequilibrio de tensao entre
     fases. 4) termografar mancais. 5) reavaliar em 1 turno.
     Prioridade ALTA; prazo alvo 8 h.
```

Se o código não existir no guia (fonte ainda não coletada), o recomendador
devolve uma orientação genérica de inspeção em campo **e avisa** que o contexto
externo está faltando — em vez de devolver vazio em silêncio.

## 8. Atualização automática do status

Política de severidade → estado de saúde:

| Ocorrências ativas | Status |
|---|---|
| qualquer **CRITICO** | `CRITICO_MANUTENCAO` 🔴 |
| senão, qualquer **ALERTA** | `ALERTA` 🟡 |
| senão | `OPERACAO_NORMAL` 🟢 |

Ocorrências **INFO** são registradas mas não degradam o status.

O status atual fica em `assets.health_status` (com `health_reason` e
`health_updated_at`), lido diretamente pela interface. Toda **transição** é
gravada em `asset_health_history` — só quando o estado muda, para que o
histórico conte a vida do ativo em vez de repetir a mesma linha a cada 2 min.

## 9. Demonstração ponta a ponta (execução real)

### Detecção

```bash
docker compose run --rm app python -m sprint3.main anomaly MTR-001
```

O comando **só grava uma leitura** em `readings_raw`/`readings_clean` — o mesmo
lugar onde os bots de coleta da Sprint 1 gravariam. Nada é escrito direto em
`alerts` nem em `health_status`.

```
Leitura 'critico' gravada para MTR-001 (acima dos limites de desligamento)
[event_bot] Início — 5 ativo(s) a avaliar
MTR-001: modelo treinado com 169 amostra(s) e 6 métrica(s)
MTR-001: status OPERACAO_NORMAL → CRITICO_MANUTENCAO
         (3 ocorrência(s) crítica(s): CORRENTE_ELEVADA; SOBREAQUECIMENTO; VIBRACAO_EXCESSIVA)
MTR-002 … MTR-005: status mantido em OPERACAO_NORMAL
[event_bot] Fim: status=SUCCESS ativos=5 ok=5 fail=0 pulados=0
            alertas_ativos=5 novos=4 encerrados=0 mudancas_status=1 dur=2654ms
```

Quatro ocorrências registradas: três críticas pelo motor de regras e uma de
`COMPORTAMENTO_ANOMALO` levantada pelo modelo (`maior desvio em rpm, z=-11.21`)
— cada uma com sua recomendação anexada.

### Recuperação

```bash
docker compose run --rm app python -m sprint3.main normalize MTR-001
```

```
MTR-001: status CRITICO_MANUTENCAO → OPERACAO_NORMAL
         (Todas as métricas dentro dos limites técnicos e do baseline.)
[event_bot] Fim: status=SUCCESS … alertas_ativos=1 novos=0 encerrados=4 mudancas_status=1
```

Os quatro alertas foram encerrados e o status voltou sozinho. O `alertas_ativos=1`
restante é o `BAIXO_RENDIMENTO` (INFO) do MTR-003 — que continua registrado sem
degradar nenhum status, como projetado.

As evidências desta execução estão em [`../evidencias/`](../evidencias/).

## 10. Robustez do ciclo

| Falha | Comportamento |
|---|---|
| Ativo sem leituras na janela | pulado com log; conta em `skipped`, os demais seguem |
| Ativo com dado corrompido | `try/except` por ativo; conta em `failed`, execução fica `PARTIAL` |
| Uma regra quebra | `try/except` por regra; as outras cinco avaliam a mesma leitura |
| Modelo falha ao treinar ou pontuar | log de aviso e segue só com baseline |
| Contexto externo ausente | regras correspondentes puladas e a ausência reportada |
| Banco indisponível no start | `psycopg` reconecta com backoff exponencial |
| Exceção dentro de um job agendado | capturada no orquestrador; não derruba o scheduler nem o outro bot |
