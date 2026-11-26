# 4. Pendências, limitações e melhorias futuras

Análise crítica do estado final. O critério usado aqui é o mesmo do resto da
documentação: **só afirmamos o que foi executado e medido**. O que é simulado,
aproximado ou não validado está dito explicitamente.

---

## 4.1 Funcionalidades pendentes (não implementadas ou não concluídas)

| # | Pendência | Por que não foi feita | Impacto | Como seria feita |
|---|---|---|---|---|
| P1 | **OCR real da placa do motor** | Escopo da Sprint 2 pedia *definir* o pipeline e automatizar o cadastro; a etapa imagem → texto lê o texto embutido nos metadados do PNG gerado. Um OCR real (Tesseract/EasyOCR) exigiria dependência nativa e um conjunto de fotos reais de placas, que a equipe não tinha | O pipeline texto → campos é real e testado; só a primeira etapa é simulada | Trocar **uma função** (`_ocr_image` em `registry/nameplate_extractor.py`) por `pytesseract.image_to_string`; o restante do pipeline não muda |
| P2 | **Integração com sensores físicos / broker MQTT** | Não havia hardware; o simulador HTTP reproduz a semântica de broker (buffer + ack) | A coleta real depende de um adaptador novo | Novo `IngestionBot` que assina um tópico MQTT (paho-mqtt) — o esqueleto bronze → silver é o mesmo |
| P3 | **Envio por e-mail/SMS** | Exigiria credenciais de um provedor (SMTP/SendGrid/Twilio) | Notificação chega por arquivo e webhook (Slack/Teams/Discord), não por e-mail | Novo canal em `maintenance/notifier.py` com a mesma interface `send()` |
| P4 | **Abertura manual de OS pela interface** | Priorizamos o fluxo automático, que era o objetivo de RPA; o banco já suporta (`origin = 'MANUAL'`) | Técnico não abre OS preventiva pela tela | Formulário na página de OS chamando `create_work_order(..., origin="MANUAL")` |
| P5 | **Execução da stack Docker no ambiente desta sprint** | O ambiente de desenvolvimento da Sprint 4 não tinha Docker; a validação foi feita com PostgreSQL 16.2 local e os simuladores executados como processos (mesmo código dos containers) | Baixo — `Dockerfile`/compose seguem o padrão das sprints 1–3, mas não foram re-executados nesta entrega | O job `integracao` do CI roda migrations + seed + ocorrência ponta a ponta em PostgreSQL 16 a cada push |

---

## 4.2 Limitações identificadas

### Técnicas

| Limitação | Detalhe | Mitigação atual |
|---|---|---|
| **Dados sintéticos** | Histórico, sensores e falhas vêm de um modelo físico simplificado (ciclo diário, ruído uniforme, falhas lineares). Os resultados do benchmark valem **para esse modelo**, não garantem o desempenho em motores reais | Benchmark reprodutível e honesto sobre o método; a mesma física em simulador, seed e benchmark |
| **O Isolation Forest não superou o baseline no benchmark** | "Regras + baseline" teve 0 % de alarme falso e 100 % de detecção; o modelo, mesmo calibrado, adiciona 1,4 % de leituras com alarme falso. Nos cenários testados, os desvios são fortes o bastante para o z-score por métrica | Mantido por ser multivariado (correlações que o z-score não vê), com contaminação calibrada e confirmação. Ver melhoria M2 |
| **Treino a cada ciclo** | O `event_bot` retreina o modelo de cada ativo a cada minuto (~1–1,5 s por ativo). Escala linearmente com o número de ativos | Teto de 2.000 leituras por ativo; ver melhoria M3 |
| **Autenticação simples** | SHA-256 com sal fixo, usuários de demonstração; adequado ao protótipo, não a produção | Usuários sobrescrevíveis por `AUTH_USERS`; papéis e auditoria em `access_logs` |
| **Fuso horário** | Tudo em UTC (banco, cron, relatório). A interface mostra UTC | Padrão consistente; conversão para o fuso da planta é cosmética |
| **Portal do fabricante próprio** | O catálogo/troubleshooting vêm de um site estático do projeto (fabricantes reais bloqueiam robôs ou exigem login); IEC 60085 e IEC 60034-30 vêm da web pública ao vivo | Justificado em `portal/README.md`; modo `offline` com snapshots |

### Operacionais e de escopo

- **Uma planta-piloto com 5 motores**: a hierarquia suporta N plantas/áreas,
  mas não foi exercitada em escala (centenas de ativos).
