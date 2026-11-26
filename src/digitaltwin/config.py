"""Configuração centralizada via variáveis de ambiente (12-factor app).

Versão consolidada (Sprint 4): um único `Settings` para a plataforma inteira.
Antes, cada sprint tinha o seu `config.py` com um pedaço da configuração —
coleta (Sprint 1), cadastro/navegação (Sprint 2) e inteligência (Sprint 3).
Agora as quatro camadas leem o mesmo objeto, com a mesma convenção `POSTGRES_*`.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Postgres ----------------------------------------------------------------
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "rpa_assets"
    postgres_user: str = "rpa"
    postgres_password: str = "rpa_secret_change_me"

    # Aplicação ---------------------------------------------------------------
    app_env: str = "development"
    log_level: str = "INFO"
    log_format: str = "json"
    log_folder: Path = Path("./logs")

    # Camada 1 — Coleta (Sprint 1) -------------------------------------------
    legacy_api_url: str = "http://localhost:8001"
    sensor_api_url: str = "http://localhost:8002"
    drop_folder: Path = Path("./data/drop")
    archive_folder: Path = Path("./data/archive")
    manual_folder: Path = Path("./data/manual")

    # Camada 2 — Cadastro e navegação (Sprint 2) -----------------------------
    nameplate_drop_folder: Path = Path("./data/nameplates_drop")
    nameplate_archive_folder: Path = Path("./data/nameplates_archive")
    association_source: Path = Path("./data/associations/layout.csv")
    # "usuario:papel:sha256hex,..." — vazio usa os usuários de demonstração.
    auth_users: str = ""

    # Camada 3 — Contexto externo (Sprint 3) ---------------------------------
    # auto    → tenta a web ao vivo; se falhar, usa o snapshot local (fixture)
    # live    → exige a web ao vivo (falha explicitamente se indisponível)
    # offline → usa somente os snapshots locais (execução 100% reprodutível)
    scraping_mode: str = "auto"
    scraping_timeout: int = 20
    scraping_delay: float = 1.0
    scraping_user_agent: str = (
        "DigitalTwinMotoresBot/4.0 (projeto academico de RPA; uso educacional)"
    )
    portal_base_url: str = "http://portal:8000"
    fixtures_folder: Path = Path("./data/fixtures")
    external_folder: Path = Path("./data/external")

    # Camada 3 — Inteligência (Sprint 3) -------------------------------------
    baseline_window_hours: int = 168
    baseline_min_samples: int = 30
    baseline_max_samples: int = 2000     # teto de leituras por ativo no treino
    zscore_threshold: float = 3.0
    # Sprint 3 usava 0.05. Calibrado para 0.01 na Sprint 4 pelo benchmark
    # (evidencias/benchmark): -95% de aberturas falsas, mesma deteccao.
    ml_contamination: float = 0.01

    # Sprint 4 — Confirmação de ocorrências (histerese) ----------------------
    # Um ALERTA só abre se a condição aparecer em `confirm_hits` das últimas
    # `confirm_window` leituras; fecha quando some de todas elas. CRÍTICO por
    # limite de desligamento abre na hora (segurança acima de ruído).
    confirm_window: int = 3
    confirm_hits: int = 2

    # Sprint 4 — Manutenção e notificação ------------------------------------
    alert_escalation_minutes: int = 30   # ALERTA aberto há mais que isto vira OS
    notify_webhook_url: str = ""         # vazio = só a caixa de saída em arquivo
    notify_timeout: int = 10
    outbox_folder: Path = Path("./data/outbox")
    reports_folder: Path = Path("./reports")

    # Agendamento das RPAs (cron: m h dom mon dow) -----------------------------
    schedule_sensor_bot: str = "* * * * *"
    schedule_api_bot: str = "*/3 * * * *"
    schedule_file_bot: str = "*/2 * * * *"
    schedule_manual_bot: str = "*/5 * * * *"
    schedule_nameplate_bot: str = "*/5 * * * *"
    schedule_association_bot: str = "*/10 * * * *"
    schedule_scraping_bot: str = "0 */6 * * *"
    schedule_event_bot: str = "* * * * *"
    schedule_maintenance_bot: str = "* * * * *"
    schedule_report_bot: str = "0 6 * * *"

    @property
    def db_dsn(self) -> str:
        return (
            f"host={self.postgres_host} port={self.postgres_port} "
            f"dbname={self.postgres_db} user={self.postgres_user} "
            f"password={self.postgres_password}"
        )


settings = Settings()
