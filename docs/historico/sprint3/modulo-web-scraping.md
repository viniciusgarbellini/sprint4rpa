# Pilar 1 — Módulo de Web Scraping

> **Entregável do enunciado:** "Script standalone ou integrado responsável pela
> extração dos dados técnicos externos **e o arquivo estruturado gerado** (JSON,
> CSV ou tabelas) como evidência da coleta."
>
> **Critério de avaliação:** "Capacidade do robô de navegar, extrair e estruturar
> os dados externos de forma limpa e sem erros de execução."

---

## 1. O que o robô coleta e por que

A placa do motor (lida na Sprint 2) informa o que o equipamento **é**:
fabricante, modelo, potência, tensão, corrente e rotação nominais. Ela não
informa o que o equipamento **suporta** — e é exatamente disso que o motor de
regras precisa para decidir se uma leitura é normal ou é um desvio.

O enunciado cita três exemplos de enriquecimento; o robô cobre os três:

| Exemplo do enunciado | Fonte coletada | O que passa a ser possível |
|---|---|---|
| *limites de tolerância de temperatura* | **IEC 60085** — classes térmicas de isolamento + limites de alarme/desligamento do catálogo | saber que 105 °C num motor classe F é crítico, e não apenas "alto" |
| *curvas de eficiência nominal* | **IEC 60034-30** — rendimento mínimo IE3 por potência, polos e frequência | comparar o rendimento declarado do ativo com o mínimo normativo |
| *guias de troubleshooting* | **portal do fabricante** — sintoma → causas → ações | sugerir a primeira ação de manutenção sem regra escrita em código |

## 2. As três fontes

| # | Fonte | URL | Tipo | Registros |
|---|---|---|---|---|
| 1 | Classes térmicas (IEC 60085) | `en.wikipedia.org/wiki/Insulation_system` | web pública, **ao vivo** | 9 |
| 2 | Rendimento mínimo IE3 (IEC 60034-30) | `en.wikipedia.org/wiki/Premium_efficiency` | web pública, **ao vivo** | 156 |
| 3 | Catálogo + troubleshooting | serviço `portal` (compose) | portal do fabricante | 5 + 6 |

**Total: 176 registros por execução.**

Duas fontes são a internet real, buscadas por HTTP a cada execução. A terceira é
o portal servido pelo compose — a justificativa técnica completa (termos de uso,
reprodutibilidade, JavaScript e login nos sites reais) está em
[`portal/README.md`](../portal/README.md), e segue a mesma decisão que a Sprint 1
tomou para o ERP legado e o sensor IoT.

## 3. Navegação: o robô descobre, não recebe

O critério de avaliação começa com "capacidade do robô de **navegar**". A coleta
do catálogo tem, por isso, um passo a mais que as demais:

```
GET /index.html                        ← página de catálogo
   └── parse_catalog_index()           ← encontra os <a> dentro de table.catalogo
         ├── GET /modelos/w22-ir3.html
         ├── GET /modelos/ga-160.html
         ├── GET /modelos/simotics-gp.html
         ├── GET /modelos/w22-ir4.html
         └── GET /modelos/m3bp-200.html
GET /suporte/troubleshooting.html
```

A lista de modelos **não está no código**. Acrescentar um motor no portal faz o
robô visitá-lo na execução seguinte, sem alteração em Python. O log da execução
mostra a descoberta:

```
Catálogo: 5 ficha(s) descoberta(s) no índice
Ficha coletada: WEG W22 IR3
Ficha coletada: Atlas Copco GA-160
...
```

## 4. Pipeline de uma fonte

```
        sources.py                http_client.py              parsers.py
   ┌────────────────┐        ┌──────────────────────┐    ┌──────────────────┐
   │ Source(        │        │ retry x3 + backoff   │    │ BeautifulSoup    │
   │  name, url,    │───────►│ timeout, User-Agent  │───►│ tabela → dict    │
   │  category,     │        │ delay entre requests │    │ → modelo Pydantic│
   │  fixture)      │        │ snapshot + fallback  │    │ (validado)       │
   └────────────────┘        └──────────────────────┘    └──────────────────┘
                                        │                          │
                                        ▼                          ▼
                              data/fixtures/*.html          repository.upsert
                              (evidência do HTML lido)      (+ source_url, mode,
                                                              run_id, scraped_at)
                                                                   │
                                                                   ▼
                                                          exporter.export_result
                                                          data/external/*.json
                                                          data/external/*.csv
```

### 4.1 Camada de rede (`http_client.py`)

| Cuidado | Implementação | Por quê |
|---|---|---|
| Erro transitório | 3 tentativas, backoff exponencial (Tenacity) | uma falha de rede não pode perder a execução |
| Timeout | `SCRAPING_TIMEOUT` (20 s) | fonte lenta não trava o robô |
| Cortesia | `SCRAPING_DELAY` (1 s) entre requisições | não martelar a fonte |
| Identificação | `User-Agent` próprio com contato | boa prática; o operador do site sabe quem é |
| Evidência | grava o HTML em `data/fixtures/` a cada coleta ao vivo | o avaliador vê exatamente o que foi interpretado |
| Continuidade | fallback automático para o snapshot | sem internet o robô continua rodando |

