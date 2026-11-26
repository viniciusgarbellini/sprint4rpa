"""Detector de anomalias — o modelo de ML que alimenta o ciclo de eventos.

O enunciado pede que a automação **receba do modelo as notificações de desvios
e anomalias operacionais**. Este módulo é essa fronteira: o `EventBot` não sabe
qual algoritmo roda aqui dentro, apenas consome um `AnomalyVerdict`.

Algoritmo: **Isolation Forest** (scikit-learn), treinado por ativo sobre a
janela histórica de `readings_clean`.

Por que Isolation Forest:
* é **não supervisionado** — não existe histórico rotulado de falhas na planta,
  então classificadores supervisionados estão descartados nesta fase;
* é **multivariado** — pega a combinação anômala (corrente alta *com* rotação
  baixa) que nenhum limite por métrica isolada percebe;
* treina em milissegundos por ativo, o que permite retreinar a cada ciclo do
  RPA sem infraestrutura dedicada.

O veredito combina duas visões independentes, e é isso que o motor de regras
recebe:
* `ml_score` / `is_anomaly` → o modelo multivariado;
* `deviations` → o z-score por métrica frente ao baseline (explicabilidade:
  diz *qual* métrica saiu do padrão, coisa que o score sozinho não diz).

Degradação graciosa: com histórico curto demais para treinar, o detector
devolve `ml_available=False` e o ciclo segue apenas com baseline e regras —
o pipeline **não quebra** por falta de dados.
"""

from digitaltwin.config import settings
from digitaltwin.intelligence import baseline as baseline_mod
from digitaltwin.logger import get_logger
from digitaltwin.models import AnomalyVerdict, MetricBaseline, SensorReading

log = get_logger("detector")

# Mínimo de amostras para treinar o Isolation Forest. Abaixo disso o modelo
# aprende ruído e passa a marcar operação normal como anomalia.
MIN_TRAIN_SAMPLES = 20


class AnomalyDetector:
    """Detector por ativo: baseline estatístico + Isolation Forest."""

    def __init__(
        self,
        asset_tag: str,
        use_ml: bool = True,
        contamination: float | None = None,
        zscore_threshold: float | None = None,
    ) -> None:
        self.asset_tag = asset_tag
        self.use_ml = use_ml
        self.contamination = contamination or settings.ml_contamination
        self.zscore_threshold = zscore_threshold or settings.zscore_threshold
        self.baselines: list[MetricBaseline] = []
        self.features: list[str] = []
        self._model = None

    @property
    def ml_available(self) -> bool:
        return self._model is not None

    # ------------------------------------------------------------------ fit
    def fit(self, readings: list[SensorReading]) -> "AnomalyDetector":
        """Aprende o comportamento normal do ativo a partir do histórico."""
        self.baselines = baseline_mod.compute_baselines(self.asset_tag, readings)

        # Só entram no modelo as métricas presentes em TODAS as leituras da
        # janela — matriz sem buraco, sem imputação silenciosa.
        self.features = self._common_metrics(readings)
        matrix = [
            [reading.as_metrics()[metric] for metric in self.features]
            for reading in readings
            if all(metric in reading.as_metrics() for metric in self.features)
        ]

        if not self.use_ml:
            self._model = None
            return self

        if len(self.features) < 2 or len(matrix) < MIN_TRAIN_SAMPLES:
            log.info(
                f"{self.asset_tag}: histórico insuficiente para o modelo "
                f"({len(matrix)} amostra(s), {len(self.features)} métrica(s)) — "
                "seguindo apenas com baseline e regras."
            )
            self._model = None
            return self

        try:
            from sklearn.ensemble import IsolationForest

            model = IsolationForest(
                n_estimators=100,
                contamination=self.contamination,
                random_state=42,   # execução reprodutível
                n_jobs=1,
            )
            model.fit(matrix)
            self._model = model
            log.info(
                f"{self.asset_tag}: modelo treinado com {len(matrix)} amostra(s) "
                f"e {len(self.features)} métrica(s) {self.features}"
            )
        except Exception as exc:
            # Falha de treino não pode derrubar o ciclo de eventos.
            log.warning(
                f"{self.asset_tag}: falha ao treinar o modelo "
                f"({type(exc).__name__}: {exc}) — seguindo sem ML."
            )
            self._model = None
        return self

    @staticmethod
    def _common_metrics(readings: list[SensorReading]) -> list[str]:
        if not readings:
            return []
        common: set[str] | None = None
        for reading in readings:
            metrics = set(reading.as_metrics())
            common = metrics if common is None else (common & metrics)
        return sorted(common or set())

    # ------------------------------------------------------------- evaluate
    def evaluate(self, reading: SensorReading) -> AnomalyVerdict:
        """Avalia uma leitura e devolve o veredito consumido pelo motor de regras."""
        devs = baseline_mod.deviations(reading, self.baselines)
        threshold = self.zscore_threshold
        statistical_anomaly = any(abs(z) >= threshold for z in devs.values())

        verdict = AnomalyVerdict(
            asset_tag=self.asset_tag,
            measured_at=reading.measured_at,
            is_anomaly=statistical_anomaly,
            deviations=devs,
            ml_available=self._model is not None,
        )

        if self._model is None:
            verdict.detail = (
                "Sem modelo treinado; avaliação apenas por baseline estatístico."
            )
            return verdict

        metrics = reading.as_metrics()
        if not all(metric in metrics for metric in self.features):
            verdict.detail = "Leitura incompleta para o modelo; usado só o baseline."
            return verdict

        try:
            sample = [[metrics[metric] for metric in self.features]]
            # decision_function: quanto MENOR, mais isolada (anômala) é a amostra.
            score = float(self._model.decision_function(sample)[0])
            is_outlier = int(self._model.predict(sample)[0]) == -1
            verdict.ml_score = round(score, 6)
            verdict.is_anomaly = statistical_anomaly or is_outlier
            verdict.detail = (
                f"Isolation Forest score={score:.4f} "
                f"({'anômala' if is_outlier else 'dentro do padrão'}); "
                f"maior desvio estatístico: {verdict.worst_metric or '—'}"
            )
        except Exception as exc:
            log.warning(
                f"{self.asset_tag}: falha ao pontuar a leitura "
                f"({type(exc).__name__}: {exc}) — mantido só o baseline."
            )
            verdict.detail = "Falha na pontuação do modelo; usado só o baseline."
        return verdict
