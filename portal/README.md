# Portal Técnico de Motores — alvo de navegação do robô de scraping

Site estático servido pelo serviço `portal` do `docker-compose.yml`
(`python -m http.server` na porta 8000). O robô de scraping o acessa por HTTP
real, como acessaria qualquer catálogo público.

```
portal/site/
├── index.html                     ← catálogo: lista os modelos e os links
├── modelos/
│   ├── w22-ir3.html               ← ficha técnica (dados nominais + limites)
│   ├── ga-160.html
│   ├── simotics-gp.html
│   ├── w22-ir4.html
│   └── m3bp-200.html
└── suporte/
    └── troubleshooting.html       ← sintoma → causas → ações iniciais
```

## Por que um portal próprio, e não um site de fabricante real

O robô coleta de **três** fontes, e duas delas são a web pública ao vivo:

| Fonte | Onde está | Tipo |
|---|---|---|
| Classes térmicas de isolamento (IEC 60085) | `en.wikipedia.org/wiki/Insulation_system` | web pública, ao vivo |
| Curva de rendimento IE3 (IEC 60034-30) | `en.wikipedia.org/wiki/Premium_efficiency` | web pública, ao vivo |
| Catálogo + troubleshooting do fabricante | este portal | site servido pelo compose |

O portal existe porque os sites reais de fabricante são o pior alvo possível
para um entregável avaliado:

1. **Termos de uso e `robots.txt`** — a maioria proíbe extração automatizada de
   catálogo; raspar WEG/Siemens/ABB para um trabalho acadêmico seria ignorar
   isso deliberadamente.
2. **Reprodutibilidade** — as fichas ficam atrás de formulários e JavaScript, e
   mudam sem aviso. Um projeto que só funciona enquanto o HTML de terceiros não
   muda não é entregável.
3. **Login** — boa parte da documentação técnica exige cadastro de revenda.

A solução é a mesma que a Sprint 1 usou para o ERP legado (`legacy_api`) e para
os sensores (`sensor_simulator`): **um serviço que emula fielmente a fonte**. O
que está sendo avaliado — navegar um índice, seguir links, interpretar tabelas
HTML, estruturar e validar o resultado — acontece de forma idêntica, e as duas
fontes normativas garantem que o robô também funciona contra a internet real.

Trocar por um fabricante real é mudar `PORTAL_BASE_URL` e ajustar os seletores
em `parsers.parse_catalog_model` — nenhuma outra parte do pipeline muda.

## Conteúdo das páginas

As fichas trazem, além dos dados nominais, os **limites operacionais
recomendados** que alimentam o motor de regras:

| Campo | Uso no motor de regras |
|---|---|
| Temperatura de alarme / desligamento | `SOBREAQUECIMENTO` (ALERTA / CRITICO) |
| Vibração — limites de alerta e crítico | `VIBRACAO_EXCESSIVA` (ALERTA / CRITICO) |
| Fator de serviço | `CORRENTE_ELEVADA` |
| Tolerância de tensão | `TENSAO_FORA_DE_FAIXA` |
| Rendimento nominal + classe IE | `BAIXO_RENDIMENTO` (cruzado com a IEC 60034-30) |
| Classe de isolamento | resolve o limite da IEC 60085 |

Os valores seguem as referências usuais do setor: tolerância de tensão ±10%
(IEC 60034-1, zona A), fator de serviço 1,15 e zonas de vibração da ISO 10816-3
para máquinas de 15–300 kW em montagem flexível (alerta 4,5 mm/s, crítico
7,1 mm/s).

O guia de troubleshooting usa um campo `codigo` por sintoma
(`SOBREAQUECIMENTO`, `VIBRACAO_EXCESSIVA`, …). É essa a chave de integração: o
motor de regras emite o mesmo código e o recomendador anexa as ações — nenhuma
recomendação está escrita no código Python.