Os três modos (`SCRAPING_MODE`):

| Modo | Comportamento | Quando usar |
|---|---|---|
| `auto` (padrão) | tenta ao vivo; cai para o snapshot se falhar | operação normal |
| `live` | exige a web; falha explicitamente | validar que a fonte real ainda funciona |
| `offline` | só snapshots, sem tocar na rede | avaliação/vídeo 100 % determinístico |

Comprovação do fallback (portal apontado para um host inexistente, modo `auto`):

```
WARNING Rede indisponível para http://portal-inexistente:9999/index.html
        (ConnectionError: Max retries exceeded…). Caindo para o snapshot local.
INFO    Catálogo: 5 ficha(s) descoberta(s) no índice
INFO    Fonte OK: portal_catalogo (CATALOG) — 5 registro(s), modo=offline
INFO    [scraping_bot] Fim: status=SUCCESS fontes=4 ok=4 fail=0 registros=176 offline=2
```

As duas fontes da Wikipédia seguiram ao vivo; só as do portal caíram para o
snapshot — e a execução terminou **SUCCESS**, com o modo registrado por fonte.

### 4.2 Camada de interpretação (`parsers.py`)

Os parsers são **funções puras**: recebem uma string de HTML e devolvem modelos
Pydantic. Não abrem conexão. É o que permite testá-los contra o HTML real
gravado, sem rede — 15 dos 54 testes cobrem só esta camada.

Tolerâncias implementadas (ruído real de páginas públicas):

| Ruído | Tratamento |
|---|---|
| Notas de rodapé `[3]` no cabeçalho | `<sup>` removido antes de ler a célula |
| Espaço não separável (`&nbsp;`) | normalizado em `_clean` |
| Travessão em vez de valor (`—`) | reconhecido como ausência; a linha não vira registro |
| Unidade colada (`155 °C`, `4,5 mm/s`) | `_to_float` extrai o número e aceita vírgula decimal |
| Sinal de tolerância (`± 10 %`, `+/- 10 %`) | removido antes da conversão, para não virar `-10` |
| Tabela mudando de posição na página | `_pick_table` escolhe **pelo conteúdo do cabeçalho**, não pelo índice |
| Cabeçalho de dois níveis com `colspan` | a ordem real das colunas é reconstruída a partir do `colspan` |

O caso do cabeçalho de dois níveis merece destaque. A tabela de rendimento é:

```
| kW  |   2-pole    |   4-pole    |   6-pole    |   ← colspan=2 em cada
|     | 50Hz | 60Hz | 50Hz | 60Hz | 50Hz | 60Hz |
| 22  | 92.7 | 91.7 | 93.0 | 93.6 | 92.2 | 93.0 |
| 160 | 95.6 |  —   | 95.8 |  —   | 95.6 |  —   |
```

O parser lê o primeiro nível, expande cada `<th>` pelo seu `colspan` e casa com
o segundo nível, produzindo a sequência `[(2,50),(2,60),(4,50),(4,60),(6,50),(6,60)]`.
Assim `22 kW / 4 polos / 60 Hz → 93,6 %` sai correto, e as células com travessão
(`160 kW / 60 Hz`) simplesmente não viram registro — em vez de virar `0` ou
quebrar a execução. Os dois casos estão travados em teste.

### 4.3 Camada de persistência

Toda tabela do contexto externo guarda a **proveniência**:

```sql
source        VARCHAR(60)   -- qual fonte
source_url    VARCHAR(400)  -- de qual URL exatamente
scrape_mode   VARCHAR(10)   -- 'live' ou 'offline'
run_id        UUID          -- liga a execução ao execution_logs
scraped_at    TIMESTAMPTZ   -- quando
```

Sem isso não há como auditar de onde veio o limite que disparou um alerta. Na
interface, cada ocorrência mostra a URL da fonte do limite.

Todos os `INSERT` são `ON CONFLICT … DO UPDATE` sobre a chave natural
(`iec_class`, `(power_kw, poles, frequency_hz)`, `model`, `code`): reexecutar o
robô **atualiza** o contexto, não duplica linha.

## 5. O arquivo estruturado gerado (evidência)

Cada execução regrava `data/external/`:

```
data/external/
├── iec60085_thermal_classes.json / .csv     9 registros
├── iec60034_efficiency.json      / .csv   156 registros
├── portal_catalogo.json          / .csv     5 registros
├── portal_troubleshooting.json   / .csv     6 registros
└── coleta_manifest.json                    resumo auditável da execução
```

