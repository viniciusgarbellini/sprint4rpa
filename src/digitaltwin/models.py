"""Modelos Pydantic — contratos de dados validados na fronteira.

Versão consolidada (Sprint 4): os contratos das quatro camadas em um só lugar.

* **Camada 1 — Coleta** (origem Sprint 1): `Asset`, `AssetReadingRaw`,
  `AssetReadingClean`, `BotResult`.
* **Camada 2 — Cadastro e navegação** (origem Sprint 2): `Plant`, `Area`,
  `NameplateData`, `AssetAssociation`, `AccessEvent`.
* **Camada 3 — Inteligência** (origem Sprint 3): contexto externo
  (`ThermalClass`, `EfficiencyPoint`, `CatalogSpec`, `TroubleshootingEntry`) e
  ciclo de eventos (`MetricBaseline`, `AnomalyVerdict`, `Alert`, `HealthStatus`).
* **Camada 4 — Manutenção** (Sprint 4): `WorkOrderDraft`, `Notification`.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

TAG_PATTERN = r"^[A-Z0-9\-_]+$"


# =============================================================================
# Camada 1 — Coleta, registro e histórico (origem: Sprint 1)
# =============================================================================
SourceLiteral = Literal["file", "legacy_api", "sensor_iot", "manual", "seed"]
AssetStatusLiteral = Literal["ACTIVE", "INACTIVE", "MAINTENANCE"]
RunStatusLiteral = Literal["RUNNING", "SUCCESS", "FAILED", "PARTIAL"]


class Asset(BaseModel):
    """Cadastro mestre de um motor elétrico (sincronizado do sistema legado)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    tag: str = Field(min_length=3, max_length=50, pattern=TAG_PATTERN)
    name: str = Field(min_length=3, max_length=200)
    manufacturer: str | None = None
    model: str | None = None
    rated_power_kw: float | None = Field(default=None, ge=0, le=10_000)
    rated_voltage_v: float | None = Field(default=None, ge=0, le=100_000)
    rated_current_a: float | None = Field(default=None, ge=0, le=10_000)
    rated_rpm: int | None = Field(default=None, ge=0, le=100_000)
    location: str | None = None
    installation_date: date | None = None
    status: AssetStatusLiteral = "ACTIVE"


class AssetReadingRaw(BaseModel):
    """Leitura bruta (camada bronze) — payload original direto da fonte."""

    asset_tag: str
    source: SourceLiteral
    source_id: str          # chave de idempotência na fonte
    payload: dict[str, Any]
    received_at: datetime
    run_id: UUID


class AssetReadingClean(BaseModel):
    """Leitura normalizada em SI (camada silver): °C, V, A, kW, mm/s, rpm."""

    raw_id: int
    asset_tag: str
    asset_id: int | None = None
    measured_at: datetime
    temperature_c: float | None = Field(default=None, ge=-50, le=300)
    vibration_mm_s: float | None = Field(default=None, ge=0, le=200)
    current_a: float | None = Field(default=None, ge=0, le=10_000)
    voltage_v: float | None = Field(default=None, ge=0, le=100_000)
    rpm: int | None = Field(default=None, ge=0, le=100_000)
    power_kw: float | None = Field(default=None, ge=0, le=10_000)
    quality_score: float = Field(ge=0, le=1)
    flags: dict[str, Any] = Field(default_factory=dict)

    @field_validator("flags", mode="before")
    @classmethod
    def _flags_default(cls, value: Any) -> dict[str, Any]:
        return value or {}


class BotResult(BaseModel):
    """O que uma execução de bot produziu — base do registro em execution_logs."""

    records_in: int = 0
    records_ok: int = 0
    records_failed: int = 0
    skipped: int = 0
    last_error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def status(self) -> RunStatusLiteral:
        if self.records_failed == 0:
            return "SUCCESS"
        return "PARTIAL" if self.records_ok > 0 else "FAILED"


# =============================================================================
# Camada 2 — Cadastro e navegação (origem: Sprint 2)
# =============================================================================
class Plant(BaseModel):
    """Planta industrial — topo da hierarquia de navegação."""

    model_config = ConfigDict(str_strip_whitespace=True)

    code: str = Field(min_length=2, max_length=30, pattern=TAG_PATTERN)
    name: str = Field(min_length=2, max_length=200)
    city: str | None = None


class Area(BaseModel):
    """Área/setor dentro de uma planta."""

    model_config = ConfigDict(str_strip_whitespace=True)

    plant_code: str = Field(min_length=2, max_length=30)
    code: str = Field(min_length=2, max_length=30, pattern=TAG_PATTERN)
    name: str = Field(min_length=2, max_length=200)


