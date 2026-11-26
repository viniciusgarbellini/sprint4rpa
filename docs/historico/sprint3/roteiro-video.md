# Roteiro do vídeo de demonstração — Sprint 3

> Duração alvo: **4 a 5 minutos**. O roteiro garante que **toda evidência de
> avaliação** apareça em vídeo, na ordem dos dois pilares do enunciado.

---

## Antes de gravar (checklist de preparo)

```bash
cd "SPRINT 3"
cp .env.example .env

# 1) sobe a stack e espera os 4 containers ficarem saudáveis
docker compose up -d --build

# 2) popula a demonstração (cadastro + 7 dias de leituras + scraping + eventos)
docker compose run --rm app python -m sprint3.main seed

# 3) confere que a planta está toda verde antes de começar
#    http://localhost:8501  → 5 ativos em "Operação Normal"
```

Deixe abertos: **três terminais** (um por comando), o navegador em
**http://localhost:8501** (interface) e em **http://localhost:8000** (o portal
que o robô navega), e o VS Code no repositório.

> Se a internet estiver instável no dia, rode tudo com `SCRAPING_MODE=offline` —
> o resultado é idêntico e o vídeo não trava. Vale até mencionar isso: é uma
> decisão de projeto, não um contorno.

---

## 0:00 — 0:30 · Abertura

- Mostre o `README.md` aberto.
- Fale: *"Esta é a Sprint 3 do Digital Twin de motores industriais. A Sprint 1
  coletou e normalizou os dados, a Sprint 2 fez a associação do ativo com a TAG
  e a localização. Agora entra a fase analítica: um robô de web scraping traz os
  limites técnicos que a placa não informa, e uma RPA cruza esses limites com os
  sensores e com um modelo de anomalia para gerar alertas, atualizar o status e
  sugerir a manutenção."*
- Role até a tabela **Mapeamento Requisito → Implementação** e diga que cada
  item do enunciado tem um arquivo correspondente.

## 0:30 — 0:55 · A stack no ar

- Terminal: `docker compose ps`
- Mostre os quatro serviços: *"Postgres — a mesma base das sprints anteriores;
  o **portal**, que é o catálogo do fabricante que o robô navega; o orquestrador
  das duas RPAs; e o dashboard."*
- Abra `docs/arquitetura-sprint3.md` e mostre o diagrama Mermaid da visão geral.

---

# PILAR 1 — Web Scraping

## 0:55 — 1:20 · A fonte que o robô vai navegar

- Abra **http://localhost:8000** — o catálogo com os 5 modelos.
- Clique em **W22 IR3** → mostre as duas tabelas: *"dados nominais"* e
  *"limites operacionais recomendados"*.
- Aponte: *"temperatura de alarme 80 °C, desligamento 95 °C, vibração 4,5 e
  7,1 mm/s. É isto que a placa do motor não informa e que o motor de regras
  precisa."*
- Clique em **Guia de Troubleshooting** → mostre a coluna **Código**:
  *"esse código é a chave de integração com o motor de regras."*

## 1:20 — 2:00 · O robô coletando (execução ao vivo)

```bash
docker compose run --rm app python -m sprint3.main once scraping
```

Enquanto roda, narre apontando as linhas do log:

- `[live] https://en.wikipedia.org/wiki/Insulation_system → 84386 bytes`
  → *"esta é a internet real: a tabela de classes térmicas da IEC 60085."*
- `Fonte OK: iec60034_efficiency (EFFICIENCY) — 156 registro(s), modo=live`
  → *"a curva de rendimento nominal IE3, 156 pontos por potência, polos e frequência."*
- `Catálogo: 5 ficha(s) descoberta(s) no índice` seguido de `Ficha coletada: …`
  → **destaque este ponto**: *"o robô não recebe a lista de páginas pronta. Ele
  baixa o índice, descobre os links e visita cada ficha — isso é navegar."*
- `Fim: status=SUCCESS fontes=4 ok=4 fail=0 registros=176 offline=0`

## 2:00 — 2:25 · O arquivo estruturado (entregável do Pilar 1)

```bash
ls data/external/
cat data/external/coleta_manifest.json
```

- *"Cada fonte gera um JSON e um CSV, mais o manifesto: quantos registros, de
  qual URL, em que modo e quando. O `run_id` do manifesto é o mesmo da linha em
  `execution_logs` — dá para ir do arquivo até a execução."*
