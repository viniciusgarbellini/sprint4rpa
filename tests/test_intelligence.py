"""Testes do baseline estatístico e do detector de anomalias."""

import random
from datetime import datetime, timedelta, timezone

from digitaltwin.intelligence.baseline import compute_baselines, deviations
from digitaltwin.intelligence.detector import AnomalyDetector
from digitaltwin.models import SensorReading

INICIO = datetime(2026, 8, 24, 0, 0, tzinfo=timezone.utc)


def serie_normal(pontos: int = 120, semente: int = 7) -> list[SensorReading]:
    """Histórico sintético estável — a 'operação normal' do ativo."""
    rng = random.Random(semente)
    return [
        SensorReading(
            asset_tag="MTR-001",
            measured_at=INICIO + timedelta(hours=i),
            temperature_c=round(60 + rng.uniform(-1.5, 1.5), 2),
            vibration_mm_s=round(2.2 + rng.uniform(-0.2, 0.2), 2),
            current_a=round(100 + rng.uniform(-3, 3), 2),
            voltage_v=round(440 + rng.uniform(-2, 2), 2),
            rpm=3550,
            power_kw=round(52 + rng.uniform(-2, 2), 2),
        )
        for i in range(pontos)
    ]


# ------------------------------------------------------------------ baseline
def test_baseline_calculado_para_todas_as_metricas():
    baselines = compute_baselines("MTR-001", serie_normal())
    metricas = {b.metric for b in baselines}
    assert metricas == {"temperature_c", "vibration_mm_s", "current_a",
                        "voltage_v", "rpm", "power_kw"}

    temperatura = next(b for b in baselines if b.metric == "temperature_c")
    assert 58 < temperatura.mean < 62
    assert temperatura.samples == 120
    assert temperatura.p05 <= temperatura.mean <= temperatura.p95


def test_baseline_exige_amostras_suficientes():
    assert compute_baselines("MTR-001", serie_normal(pontos=5)) == []


def test_metrica_sem_dispersao_tem_zscore_zero():
    baselines = compute_baselines("MTR-001", serie_normal())
    rpm = next(b for b in baselines if b.metric == "rpm")
    assert rpm.stddev == 0
    assert rpm.zscore(9999) == 0.0     # não vira divisão por zero


def test_desvios_medem_a_leitura_contra_o_proprio_ativo():
    baselines = compute_baselines("MTR-001", serie_normal())
    quente = serie_normal(pontos=1)[0].model_copy(update={"temperature_c": 90.0})
    devs = deviations(quente, baselines)
    assert devs["temperature_c"] > 5          # muitos desvios-padrão acima
    assert abs(devs["current_a"]) < 3         # as demais seguem normais


# ------------------------------------------------------------------ detector
def test_detector_treina_e_aprova_leitura_normal():
    historico = serie_normal()
    detector = AnomalyDetector("MTR-001").fit(historico)
    assert detector.baselines
    veredito = detector.evaluate(historico[-1])
    assert veredito.is_anomaly is False


def test_detector_marca_leitura_claramente_anomala():
    historico = serie_normal()
    detector = AnomalyDetector("MTR-001").fit(historico)
    anomala = historico[-1].model_copy(
        update={"temperature_c": 105.0, "vibration_mm_s": 9.0, "current_a": 180.0}
    )
    veredito = detector.evaluate(anomala)
    assert veredito.is_anomaly is True
    assert veredito.worst_metric in {"temperature_c", "vibration_mm_s", "current_a"}


def test_detector_degrada_gracioso_sem_historico_suficiente():
    historico = serie_normal(pontos=6)
    detector = AnomalyDetector("MTR-001").fit(historico)
    veredito = detector.evaluate(historico[-1])
    assert veredito.ml_available is False     # não treinou
    assert veredito.is_anomaly is False       # e não inventou anomalia
    assert veredito.detail is not None


def test_veredito_reprodutivel_entre_execucoes():
    historico = serie_normal()
    primeiro = AnomalyDetector("MTR-001").fit(historico).evaluate(historico[-1])
    segundo = AnomalyDetector("MTR-001").fit(historico).evaluate(historico[-1])
    assert primeiro.ml_score == segundo.ml_score
