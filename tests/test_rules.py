"""Testes do motor de regras e da política de status de saúde."""

from datetime import datetime, timezone

from digitaltwin.events.rules import decide_health, evaluate, missing_context
from digitaltwin.models import (
    AlertSource,
    AnomalyVerdict,
    HealthStatus,
    SensorReading,
    Severity,
)

AGORA = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)

# Contexto como a view v_asset_context devolve: placa (Sprint 2) + scraping.
CONTEXTO = {
    "tag": "MTR-001",
    "asset_id": 1,
    "model": "W22 IR3",
    "catalog_model": "W22 IR3",
    "rated_power_kw": 75,
    "rated_voltage_v": 440,
    "rated_current_a": 130,
    "poles": 2,
    "frequency_hz": 60,
    "insulation_class": "F",
    "insulation_limit_c": 155.0,
    "service_factor": 1.15,
    "efficiency_pct": 95.4,
    "ie_class": "IE3",
    "temp_alarm_c": 80.0,
    "temp_trip_c": 95.0,
    "vibration_alert_mm_s": 4.5,
    "vibration_critical_mm_s": 7.1,
    "voltage_tolerance_pct": 10.0,
}

SEM_ANOMALIA = AnomalyVerdict(asset_tag="MTR-001", measured_at=AGORA)


def leitura(**valores) -> SensorReading:
    base = dict(
        asset_tag="MTR-001", measured_at=AGORA, temperature_c=60.0,
        vibration_mm_s=2.2, current_a=100.0, voltage_v=440.0, rpm=3550,
        power_kw=50.0,
    )
    base.update(valores)
    return SensorReading(**base)


def codigos(alertas) -> set[str]:
    return {a.rule_code for a in alertas}


# ------------------------------------------------------------ operação normal
def test_leitura_normal_nao_gera_ocorrencia():
    assert evaluate(leitura(), CONTEXTO, SEM_ANOMALIA) == []


# ------------------------------------------------------------- temperatura
def test_temperatura_acima_do_alarme_gera_alerta():
    alertas = evaluate(leitura(temperature_c=85.0), CONTEXTO, SEM_ANOMALIA)
    assert codigos(alertas) == {"SOBREAQUECIMENTO"}
    assert alertas[0].severity is Severity.ALERTA
    assert alertas[0].limit_value == 80.0


def test_temperatura_no_trip_gera_critico():
    alertas = evaluate(leitura(temperature_c=96.0), CONTEXTO, SEM_ANOMALIA)
    assert alertas[0].severity is Severity.CRITICO
    assert alertas[0].limit_value == 95.0


def test_temperatura_sem_limite_externo_nao_dispara():
    contexto = {**CONTEXTO, "temp_alarm_c": None, "temp_trip_c": None,
                "insulation_limit_c": None}
    assert evaluate(leitura(temperature_c=120.0), contexto, SEM_ANOMALIA) == []


def test_limite_da_classe_de_isolamento_vale_quando_e_o_menor():
    # Sem trip do fabricante, o teto é o da classe F (155 °C).
    contexto = {**CONTEXTO, "temp_trip_c": None}
    alertas = evaluate(leitura(temperature_c=160.0), contexto, SEM_ANOMALIA)
    assert alertas[0].severity is Severity.CRITICO
    assert alertas[0].limit_value == 155.0
    assert "IEC 60085" in alertas[0].message


# --------------------------------------------------------------- vibração
def test_vibracao_acima_da_zona_admissivel_gera_alerta():
    alertas = evaluate(leitura(vibration_mm_s=5.0), CONTEXTO, SEM_ANOMALIA)
    assert codigos(alertas) == {"VIBRACAO_EXCESSIVA"}
    assert alertas[0].severity is Severity.ALERTA


def test_vibracao_na_zona_de_dano_gera_critico():
    alertas = evaluate(leitura(vibration_mm_s=9.0), CONTEXTO, SEM_ANOMALIA)
    assert alertas[0].severity is Severity.CRITICO
    assert alertas[0].limit_value == 7.1


# --------------------------------------------------------------- corrente
def test_corrente_acima_do_fator_de_servico_gera_alerta():
    # 130 A × 1,15 = 149,5 A
    alertas = evaluate(leitura(current_a=155.0), CONTEXTO, SEM_ANOMALIA)
    assert codigos(alertas) == {"CORRENTE_ELEVADA"}
    assert alertas[0].severity is Severity.ALERTA


def test_corrente_muito_acima_gera_critico():
    # 130 A × 1,30 = 169 A
    alertas = evaluate(leitura(current_a=180.0), CONTEXTO, SEM_ANOMALIA)
    assert alertas[0].severity is Severity.CRITICO