- Abra `data/external/portal_catalogo.csv` no VS Code (ou no Excel) e mostre as
  colunas de limite.
- Mostre `data/fixtures/` de relance: *"o HTML lido fica gravado — é a evidência
  do que foi interpretado e é o que faz o modo offline funcionar."*

## 2:25 — 2:45 · Robustez do scraping

```bash
docker compose run --rm -e SCRAPING_MODE=offline app python -m sprint3.main once scraping
```

- *"Sem tocar na rede, os mesmos 176 registros: `offline=4`, status SUCCESS."*
- Comente em uma frase: *"e no modo automático, se só uma fonte cair, ela usa o
  snapshot e as outras continuam ao vivo — cada fonte guarda no banco se veio
  live ou offline."*

---

# PILAR 2 — Ciclo de Ocorrências

## 2:45 — 3:05 · A planta saudável

- Volte em **http://localhost:8501**.
- Mostre o painel: **5 ativos, 4 em Operação Normal**.
- Clique em **MTR-003** → role até **Contexto técnico externo**:
  *"veja que os limites vieram do scraping, com a URL da fonte embaixo."*
- Mostre a ocorrência **INFO / BAIXO_RENDIMENTO** dele: *"o cruzamento com a
  curva IEC 60034-30 mostrou que este motor é IE2, 92,4%, abaixo do mínimo IE3
  de 93,6% para 22 kW e 4 polos. É uma constatação de eficiência energética —
  fica registrada, mas de propósito não muda o status para amarelo."*
- Abra a aba **Curva de rendimento (IE3)** no fim da página e mostre o gráfico.

## 3:05 — 3:50 · A falha acontecendo (o momento principal)

```bash
docker compose run --rm app python -m sprint3.main anomaly MTR-001
```

**Antes de rodar, diga:** *"este comando só grava **uma leitura** em
`readings_clean` — exatamente onde os bots de coleta da Sprint 1 gravam. Ele não
escreve alerta nem status. Quem detecta e decide é a automação."*

Aponte no log, nesta ordem:

1. `MTR-001: modelo treinado com 169 amostra(s) e 6 métrica(s)`
   → *"o Isolation Forest é retreinado a cada ciclo, por ativo."*
2. `MTR-001: status OPERACAO_NORMAL → CRITICO_MANUTENCAO (3 ocorrência(s)
   crítica(s): CORRENTE_ELEVADA; SOBREAQUECIMENTO; VIBRACAO_EXCESSIVA)`
3. `[CRITICO] SOBREAQUECIMENTO: Temperatura 105.0 °C atingiu o limite de
   desligamento do fabricante (95.0 °C).`
   → *"o limite veio do portal, por scraping."*
4. A recomendação logo abaixo → *"causas prováveis e ações numeradas: nada disso
   está escrito no código Python. Veio do guia de troubleshooting coletado."*
5. `[ALERTA] COMPORTAMENTO_ANOMALO: … maior desvio em rpm (z=-11.21)`
   → *"esta veio do modelo, não de um limite: o comportamento fugiu do padrão
   histórico do próprio ativo."*

**Volte no navegador e recarregue:** o MTR-001 agora está **🔴 Crítico /
Manutenção**. Mostre as ocorrências abertas com as ações sugeridas e os gráficos
com as **linhas tracejadas de limite** — o pico ultrapassando a linha vermelha.

## 3:50 — 4:15 · O ativo se recuperando sozinho

```bash
docker compose run --rm app python -m sprint3.main normalize MTR-001
```

- `MTR-001: status CRITICO_MANUTENCAO → OPERACAO_NORMAL`
- `alertas_ativos=1 novos=0 encerrados=4 mudancas_status=1`
- *"Os quatro alertas foram encerrados automaticamente e o status voltou sozinho.
  O ciclo de vida da ocorrência fecha — sem intervenção manual em ponto nenhum."*
- Recarregue a interface: o ativo volta a 🟢, e no expander **Histórico** aparecem
  as duas transições registradas em `asset_health_history`.

## 4:15 — 4:35 · Rastreabilidade no banco

```bash
docker exec -it sprint3_postgres psql -U rpa -d rpa_assets
```

