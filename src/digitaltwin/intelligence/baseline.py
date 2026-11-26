"""Baseline de operação normal — o "esperado" de cada ativo.

O enunciado pede a *definição de baseline e desvios* antes de qualquer alerta.
Aqui o baseline é **estatístico e por ativo**: média, desvio-padrão e os
percentis 5/95 de cada métrica dentro de uma janela histórica configurável
(`BASELINE_WINDOW_HOURS`, padrão 7 dias) de `readings_clean`.

Por que por ativo e não um limite global: dois motores da mesma planta operam
em regimes diferentes (carga, ciclo, ambiente). Um limiar único geraria alarme
falso no motor mais quente e silêncio no motor que está degradando devagar. O
baseline mede o desvio **do próprio equipamento em relação a ele mesmo**, o que
é exatamente o que o Digital Twin precisa para detectar mudança de comportamento.

O baseline é o complemento dos limites técnicos externos (scraping): o limite
diz "isto é inaceitável"; o baseline diz "isto mudou".
"""

import statistics

from digitaltwin.config import settings
from digitaltwin.logger import get_logger
from digitaltwin.models import MetricBaseline, SensorReading

log = get_logger("baseline")


def _percentile(sorted_values: list[float], fraction: float) -> float:
    """Percentil por interpolação linear (sem depender de numpy)."""
    if not sorted_values:
        raise ValueError("Lista vazia")
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = fraction * (len(sorted_values) - 1)
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def compute_baselines(
    tag: str,
    readings: list[SensorReading],
    min_samples: int | None = None,
) -> list[MetricBaseline]:
    """Calcula o baseline de cada métrica com amostras suficientes.

    Métricas com menos de `min_samples` leituras são ignoradas: um baseline
    calculado sobre poucos pontos produziria z-scores instáveis e alarme falso.
    """
    minimum = min_samples if min_samples is not None else settings.baseline_min_samples

    series: dict[str, list[float]] = {}
    for reading in readings:
        for metric, value in reading.as_metrics().items():
            series.setdefault(metric, []).append(value)

    baselines: list[MetricBaseline] = []
    for metric, values in series.items():
        if len(values) < minimum:
            log.debug(
                f"{tag}/{metric}: {len(values)} amostra(s) < mínimo {minimum} "
                "— baseline não calculado"
            )
            continue
        ordered = sorted(values)
        baselines.append(
            MetricBaseline(
                asset_tag=tag,
                metric=metric,
                mean=statistics.fmean(values),
                stddev=statistics.pstdev(values),
                p05=_percentile(ordered, 0.05),
                p95=_percentile(ordered, 0.95),
                samples=len(values),
            )
        )
    return baselines


def deviations(
    reading: SensorReading, baselines: list[MetricBaseline]
) -> dict[str, float]:
    """Z-score de cada métrica da leitura frente ao baseline do ativo."""
    index = {item.metric: item for item in baselines}
    result: dict[str, float] = {}
    for metric, value in reading.as_metrics().items():
        baseline = index.get(metric)
        if baseline is None:
            continue
        result[metric] = round(baseline.zscore(value), 3)
    return result
