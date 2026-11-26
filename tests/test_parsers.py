"""Testes dos parsers do robô de scraping (HTML → modelos validados)."""

import pytest

from digitaltwin.scraping.parsers import (
    _to_float,
    parse_catalog_index,
    parse_catalog_model,
    parse_efficiency_curve,
    parse_thermal_classes,
    parse_troubleshooting,
)

URL = "http://exemplo.local/pagina.html"


# --------------------------------------------------------------- utilidades
def test_to_float_tolera_unidade_virgula_e_tolerancia():
    assert _to_float("155 °C") == 155.0
    assert _to_float("4,5 mm/s") == 4.5
    assert _to_float("+/- 10 %") == 10.0     # o '-' da tolerância não é sinal
    assert _to_float("± 10 %") == 10.0
    assert _to_float("—") is None
    assert _to_float("") is None
    assert _to_float("sem numero") is None


# ------------------------------------------- classes térmicas (IEC 60085)
def test_classes_termicas_extraidas_da_tabela_normativa(thermal_html):
    classes = parse_thermal_classes(thermal_html, URL)
    assert len(classes) >= 6

    por_letra = {c.old_iec_class: c for c in classes if c.old_iec_class}
    # Valores canônicos da IEC 60085 — servem de âncora de regressão.
    assert por_letra["B"].max_hotspot_c == 130
    assert por_letra["F"].max_hotspot_c == 155
    assert por_letra["H"].max_hotspot_c == 180


def test_classes_termicas_sem_tabela_falha_explicitamente():
    with pytest.raises(ValueError):
        parse_thermal_classes("<html><body><p>nada</p></body></html>", URL)


# ------------------------------------- curva de rendimento (IEC 60034-30)
def test_curva_de_rendimento_reconstroi_cabecalho_de_dois_niveis(efficiency_html):
    pontos = parse_efficiency_curve(efficiency_html, URL)
    assert len(pontos) > 100

    assert {p.poles for p in pontos} == {2, 4, 6}
    assert {p.frequency_hz for p in pontos} == {50, 60}

    achado = {(p.power_kw, p.poles, p.frequency_hz): p.efficiency_pct for p in pontos}
    assert achado[(22.0, 4, 60)] == 93.6
    assert achado[(75.0, 2, 60)] == 94.1
    assert achado[(160.0, 4, 50)] == 95.8
    # A célula 160 kW / 4 polos / 60 Hz é um travessão na fonte: não vira ponto.
    assert (160.0, 4, 60) not in achado


def test_curva_de_rendimento_valores_dentro_da_faixa_valida(efficiency_html):
    for ponto in parse_efficiency_curve(efficiency_html, URL):
        assert 0 < ponto.efficiency_pct <= 100
        assert ponto.power_kw > 0


# --------------------------------------------- catálogo do fabricante
def test_indice_do_catalogo_descobre_as_fichas(catalog_index_html):
    urls = parse_catalog_index(catalog_index_html, "http://portal:8000/index.html")
    assert len(urls) == 5
    assert all(url.startswith("http://portal:8000/modelos/") for url in urls)
    assert len(set(urls)) == len(urls)          # sem links duplicados


def test_ficha_tecnica_extrai_dados_nominais_e_limites(catalog_model_html):
    spec = parse_catalog_model(catalog_model_html, URL)

    assert spec.model == "SIMOTICS GP"
    assert spec.manufacturer == "Siemens"
    assert spec.rated_power_kw == 22
    assert spec.poles == 4
    assert spec.frequency_hz == 60
    assert spec.insulation_class == "F"
    assert spec.service_factor == 1.15
    assert spec.ie_class == "IE2"

    # Os limites são o que o motor de regras consome.
    assert spec.temp_alarm_c == 80
    assert spec.temp_trip_c == 95
    assert spec.vibration_alert_mm_s == 4.5
    assert spec.vibration_critical_mm_s == 7.1
    assert spec.voltage_tolerance_pct == 10
    assert spec.source_url == URL


def test_ficha_sem_tabela_de_dados_falha():
    with pytest.raises(ValueError):
        parse_catalog_model("<html><body><h2>Modelo</h2></body></html>", URL)


# --------------------------------------------- guia de troubleshooting
def test_guia_de_troubleshooting_estrutura_causas_e_acoes(troubleshooting_html):
    entradas = parse_troubleshooting(troubleshooting_html, URL)
    codigos = {e.code for e in entradas}

    # Todo rule_code emitido pelo motor de regras precisa existir no guia.
    assert {
        "SOBREAQUECIMENTO", "VIBRACAO_EXCESSIVA", "CORRENTE_ELEVADA",
        "TENSAO_FORA_DE_FAIXA", "COMPORTAMENTO_ANOMALO", "BAIXO_RENDIMENTO",
    } <= codigos

    vibracao = next(e for e in entradas if e.code == "VIBRACAO_EXCESSIVA")
    assert len(vibracao.probable_causes) >= 3
    assert len(vibracao.recommended_actions) >= 3
    assert vibracao.priority == "ALTA"
    assert vibracao.target_hours == 24


def test_guia_ausente_falha_explicitamente():
    with pytest.raises(ValueError):
        parse_troubleshooting("<html><body><table></table></body></html>", URL)
