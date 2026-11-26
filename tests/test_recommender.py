"""Testes do apoio inicial à decisão (recomendador)."""

from datetime import datetime, timezone

from digitaltwin.events.recommender import build_recommendation, enrich
from digitaltwin.models import Alert, AlertSource, Severity

AGORA = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)

GUIA = {
    "code": "VIBRACAO_EXCESSIVA",
    "symptom": "Vibracao global (RMS) fora da zona admissivel",
    "probable_causes": ["Desalinhamento eixo-carga", "desbalanceamento do rotor"],
    "recommended_actions": ["Conferir alinhamento a laser", "reapertar chumbadores"],
    "priority": "ALTA",
    "target_hours": 24,
    "source_url": "http://portal:8000/suporte/troubleshooting.html",
}


def alerta(codigo: str = "VIBRACAO_EXCESSIVA",
           severidade: Severity = Severity.ALERTA) -> Alert:
    return Alert(
        asset_tag="MTR-001",
        rule_code=codigo,
        severity=severidade,
        source=AlertSource.RULE,
        metric="vibration_mm_s",
        value=5.0,
        limit_value=4.5,
        detected_at=AGORA,
        message="Vibração acima do limite.",
    )


def test_recomendacao_vem_do_guia_coletado_e_nao_do_codigo():
    texto = build_recommendation(alerta(), GUIA)
    assert "Desalinhamento eixo-carga" in texto
    assert "Conferir alinhamento a laser" in texto
    assert "Prioridade ALTA" in texto
    assert "24 h" in texto


def test_acoes_saem_numeradas_na_ordem_do_guia():
    texto = build_recommendation(alerta(), GUIA)
    assert texto.index("1) Conferir alinhamento") < texto.index("2) reapertar")


def test_sem_guia_devolve_orientacao_generica_e_avisa():
    texto = build_recommendation(alerta(), None)
    assert "MTR-001" in texto
    assert "inspeção em campo" in texto
    assert "scraping" in texto


def test_prazo_padrao_por_severidade_quando_o_guia_nao_define():
    guia_sem_prazo = {**GUIA, "target_hours": None, "priority": None}
    critico = build_recommendation(alerta(severidade=Severity.CRITICO), guia_sem_prazo)
    assert "8 h" in critico
    informativo = build_recommendation(alerta(severidade=Severity.INFO), guia_sem_prazo)
    assert "720 h" in informativo


def test_enrich_anexa_recomendacao_e_proveniencia():
    resultado = enrich(alerta(), GUIA)
    assert resultado.recommendation
    assert resultado.context["guia_encontrado"] is True
    assert resultado.context["guia_fonte"] == GUIA["source_url"]


def test_enrich_registra_ausencia_do_guia():
    resultado = enrich(alerta(), None)
    assert resultado.context["guia_encontrado"] is False
