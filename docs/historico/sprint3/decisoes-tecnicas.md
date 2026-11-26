# Decisões técnicas — Sprint 3

Registro das decisões que moldaram esta entrega, no formato "contexto →
decisão → consequência". Cada uma responde a um "por que assim e não de outro
jeito" que apareceu durante a implementação.

---

## ADR-01 — Estender o banco das sprints anteriores, não criar um novo

**Contexto.** A Sprint 3 precisa de leituras (Sprint 1), do cadastro/placa
(Sprint 2) e das suas próprias tabelas de contexto externo e ocorrências.

**Decisão.** Conectar no **mesmo PostgreSQL** e estender o schema por migration
idempotente. A Sprint 3 apenas **lê** `assets`, `readings_clean`, `plants` e
`areas`; grava só no que é seu. `execution_logs` continua sendo a tabela única
de auditoria das três sprints.

**Consequência.** Uma única fonte de verdade para o Digital Twin. O elo do
enriquecimento (`assets.model` → `motor_catalog.model`) só existe porque as
sprints compartilham a base: o modelo lido da **placa física** na Sprint 2 é o
que casa o motor com a ficha coletada da **web** nesta sprint. Custo: a
migration precisa ser defensiva — por isso a seção 0 garante as tabelas-base com
`CREATE TABLE IF NOT EXISTS`, o que também deixa a Sprint 3 rodar isolada.

---

## ADR-02 — Duas fontes públicas ao vivo + um portal servido pelo compose

**Contexto.** O enunciado pede navegar "portais de fabricantes, catálogos
industriais ou tabelas normativas". Sites reais de fabricante são o pior alvo
possível para um entregável avaliado: proíbem extração automatizada nos termos
de uso, escondem a ficha atrás de JavaScript e login, e mudam o HTML sem aviso.

**Decisão.** Coletar de **três** fontes: duas tabelas normativas na web pública
ao vivo (IEC 60085 e IEC 60034-30, via Wikipédia) e um **portal técnico servido
pelo compose** para o catálogo e o guia de troubleshooting.

**Consequência.** O robô prova que funciona contra a internet real (duas fontes,
HTTP de verdade, HTML de terceiros com todo o ruído) **e** a avaliação é
reprodutível. É a mesma decisão que a Sprint 1 tomou ao emular o ERP legado
(`legacy_api`) e o sensor IoT (`sensor_simulator`) — o que está sendo avaliado
(navegar, seguir links, interpretar tabelas, estruturar) acontece igual.
Justificativa completa em [`portal/README.md`](../portal/README.md).

---

## ADR-03 — Separar rede de interpretação

**Contexto.** Parsers que abrem conexão só podem ser testados com internet, o
que torna a suíte lenta e instável.

**Decisão.** `http_client.py` só busca bytes; `parsers.py` só transforma HTML em
modelo Pydantic. Nenhum parser conhece `requests`.

**Consequência.** Os 15 testes de parsing rodam contra o HTML real gravado em
`data/fixtures/`, sem rede e em milissegundos. Trocar `requests` por Playwright
(páginas com JavaScript) não toca em nenhum parser.

---

## ADR-04 — Snapshot de toda coleta + fallback automático

**Contexto.** O critério de avaliação exige "sem erros de execução", mas uma das
fontes está na internet — fora do nosso controle no dia da correção.

**Decisão.** Toda coleta ao vivo grava o HTML em `data/fixtures/`. Em modo
`auto` (padrão), se a rede falhar após 3 tentativas com backoff, o robô lê o
snapshot, marca `scrape_mode='offline'` e **segue**. Modos `live` e `offline`
forçam cada extremo.

**Consequência.** Três ganhos de uma vez: evidência (o avaliador vê exatamente o
HTML interpretado), reprodutibilidade (`SCRAPING_MODE=offline` roda sem rede
nenhuma) e robustez real. O modo fica registrado por fonte no banco e no
manifesto — nunca se passa dado de snapshot por dado ao vivo.

---

