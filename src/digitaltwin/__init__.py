"""Digital Twin de Motores Elétricos Industriais — versão final (Sprint 4).

Plataforma RPA consolidada a partir das três sprints anteriores:

* `ingestion`    — Camada 1 (Sprint 1): coleta multi-fonte, normalização SI,
                   validação/qualidade e persistência bronze → silver;
* `registry`     — Camada 2 (Sprint 2): placa do motor → cadastro e associação
                   Ativo ↔ TAG ↔ Localização;
* `scraping`     — Camada 3 (Sprint 3): robô de coleta de contexto técnico externo;
* `intelligence` — baseline por ativo, Isolation Forest e avaliação (benchmark);
* `events`       — motor de regras com confirmação, ocorrências, status de saúde;
* `maintenance`  — Camada 4 (Sprint 4): ordens de serviço, SLA e notificações;
* `reporting`    — Sprint 4: KPIs operacionais e relatório automático da frota;
* `app`          — interface operacional única (Streamlit) com login e papéis;
* `tools`        — seed, injeção de falhas e exportação de evidências.
"""

__version__ = "4.0.0"