class NameplateData(BaseModel):
    """Dados extraídos da placa do motor (pipeline imagem → cadastro)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    tag: str = Field(min_length=3, max_length=50, pattern=TAG_PATTERN)
    name: str | None = Field(default=None, max_length=200)
    manufacturer: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    rated_power_kw: float | None = Field(default=None, ge=0, le=10_000)
    rated_voltage_v: float | None = Field(default=None, ge=0, le=100_000)
    rated_current_a: float | None = Field(default=None, ge=0, le=10_000)
    rated_rpm: int | None = Field(default=None, ge=0, le=100_000)
    ocr_confidence: float = Field(default=0.0, ge=0, le=1)


class AssetAssociation(BaseModel):
    """Linha do layout da planta: vincula uma TAG à sua localização."""

    model_config = ConfigDict(str_strip_whitespace=True)

    tag: str = Field(min_length=3, max_length=50, pattern=TAG_PATTERN)
    plant_code: str = Field(min_length=2, max_length=30)
    area_code: str = Field(min_length=2, max_length=30)
    plant_name: str | None = None
    area_name: str | None = None


class AccessEvent(BaseModel):
    """Evento de auditoria de acesso/ação na interface."""

    username: str
    role: str
    action: str
    target: str | None = None
    at: datetime | None = None


# =============================================================================
# Enumerações do ciclo de eventos
# =============================================================================
class Severity(StrEnum):
    """Severidade de um evento detectado pelo motor de regras."""

    INFO = "INFO"
    ALERTA = "ALERTA"
    CRITICO = "CRITICO"


class HealthStatus(StrEnum):
    """Estado de saúde do ativo exibido na interface do Digital Twin."""

    OPERACAO_NORMAL = "OPERACAO_NORMAL"
    ALERTA = "ALERTA"
    CRITICO_MANUTENCAO = "CRITICO_MANUTENCAO"


class AlertSource(StrEnum):
    """Origem da detecção — permite auditar regra determinística x modelo."""

    RULE = "RULE"          # motor de regras sobre limites técnicos externos
    ML = "ML"              # modelo de detecção de anomalias (Isolation Forest)
    BASELINE = "BASELINE"  # desvio estatístico frente ao baseline do ativo


class ScrapingMode(StrEnum):
    """Como o dado externo foi obtido — evidência de proveniência."""

    LIVE = "live"
    OFFLINE = "offline"


# =============================================================================
# Pilar 1 — Coleta externa (web scraping)
# =============================================================================
class ThermalClass(BaseModel):
    """Classe térmica de isolamento (IEC 60085) — limite de temperatura."""

    model_config = ConfigDict(str_strip_whitespace=True)

    iec_class: str = Field(min_length=1, max_length=20)
    old_iec_class: str | None = Field(default=None, max_length=20)
    nema_letter: str | None = Field(default=None, max_length=20)
    max_hotspot_c: float = Field(ge=0, le=1000)
    typical_materials: str | None = None


class EfficiencyPoint(BaseModel):
    """Ponto da curva de rendimento nominal mínimo (IEC 60034-30, nível IE3)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    power_kw: float = Field(gt=0, le=10_000)
    poles: int = Field(ge=2, le=12)
    frequency_hz: int = Field(ge=1, le=400)
    efficiency_pct: float = Field(gt=0, le=100)
    standard: str = "IEC 60034-30 / IE3"


class CatalogSpec(BaseModel):
    """Ficha técnica de um modelo de motor, extraída do portal do fabricante.

    Reúne os dados nominais e — o que interessa ao motor de regras — os
    **limites operacionais recomendados** pelo fabricante.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    model: str = Field(min_length=2, max_length=100)
    manufacturer: str = Field(min_length=2, max_length=100)
    product_line: str | None = Field(default=None, max_length=200)

    # Dados nominais
    rated_power_kw: float | None = Field(default=None, ge=0, le=10_000)
    rated_voltage_v: float | None = Field(default=None, ge=0, le=100_000)
    rated_current_a: float | None = Field(default=None, ge=0, le=10_000)
    rated_rpm: int | None = Field(default=None, ge=0, le=100_000)
    poles: int | None = Field(default=None, ge=2, le=12)
    frequency_hz: int | None = Field(default=None, ge=1, le=400)
    insulation_class: str | None = Field(default=None, max_length=10)
    ip_rating: str | None = Field(default=None, max_length=10)
    service_factor: float | None = Field(default=None, ge=1, le=2)
    efficiency_pct: float | None = Field(default=None, gt=0, le=100)
    ie_class: str | None = Field(default=None, max_length=10)

    # Limites operacionais (base do motor de regras)
    temp_alarm_c: float | None = Field(default=None, ge=0, le=500)
    temp_trip_c: float | None = Field(default=None, ge=0, le=500)
    vibration_alert_mm_s: float | None = Field(default=None, ge=0, le=100)
    vibration_critical_mm_s: float | None = Field(default=None, ge=0, le=100)
    voltage_tolerance_pct: float | None = Field(default=None, ge=0, le=100)
    overload_pct: float | None = Field(default=None, ge=0, le=200)
    vibration_criteria: str | None = None

    source_url: str | None = None


class TroubleshootingEntry(BaseModel):
    """Linha do guia de troubleshooting — base do apoio inicial à decisão.

    O campo `code` é a chave de integração: o motor de regras emite o mesmo
    código, e o recomendador cruza os dois para sugerir as ações.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    code: str = Field(min_length=3, max_length=60, pattern=r"^[A-Z0-9_]+$")
    symptom: str = Field(min_length=3)
    probable_causes: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
    priority: str | None = Field(default=None, max_length=20)
    target_hours: int | None = Field(default=None, ge=0, le=100_000)