## ADR-05 — `html.parser` em vez de `lxml`

**Contexto.** BeautifulSoup aceita vários backends; `lxml` é mais rápido.

**Decisão.** Usar `html.parser`, da biblioteca padrão.

**Consequência.** Sem dependência nativa a compilar: imagem menor, build mais
rápido e reprodutível, sem risco de faltar wheel para a plataforma. Para 4
páginas por execução, a diferença de velocidade é irrelevante.

---

## ADR-06 — Selecionar tabela por cabeçalho, não por posição

**Contexto.** A primeira versão dos parsers pegava `tables[3]`. Duas das quatro
tabelas da página são apenas caixas de aviso de edição da Wikipédia — que
aparecem e somem.

**Decisão.** `_pick_table(html, ["kw", "pole"])` escolhe a tabela cujo
**cabeçalho** contém os termos exigidos.

**Consequência.** O parser sobrevive à página ganhar ou perder tabelas ao redor.
Se a tabela certa realmente sumir, o erro é explícito
(`ValueError: Nenhuma tabela com o cabeçalho esperado`) e vira falha parcial
daquela fonte — não um registro silenciosamente errado.

---

## ADR-07 — Isolation Forest para detecção de anomalias

**Contexto.** O enunciado pede integrar a automação com um modelo de ML/DL que
notifique desvios. Não existe histórico rotulado de falhas na planta.

**Decisão.** Isolation Forest por ativo, treinado a cada ciclo sobre a janela de
7 dias de `readings_clean`, com `random_state=42`.

**Alternativas descartadas.** Classificador supervisionado (não há rótulo);
LSTM/autoencoder (precisa de muito mais dado e de GPU para treinar em ciclo
curto — desproporcional ao volume desta planta); apenas z-score (não pega
combinação anômala entre métricas).

**Consequência.** Detecção multivariada, não supervisionada, que treina em
milissegundos por ativo. `random_state` fixo torna a execução reprodutível — há
teste que verifica que dois `fit` sobre o mesmo histórico dão o mesmo score.

---

## ADR-08 — Baseline estatístico **junto** com o modelo, não em vez dele

**Contexto.** O Isolation Forest devolve um score. Um operador não age sobre
"score = -0,12".

**Decisão.** O `AnomalyVerdict` carrega as duas visões: o score do modelo e o
z-score por métrica frente ao baseline do ativo.

**Consequência.** O alerta gerado diz *qual* métrica saiu do padrão
(`maior desvio em rpm, z=-11.21`) — explicabilidade que o score não dá. E se o
modelo não puder ser treinado, o z-score sozinho ainda sustenta a detecção.

---

## ADR-09 — Degradar em vez de quebrar quando falta dado

**Contexto.** Ativo novo tem pouco histórico; o scraping pode não ter rodado
ainda; uma ficha pode não casar com o modelo do ativo.

**Decisão.** Três degradações explícitas:
1. histórico < 20 amostras → `ml_available=False`, segue com baseline e regras;
2. limite externo ausente → a regra **não dispara** e a ausência é reportada;
3. guia de troubleshooting ausente → recomendação genérica de inspeção, avisando
   que o contexto externo está faltando.

**Consequência.** O pipeline nunca aborta por falta de dado, e nunca alerta
contra um valor inventado. Cada degradação tem teste.

---

## ADR-10 — `rule_code` como chave de integração com o guia externo

**Contexto.** As ações de manutenção poderiam estar num dicionário Python.

**Decisão.** O `rule_code` emitido pelo motor de regras é **exatamente** o
`code` do guia coletado do portal. O recomendador faz a busca por essa chave.

**Consequência.** Nenhuma recomendação está escrita no código: mudar o guia no
portal muda a orientação dada ao operador sem alterar Python. É o que torna o
"apoio à decisão" um resultado real do cruzamento com o dado externo, e não um
`if` disfarçado. Há teste garantindo que todo `rule_code` emitido existe no guia.

---

## ADR-11 — Alerta com ciclo de vida (abre e fecha sozinho)