**JSON** preserva a estrutura (as listas de causas e ações do guia continuam
listas). **CSV** achata as listas com `; ` e usa `utf-8-sig`, para abrir direto
no Excel sem acento quebrado.

Trecho de `iec60085_thermal_classes.csv`:

```csv
iec_class,old_iec_class,nema_letter,max_hotspot_c,typical_materials
130,B,B,130.0,"Inorganic materials such as mica, glass fibers, asbestos, …"
155,F,F,155.0,"Class 130 materials with binders stable at the higher temperature, …"
180,H,H,180.0,"Silicone elastomers, and Class 130 inorganic materials …"
```

Trecho de `portal_catalogo.csv` (as colunas que o motor de regras consome):

```csv
model,manufacturer,rated_power_kw,poles,insulation_class,efficiency_pct,ie_class,temp_alarm_c,temp_trip_c,vibration_alert_mm_s,vibration_critical_mm_s,voltage_tolerance_pct,source_url
W22 IR3,WEG,75.0,2,F,95.4,IE3,80.0,95.0,4.5,7.1,10.0,http://portal:8000/modelos/w22-ir3.html
SIMOTICS GP,Siemens,22.0,4,F,92.4,IE2,80.0,95.0,4.5,7.1,10.0,http://portal:8000/modelos/simotics-gp.html
```

E o manifesto, que é a evidência de auditoria da rodada:

```json
{
  "run_id": "8e58a39d-6ca8-402e-902d-b1f950dc45b1",
  "generated_at": "2026-08-31T11:02:42.142130+00:00",
  "total_records": 176,
  "sources": [
    { "source": "iec60085_thermal_classes",
      "source_url": "https://en.wikipedia.org/wiki/Insulation_system",
      "mode": "live", "records": 9,
      "files": ["iec60085_thermal_classes.json", "iec60085_thermal_classes.csv"] },
    { "source": "iec60034_efficiency",
      "source_url": "https://en.wikipedia.org/wiki/Premium_efficiency",
      "mode": "live", "records": 156, "files": ["…"] }
  ]
}
```

O `run_id` do manifesto é o mesmo da linha correspondente em `execution_logs`:
dá para partir do arquivo e chegar na execução, ou o contrário.

## 6. Como rodar só o Pilar 1

```bash
docker compose run --rm app python -m sprint3.main once scraping        # ao vivo
docker compose run --rm -e SCRAPING_MODE=offline app \
        python -m sprint3.main once scraping                            # offline
docker compose run --rm app pytest tests/test_parsers.py -v             # só os parsers
```

Saída de uma execução limpa:

```
[scraping_bot] Início — 4 fonte(s) a coletar
[live] https://en.wikipedia.org/wiki/Insulation_system → 84386 bytes
Fonte OK: iec60085_thermal_classes (THERMAL_CLASS) — 9 registro(s), modo=live
[live] https://en.wikipedia.org/wiki/Premium_efficiency → 152595 bytes
Fonte OK: iec60034_efficiency (EFFICIENCY) — 156 registro(s), modo=live
Catálogo: 5 ficha(s) descoberta(s) no índice
Ficha coletada: WEG W22 IR3 … ABB M3BP 200
Fonte OK: portal_catalogo (CATALOG) — 5 registro(s), modo=live
Fonte OK: portal_troubleshooting (TROUBLESHOOTING) — 6 registro(s), modo=live
Exportado … → *.json, *.csv  ·  Manifesto da coleta gravado
[scraping_bot] Fim: status=SUCCESS fontes=4 ok=4 fail=0 registros=176 offline=0 dur=8092ms
```

## 7. Onde o dado coletado é usado

| Coletado | Vira | Usado em |
|---|---|---|
| `thermal_classes.max_hotspot_c` | teto absoluto de temperatura | regra `SOBREAQUECIMENTO` (crítico) |
| `motor_catalog.temp_alarm_c / temp_trip_c` | alarme e desligamento | regra `SOBREAQUECIMENTO` |
| `motor_catalog.vibration_alert / critical` | zonas ISO 10816-3 | regra `VIBRACAO_EXCESSIVA` |
| `motor_catalog.service_factor` | corrente admissível | regra `CORRENTE_ELEVADA` |
| `motor_catalog.voltage_tolerance_pct` | faixa IEC 60034-1 | regra `TENSAO_FORA_DE_FAIXA` |
| `efficiency_curve.efficiency_pct` | mínimo IE3 do porte | regra `BAIXO_RENDIMENTO` |
| `troubleshooting_guide.*` | causas e ações | **toda** recomendação de manutenção |

O elo entre o ativo e a ficha coletada é `assets.model = motor_catalog.model` —
ou seja, o modelo **lido da placa física na Sprint 2** é o que casa o motor com
o seu contexto técnico externo. Os detalhes de como isso vira alerta estão em
[`automacao-ocorrencias.md`](automacao-ocorrencias.md).