class ScrapeResult(BaseModel):
    """Resultado da coleta de UMA fonte — unidade de evidência do scraping."""

    source: str
    category: str
    source_url: str
    mode: ScrapingMode
    fetched_at: datetime
    records: list[dict] = Field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.records)


# =============================================================================
# Pilar 2 — Ciclo de eventos
# =============================================================================
class SensorReading(BaseModel):
    """Leitura consolidada de um ativo (origem: `readings_clean`, Sprint 1)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    asset_tag: str = Field(min_length=3, max_length=50, pattern=TAG_PATTERN)
    measured_at: datetime
    temperature_c: float | None = None
    vibration_mm_s: float | None = None
    current_a: float | None = None
    voltage_v: float | None = None
    rpm: int | None = None
    power_kw: float | None = None

    def as_metrics(self) -> dict[str, float]:
        """Métricas numéricas presentes, prontas para baseline / modelo."""
        raw = {
            "temperature_c": self.temperature_c,
            "vibration_mm_s": self.vibration_mm_s,
            "current_a": self.current_a,
            "voltage_v": self.voltage_v,
            "rpm": self.rpm,
            "power_kw": self.power_kw,
        }
        return {k: float(v) for k, v in raw.items() if v is not None}


class MetricBaseline(BaseModel):
    """Baseline estatístico de uma métrica de um ativo (operação normal)."""

    asset_tag: str
    metric: str
    mean: float
    stddev: float
    p05: float
    p95: float
    samples: int

    def zscore(self, value: float) -> float:
        """Desvio padronizado do valor frente ao baseline (0 se sem dispersão)."""
        if self.stddev <= 0:
            return 0.0
        return (value - self.mean) / self.stddev


class AnomalyVerdict(BaseModel):
    """Veredito do módulo de inteligência sobre uma leitura."""

    asset_tag: str
    measured_at: datetime
    is_anomaly: bool = False
    ml_score: float | None = None          # quanto menor, mais anômalo
    ml_available: bool = False
    deviations: dict[str, float] = Field(default_factory=dict)  # métrica → z-score
    detail: str | None = None

    @property
    def worst_metric(self) -> str | None:
        if not self.deviations:
            return None
        return max(self.deviations, key=lambda m: abs(self.deviations[m]))


class Alert(BaseModel):
    """Evento operacional gerado pelo motor de regras / detector."""

    model_config = ConfigDict(str_strip_whitespace=True)

    asset_tag: str = Field(min_length=3, max_length=50, pattern=TAG_PATTERN)
    rule_code: str = Field(min_length=3, max_length=60)
    severity: Severity
    source: AlertSource
    message: str = Field(min_length=3)
    metric: str | None = Field(default=None, max_length=40)
    value: float | None = None
    limit_value: float | None = None
    anomaly_score: float | None = None
    detected_at: datetime | None = None
    recommendation: str | None = None
    context: dict = Field(default_factory=dict)
    # Sprint 4: em quantas das últimas N leituras a condição foi observada.
    confirmations: int | None = None


class HealthDecision(BaseModel):
    """Decisão de status de saúde de um ativo em um ciclo de avaliação."""

    asset_tag: str
    status: HealthStatus
    previous_status: HealthStatus | None = None
    reason: str
    alerts: list[Alert] = Field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.previous_status is not None and self.previous_status != self.status


# =============================================================================
# Camada 4 — Manutenção e notificação (Sprint 4)
# =============================================================================
class WorkOrderStatus(StrEnum):
    ABERTA = "ABERTA"
    EM_ANDAMENTO = "EM_ANDAMENTO"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"


class WorkOrderDraft(BaseModel):
    """Ordem de serviço proposta pela RPA de manutenção a partir de um alerta."""

    asset_tag: str = Field(min_length=3, max_length=50, pattern=TAG_PATTERN)
    asset_id: int | None = None
    alert_id: int | None = None
    rule_code: str
    title: str = Field(min_length=3, max_length=200)
    description: str | None = None
    priority: Literal["ALTA", "MEDIA", "BAIXA"]
    due_at: datetime
    context: dict[str, Any] = Field(default_factory=dict)


class Notification(BaseModel):
    """Notificação operacional a ser entregue pelos canais configurados."""

    event_type: str
    dedupe_key: str = Field(min_length=3, max_length=200)
    asset_tag: str | None = None
    severity: Severity = Severity.INFO
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