- **Sem multiempresa / multi-inquilino** — fora do escopo da disciplina.
- **Webhook não testado contra um serviço real** nesta entrega (testado com
  *mock* do `requests.post`); a caixa de saída em arquivo foi exercitada de
  verdade em todas as execuções.
- **KPIs dependem das ações humanas registradas**: MTTA só existe se o
  operador reconhecer pela interface; nas evidências, as ações foram executadas
  pelo roteiro `live_demo` usando os mesmos métodos que a interface chama.

---

## 4.3 Melhorias futuras

| # | Melhoria | Ganho | Esforço |
|---|---|---|---|
| M1 | **OCR real** da placa (P1) e leitura por câmera do celular do técnico | elimina o último passo simulado do cadastro | baixo |
| M2 | **Validar o modelo com dados reais rotulados** (histórico de falhas da planta) e comparar Isolation Forest × autoencoder × apenas baseline; manter só o que provar ganho | decisão de ML baseada em evidência real | médio |
| M3 | **Treino incremental / agendado** — treinar o modelo de hora em hora e só *pontuar* a cada minuto; persistir o modelo (joblib) | ciclo de eventos de segundos para milissegundos; escala para centenas de ativos | baixo |
| M4 | **Particionar `readings_clean` por mês** (ou TimescaleDB) e reter o bronze por prazo definido | consultas estáveis com anos de histórico | médio |
| M5 | **Fila de mensagens** (MQTT/Kafka) entre coleta e eventos | desacopla ingestão de alta frequência do processamento | médio |
| M6 | **Autenticação corporativa** (OIDC/SSO) e senhas com bcrypt/argon2 | requisito de produção | baixo |
| M7 | **Notificação por e-mail/Teams** com escala por plantão e confirmação de leitura | fecha o ciclo com a equipe fora da tela | baixo |
| M8 | **Observabilidade**: métricas Prometheus dos bots (duração, falhas, fila de notificações) e alerta quando um bot para | operação 24×7 da própria plataforma | baixo |

---

## 4.4 Possível evolução adicional ("Ir além")

### Proposta: **Prognóstico de vida útil remanescente (RUL) e manutenção prescritiva**

**Por que é coerente com o escopo.** O objetivo do projeto sempre foi
manutenção **preditiva** de motores. A plataforma hoje *detecta* que algo saiu
do normal; o passo natural é *estimar quanto tempo falta* até o limite crítico
e *programar* a intervenção antes disso — usando exatamente os dados e a
infraestrutura que já existem.

**O que já está pronto e seria reaproveitado**

| Insumo | Onde já existe |
|---|---|
| Séries temporais limpas por ativo | `readings_clean` (Camada 1) |
| Limites críticos por modelo (o "fim de vida" de cada métrica) | `motor_catalog`, `thermal_classes` (scraping) |
| Ocorrências rotuladas pela própria operação (o que virou OS e como foi resolvido) | `alerts`, `work_orders.resolution_notes` |
| Canal para agir | `maintenance_bot` (OS + SLA + notificações) |

**Como funcionaria (factível em uma sprint)**

1. **Tendência por métrica degradante** (temperatura, vibração, corrente): ajuste
   de regressão robusta (Theil-Sen) sobre a janela recente do ativo.
2. **RUL = tempo até a tendência cruzar o limite crítico** do catálogo, com
   intervalo de confiança (bootstrap dos resíduos).
3. **Nova regra `TENDENCIA_DE_FALHA`** no motor de regras: dispara quando o RUL
   fica abaixo de um horizonte (ex.: 72 h) — *antes* de qualquer limite ser
   rompido.
4. **OS preventiva** com prazo = RUL − margem de segurança, em vez do prazo fixo
   do guia; a página do ativo ganha o gráfico "tendência × limite × data
   prevista".
5. **Validação**: o mesmo benchmark ganha a métrica *antecedência* (quanto antes
   do limite a falha foi prevista) usando os cenários progressivos de
   sobreaquecimento, rolamento e sobrecarga.

**Ganho esperado.** No cenário de rolamento, por exemplo, a vibração sobe
~0,6 mm/s por leitura: a tendência projeta o cruzamento da zona de dano
(7,1 mm/s) várias leituras antes de a regra de limite disparar — transformando
"alerta quando já está ruim" em "OS programada antes de ficar ruim".

**Riscos.** Falhas abruptas (curto, travamento) não têm tendência e continuam
dependendo das regras de limite; o RUL precisa ser apresentado com o intervalo
de confiança para não gerar falsa precisão.
