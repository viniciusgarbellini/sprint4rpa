"""Testes dos contratos de dados (modelos Pydantic) da Sprint 3."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from digitaltwin.models import (
    Alert,
    AlertSource,
    AnomalyVerdict,
    CatalogSpec,
    EfficiencyPoint,
    HealthStatus,
    SensorReading,
    Severity,
    ThermalClass,
    TroubleshootingEntry,
)

AGORA = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)


def test_classe_termica_exige_temperatura_valida():
    classe = ThermalClass(iec_class="155", old_iec_class="F", max_hotspot_c=155)
    assert classe.max_hotspot_c == 155
    with pytest.raises(ValidationError):
        ThermalClass(iec_class="155", max_hotspot_c=-1)


def test_ponto_de_eficiencia_rejeita_valores_impossiveis():
    ponto = EfficiencyPoint(power_kw=22, poles=4, frequency_hz=60,
                            efficiency_pct=93.6)
    assert ponto.standard.startswith("IEC 60034-30")
    with pytest.raises(ValidationError):
        EfficiencyPoint(power_kw=22, poles=4, frequency_hz=60, efficiency_pct=120)
    with pytest.raises(ValidationError):
        EfficiencyPoint(power_kw=0, poles=4, frequency_hz=60, efficiency_pct=90)


def test_ficha_de_catalogo_aceita_campos_ausentes():
    spec = CatalogSpec(model="W22 IR3", manufacturer="WEG")
    assert spec.temp_alarm_c is None       # placa suja/ilegível não quebra o robô


def test_codigo_do_guia_segue_o_padrao_de_integracao():
    entrada = TroubleshootingEntry(code="SOBREAQUECIMENTO", symptom="Temperatura alta")
    assert entrada.probable_causes == []
    with pytest.raises(ValidationError):
        TroubleshootingEntry(code="sobre aquecimento", symptom="x")


def test_leitura_expoe_apenas_as_metricas_presentes():
    leitura = SensorReading(asset_tag="MTR-001", measured_at=AGORA,
                            temperature_c=60.0, rpm=3550)
    assert leitura.as_metrics() == {"temperature_c": 60.0, "rpm": 3550.0}


def test_tag_invalida_e_rejeitada():
    with pytest.raises(ValidationError):
        SensorReading(asset_tag="mtr 001!", measured_at=AGORA)


def test_veredito_aponta_a_metrica_de_maior_desvio():
    veredito = AnomalyVerdict(
        asset_tag="MTR-001", measured_at=AGORA,
        deviations={"temperature_c": 1.2, "vibration_mm_s": -4.7},
    )
    assert veredito.worst_metric == "vibration_mm_s"
    assert AnomalyVerdict(asset_tag="MTR-001",
                          measured_at=AGORA).worst_metric is None


def test_alerta_carrega_severidade_e_origem_tipadas():
    alerta = Alert(asset_tag="MTR-001", rule_code="SOBREAQUECIMENTO",
                   severity=Severity.CRITICO, source=AlertSource.RULE,
                   message="Temperatura no limite de desligamento.")
    assert alerta.severity.value == "CRITICO"
    assert alerta.source.value == "RULE"


def test_estados_de_saude_sao_os_tres_do_enunciado():
    assert {status.value for status in HealthStatus} == {
        "OPERACAO_NORMAL", "ALERTA", "CRITICO_MANUTENCAO"
    }