```sql
-- Status de saúde atualizado automaticamente
SELECT tag, health_status, health_reason FROM assets ORDER BY tag;

-- Log histórico das ocorrências, com o limite externo que disparou cada uma
SELECT asset_tag, rule_code, severity, source, value, limit_value, status
FROM alerts ORDER BY detected_at DESC LIMIT 8;

-- Transições automáticas de status
SELECT asset_tag, previous_status, new_status, changed_by, changed_at
FROM asset_health_history ORDER BY changed_at DESC LIMIT 5;

-- De onde veio o limite (proveniência do scraping)
SELECT model, temp_trip_c, vibration_critical_mm_s, scrape_mode, source_url
FROM motor_catalog LIMIT 3;

-- Auditoria das RPAs
SELECT bot_name, status, records_in, records_ok, duration_ms
FROM execution_logs ORDER BY started_at DESC LIMIT 6;
```

Comente: *"idempotência por `UNIQUE (tag, regra, instante da leitura)`,
proveniência em toda tabela externa e `run_id` ligando arquivo, banco e log."*

## 4:35 — 4:50 · Testes e robustez

```bash
docker compose run --rm app pytest
```

- `54 passed` — *"parsers contra o HTML real gravado, as seis regras com seus
  limiares, a política de status, o baseline, o detector — inclusive o caso de
  histórico curto, em que ele degrada em vez de inventar anomalia — e o
  recomendador. Tudo sem rede e sem banco."*
- Mostre `docs/decisoes-tecnicas.md` de relance: *"16 decisões registradas com o
  porquê."*

## 4:50 — 5:00 · Fechamento

- *"Resumindo: o Pilar 1 coleta e estrutura o contexto técnico externo, com
  evidência em JSON e CSV. O Pilar 2 cruza esse contexto com os sensores e com o
  modelo de ML, registra a ocorrência no log histórico, atualiza o status do
  ativo na interface e sugere a ação inicial de manutenção — tudo sem
  intervenção manual."*
- Mencione o feedback atendido: *"versão do Python única e estrutura de módulos
  moderna, como na Sprint 2, e a documentação completa em `docs/`."*

---

## Checklist de evidências (todas devem aparecer no vídeo)

**Pilar 1**
- [ ] Portal aberto no navegador (índice → ficha técnica → troubleshooting)
- [ ] Log `[live]` de coleta da web pública (Wikipédia), ao vivo
- [ ] Linha `Catálogo: 5 ficha(s) descoberta(s) no índice` (navegação)
- [ ] `data/external/` com JSON + CSV + `coleta_manifest.json`
- [ ] Execução em `SCRAPING_MODE=offline` com o mesmo resultado
- [ ] `status=SUCCESS fontes=4 ok=4 fail=0 registros=176`

**Pilar 2**
- [ ] Painel com os 5 ativos e a contagem por estado
- [ ] Contexto técnico externo na tela do ativo, com a URL da fonte
- [ ] Ocorrência `BAIXO_RENDIMENTO` (INFO) sem degradar o status
- [ ] `anomaly` → transição `OPERACAO_NORMAL → CRITICO_MANUTENCAO`
- [ ] Alerta crítico citando o limite vindo do scraping
- [ ] Recomendação com causas e ações vindas do guia coletado
- [ ] Alerta `COMPORTAMENTO_ANOMALO` originado do modelo (z-score)
- [ ] Interface mostrando 🔴 e os gráficos com as linhas de limite
- [ ] `normalize` → `encerrados=4` e volta a `OPERACAO_NORMAL`
- [ ] `asset_health_history` com as transições

**Qualidade**
- [ ] `pytest` → 54 passed
- [ ] `execution_logs` com as execuções dos dois bots
- [ ] Documentação em `docs/` mostrada de relance

---

## Divisão sugerida entre os integrantes

| Trecho | Conteúdo |
|---|---|
| Abertura + stack (0:00–0:55) | visão geral e arquitetura |
| Pilar 1 (0:55–2:45) | portal, coleta ao vivo, arquivos gerados, modo offline |
| Pilar 2 — parte 1 (2:45–3:50) | planta saudável, contexto externo, injeção da falha |
| Pilar 2 — parte 2 (3:50–4:35) | recuperação automática e rastreabilidade no banco |
| Testes + fechamento (4:35–5:00) | pytest, decisões técnicas, feedback atendido |
