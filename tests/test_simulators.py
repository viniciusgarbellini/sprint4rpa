"""Simuladores de sensores e do sistema legado (serviços HTTP do compose)."""

import random
from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from legacy_api import app as legacy  # noqa: E402
from sensor_simulator import app as sensor  # noqa: E402

NOON = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def test_regime_normal_respeita_os_limites_do_catalogo():
    rng = random.Random(1)
    for tag, spec in sensor.ASSETS.items():
        for _ in range(200):
            values = sensor.physical_reading(tag, NOON, None, rng)
            assert values["temperature_c"] < 80          # alarme do catálogo
            assert values["vibration_mm_s"] < 4.5         # zona de alerta ISO 10816
            assert values["current_a"] < spec["current_a"] * 1.15


@pytest.mark.parametrize("mode, metric, rises", [
    ("sobreaquecimento", "temperature_c", True),
    ("rolamento", "vibration_mm_s", True),
    ("sobrecarga", "current_a", True),
    ("subtensao", "voltage_v", False),
])
def test_falhas_sao_progressivas(mode, metric, rises):
    rng = random.Random(2)
    early = sensor.physical_reading("MTR-001", NOON, {"mode": mode, "step": 1}, rng)[metric]
    late = sensor.physical_reading("MTR-001", NOON, {"mode": mode, "step": 15}, rng)[metric]
    assert (late > early) if rises else (late < sensor.ASSETS["MTR-001"]["voltage_v"] * 0.9)


def test_mensagem_em_unidades_imperiais_e_convertivel():
    rng = random.Random(3)
    values = {"temperature_c": 60.0, "vibration_mm_s": 2.54, "current_a": 100.0,
              "voltage_v": 440.0, "rpm": 3550.0, "power_kw": 74.57}
    sensor.IMPERIAL_RATIO = 1.0
    message = sensor.to_message(1, "MTR-001", NOON, values, rng)
    assert message["temperature_unit"] == "°F" and message["temperature"] == 140.0
    assert message["voltage_unit"] == "kV" and message["voltage"] == 0.44


def test_api_do_simulador_injeta_falha_e_confirma_mensagens():
    client = TestClient(sensor.app)
    sensor._buffer.clear()
    sensor._produce_once()
    assert len(client.get("/readings").json()) == len(sensor.ASSETS)

    assert client.post("/faults/mtr-002", json={"mode": "rolamento"}).status_code == 200
    assert "MTR-002" in client.get("/faults").json()["active"]
    assert client.post("/faults/MTR-002", json={"mode": "inexistente"}).status_code == 400
    assert client.post("/faults/MTR-999", json={"mode": "rolamento"}).status_code == 404

    ids = [m["id"] for m in client.get("/readings").json()]
    assert client.post("/ack", json={"ids": ids}).json()["remaining"] == 0
    assert client.delete("/faults/MTR-002").json()["removida"] is True


def test_legado_e_deterministico_e_respeita_o_watermark():
    client = TestClient(legacy.app)
    assert len(client.get("/assets").json()) == 5
    first = client.get("/assets/MTR-001/readings").json()
    again = client.get("/assets/MTR-001/readings").json()
    assert first and [r["id"] for r in first] == [r["id"] for r in again]

    since = first[-2]["timestamp"]
    incremental = client.get("/assets/MTR-001/readings", params={"since": since}).json()
    assert [r["id"] for r in incremental] == [first[-1]["id"]]
    assert client.get("/assets/MTR-999/readings").status_code == 404
