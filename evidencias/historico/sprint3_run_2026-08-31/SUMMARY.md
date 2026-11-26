# Evidências de execução — Sprint 3

Gerado em 2026-08-31.

## Pilar 1 — Coleta externa (web scraping)

- Registros técnicos externos no banco: **176**
- Fichas de catálogo coletadas: **5**
- Classes térmicas (IEC 60085): **9**
- Códigos de troubleshooting: **6**
- Arquivos estruturados gerados: `data/external/*.json`, `data/external/*.csv`
  e `data/external/coleta_manifest.json`

## Pilar 2 — Ciclo de eventos

- Ativos monitorados: **5**
- Em `CRITICO_MANUTENCAO`: **1** ['MTR-002']
- Em `ALERTA`: **0** []
- Ocorrências no log histórico (últimas 100): **5**
- Transições automáticas de status registradas: **1**
- Execuções de RPA auditadas: **10**

## Arquivos desta pasta

| Arquivo | Conteúdo |
|---|---|
| `contexto_externo.txt` | o que o scraping trouxe, de onde e quando |
| `painel_saude.txt` | status de saúde por ativo (o que a interface mostra) |
| `alertas.txt` | ocorrências registradas com a recomendação de manutenção |
| `historico_status.txt` | transições automáticas de status |
| `execucoes_rpa.txt` | auditoria das execuções (`execution_logs`) |