**Contexto.** Se o alerta só nasce, o ativo entra em crítico e nunca mais sai —
o status vira ruído.

**Decisão.** A cada avaliação, os alertas abertos do ativo cujo `rule_code` não
está entre os detectados agora são fechados (`CLOSED` + `closed_at`). O status é
recalculado a partir do conjunto ativo.

**Consequência.** O status volta a `OPERACAO_NORMAL` sozinho quando a condição
desaparece — comprovado no comando `normalize` (`encerrados=4`,
`CRITICO_MANUTENCAO → OPERACAO_NORMAL`). Sem intervenção manual em nenhum ponto.

---

## ADR-12 — Idempotência do registro de evento

**Contexto.** A `event_bot` roda a cada 2 min, mas nem sempre há leitura nova.

**Decisão.** `UNIQUE (asset_tag, rule_code, detected_at)` + `ON CONFLICT DO
NOTHING`, onde `detected_at` é o instante da **leitura**, não da execução.

**Consequência.** Reprocessar a mesma leitura não duplica o evento. O log
histórico conta desvios reais, não ciclos do scheduler.

---

## ADR-13 — `BAIXO_RENDIMENTO` como INFO

**Contexto.** O cruzamento com a curva IEC 60034-30 revela que o MTR-003
(SIMOTICS GP, IE2, 92,4 %) está abaixo do mínimo IE3 para 22 kW / 4 polos
(93,6 %).

**Decisão.** Emitir a ocorrência com severidade `INFO`, que é registrada no log
histórico mas **não** degrada o status de saúde.

**Consequência.** O achado de eficiência energética aparece para quem planeja
substituição de ativos, sem acionar a manutenção corretiva nem pintar a planta
de amarelo. Separar "condição de falha" de "constatação técnica" é o que mantém
o painel de status confiável.

---

## ADR-14 — Proveniência obrigatória em todo dado externo

**Contexto.** Um alerta crítico será questionado: "por que 95 °C é o limite?"

**Decisão.** Toda tabela de contexto externo carrega `source`, `source_url`,
`scrape_mode`, `run_id` e `scraped_at`. A interface mostra a URL da fonte do
limite em cada ocorrência.

**Consequência.** Dá para partir do alerta, chegar no limite, na URL e na
execução do robô que o trouxe (via `run_id` em `execution_logs`). É a mesma
rastreabilidade que a Sprint 2 aplicou à extração da placa.

---

## ADR-15 — Manter Python 3.12 e o src-layout da Sprint 2

**Contexto.** Feedback do professor na Sprint 1: "gerou confusão entre versões
do Python, notem que vocês usam estrutura antiga de módulos apesar de usar
Python 3.11".

**Decisão.** Manter exatamente a correção adotada na Sprint 2, sem trocar de
versão no meio do projeto: Python **3.12** declarado uma única vez
(`pyproject.toml` `requires-python` e `FROM python:3.12-slim`), src-layout,
`enum.StrEnum`, `collections.abc.Iterator`, tipagem `X | None` — sem
`from __future__ import annotations`, sem `typing.List`/`Optional`.

**Consequência.** Não há ambiguidade de versão entre ambiente local, packaging e
container, e as três sprints ficam consistentes entre si. Subir para 3.13 nesta
entrega reintroduziria exatamente o problema apontado.

---

## ADR-16 — Ferramenta de anomalia escreve só em `readings_clean`

**Contexto.** Para demonstrar o ciclo é preciso provocar uma falha. Seria mais
fácil inserir a linha direto em `alerts`.

**Decisão.** `inject_anomaly` grava **apenas** uma leitura em
`readings_raw`/`readings_clean` — o mesmo lugar onde os bots de coleta da
Sprint 1 gravam. Nada é escrito em `alerts` nem em `health_status`.

**Consequência.** A demonstração prova o que o critério pede: a automação
detecta, registra, decide e atualiza **sozinha**. Se a ferramenta escrevesse o
alerta, a demonstração não provaria nada.
