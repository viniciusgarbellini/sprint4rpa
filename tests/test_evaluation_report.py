"""Benchmark do detector (contexto + física) e renderização do relatório."""

from datetime import datetime, timezone

from digitaltwin.intelligence import evaluation as ev
from digitaltwin.reporting.fleet_report import render_html


def test_contexto_do_benchmark_usa_limites_coletados_por_scraping():
    contexts = ev.load_context()
    assert set(contexts) == set(ev.ASSETS)
    for context in contexts.values():
        assert context["temp_alarm_c"] and context["temp_trip_c"]
        # classe F → 155 °C, classe H → 180 °C (IEC 60085)
        assert context["insulation_limit_c"] in (155.0, 180.0)


def test_regras_mais_baseline_sem_alarme_falso_e_detectando_tudo():
    data = ev._build_data(seed=7)
    result = ev.evaluate_config("regras+baseline", data, ev.load_context())
    assert result["taxa_alarme_falso_pct"] == 0.0
    assert result["deteccao_pct"] == 100.0


def test_so_regras_nao_ve_a_anomalia_sutil():
    data = ev._build_data(seed=7)
    result = ev.evaluate_config("regras", data, ev.load_context())
    assert result["falhas"]["anomalia_sutil"]["detectados"] == 0


def test_relatorio_html_autocontido():
    now = datetime(2026, 11, 26, 9, 0, tzinfo=timezone.utc)
    data = {
        "gerado_em": now, "janela_horas": 24,
        "kpis": {"alertas": 3, "criticos": 1, "mtta_min": 4.5, "sla_pct": 100.0},
        "saude": [{"tag": "MTR-001", "name": "Bomba <principal>", "plant_name": "SP",
                   "area_name": "Bombas", "health_status": "CRITICO_MANUTENCAO",
                   "health_reason": "1 crítica", "open_work_orders": 1,
                   "last_reading_at": now}],
        "alertas_ativos": [], "os_ativas": [], "automacoes": [], "coleta": [],
    }
    page = render_html(data)
    assert page.startswith("<!doctype html>")
    assert "Bomba &lt;principal&gt;" in page          # conteúdo escapado
    assert "Crítico / Manutenção" in page
    assert "http" not in page.split("<body>")[0].replace("http-equiv", "")  # sem CDN