# ----------------------------------------------------------------- tensão
def test_tensao_fora_da_tolerancia_gera_alerta():
    # 440 V ±10% → 396–484 V
    alertas = evaluate(leitura(voltage_v=380.0), CONTEXTO, SEM_ANOMALIA)
    assert codigos(alertas) == {"TENSAO_FORA_DE_FAIXA"}
    assert alertas[0].severity is Severity.ALERTA


def test_tensao_dentro_da_tolerancia_nao_dispara():
    assert evaluate(leitura(voltage_v=470.0), CONTEXTO, SEM_ANOMALIA) == []


# ------------------------------------------------------------- rendimento
def test_rendimento_abaixo_do_minimo_normativo_vira_info():
    contexto = {**CONTEXTO, "efficiency_pct": 92.4, "ie_class": "IE2"}
    referencia = {"efficiency_pct": 93.6, "standard": "IEC 60034-30 / IE3",
                  "frequency_hz": 60, "source_url": "http://ref"}
    alertas = evaluate(leitura(), contexto, SEM_ANOMALIA, referencia)
    assert codigos(alertas) == {"BAIXO_RENDIMENTO"}
    assert alertas[0].severity is Severity.INFO


def test_rendimento_acima_do_minimo_nao_dispara():
    referencia = {"efficiency_pct": 94.1, "standard": "IEC 60034-30 / IE3",
                  "frequency_hz": 60}
    assert evaluate(leitura(), CONTEXTO, SEM_ANOMALIA, referencia) == []


# --------------------------------------------------- anomalia (ML/baseline)
def test_anomalia_do_modelo_vira_ocorrencia_com_origem_ml():
    veredito = AnomalyVerdict(
        asset_tag="MTR-001", measured_at=AGORA, is_anomaly=True,
        ml_available=True, ml_score=-0.12,
        deviations={"temperature_c": 3.8, "current_a": 0.4},
    )
    alertas = evaluate(leitura(), CONTEXTO, veredito)
    assert codigos(alertas) == {"COMPORTAMENTO_ANOMALO"}
    assert alertas[0].source is AlertSource.ML
    assert alertas[0].metric == "temperature_c"      # maior desvio


def test_anomalia_sem_modelo_treinado_tem_origem_baseline():
    veredito = AnomalyVerdict(
        asset_tag="MTR-001", measured_at=AGORA, is_anomaly=True,
        ml_available=False, deviations={"vibration_mm_s": -4.1},
    )
    alertas = evaluate(leitura(), CONTEXTO, veredito)
    assert alertas[0].source is AlertSource.BASELINE


# ------------------------------------------------------ severidade combinada
def test_ocorrencias_saem_ordenadas_da_mais_severa_para_a_menos():
    alertas = evaluate(
        leitura(temperature_c=99.0, vibration_mm_s=5.0, voltage_v=380.0),
        CONTEXTO, SEM_ANOMALIA,
    )
    severidades = [a.severity for a in alertas]
    assert severidades[0] is Severity.CRITICO
    assert set(codigos(alertas)) == {
        "SOBREAQUECIMENTO", "VIBRACAO_EXCESSIVA", "TENSAO_FORA_DE_FAIXA"
    }


# ---------------------------------------------------------- status de saúde
def test_status_normal_sem_ocorrencias():
    decisao = decide_health("MTR-001", [], HealthStatus.ALERTA)
    assert decisao.status is HealthStatus.OPERACAO_NORMAL
    assert decisao.changed is True


def test_status_alerta_com_ocorrencia_de_alerta():
    alertas = evaluate(leitura(temperature_c=85.0), CONTEXTO, SEM_ANOMALIA)
    assert decide_health("MTR-001", alertas).status is HealthStatus.ALERTA


def test_status_critico_com_qualquer_ocorrencia_critica():
    alertas = evaluate(leitura(temperature_c=99.0, vibration_mm_s=5.0),
                       CONTEXTO, SEM_ANOMALIA)
    decisao = decide_health("MTR-001", alertas, HealthStatus.OPERACAO_NORMAL)
    assert decisao.status is HealthStatus.CRITICO_MANUTENCAO
    assert "SOBREAQUECIMENTO" in decisao.reason


def test_ocorrencia_info_nao_degrada_o_status():
    contexto = {**CONTEXTO, "efficiency_pct": 92.4}
    referencia = {"efficiency_pct": 93.6, "frequency_hz": 60}
    alertas = evaluate(leitura(), contexto, SEM_ANOMALIA, referencia)
    assert decide_health("MTR-001", alertas).status is HealthStatus.OPERACAO_NORMAL


# --------------------------------------------------- contexto externo faltando
def test_contexto_incompleto_e_reportado():
    contexto = {**CONTEXTO, "temp_alarm_c": None, "insulation_limit_c": None}
    faltando = missing_context(contexto)
    assert len(faltando) == 2
    assert missing_context(CONTEXTO) == []
