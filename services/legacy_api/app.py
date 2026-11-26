"""Mock do sistema legado de manutenção (PCM): cadastro + histórico de medições.

Origem: Sprint 1. Ajustes da versão final (Sprint 4):

* o cadastro usa os mesmos nomes/modelos do restante da plataforma (antes cada
  sprint tinha uma grafia), porque é o legado que manda no dado mestre;
* as medições ficam numa **grade fixa de 15 minutos** com id determinístico
  (`<tag>-<epoch>`): pedir duas vezes o mesmo intervalo devolve exatamente os
  mesmos registros — o que torna a idempotência e o *watermark* verificáveis;
* sem picos aleatórios de temperatura: anomalia agora é um cenário injetado de
  propósito no simulador de sensores, não ruído que dispara alarme falso.

Endpoints:
  GET /assets                          → cadastro completo
  GET /assets/{tag}/readings?since=ISO → medições da grade desde `since`
  GET /healthz
"""

import math
import os
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, HTTPException

GRID_MINUTES = int(os.getenv("LEGACY_GRID_MINUTES", "15"))
MAX_READINGS = int(os.getenv("LEGACY_MAX_READINGS", "8"))

app = FastAPI(title="Sistema legado de manutenção (mock)")

ASSETS: list[dict[str, Any]] = [
    {"tag": "MTR-001", "name": "Motor Bomba Principal", "manufacturer": "WEG",
     "model": "W22 IR3", "rated_power_kw": 75.0, "rated_voltage_v": 440.0,
     "rated_current_a": 130.0, "rated_rpm": 3550, "location": "Planta SP - Bombeamento",
     "installation_date": "2019-05-12", "status": "ACTIVE"},
    {"tag": "MTR-002", "name": "Motor Compressor de Ar", "manufacturer": "Atlas Copco",
     "model": "GA-160", "rated_power_kw": 160.0, "rated_voltage_v": 440.0,
     "rated_current_a": 280.0, "rated_rpm": 1780, "location": "Planta SP - Compressores",
     "installation_date": "2020-09-03", "status": "ACTIVE"},
    {"tag": "MTR-003", "name": "Motor Esteira Linha 2", "manufacturer": "Siemens",
     "model": "SIMOTICS GP", "rated_power_kw": 22.0, "rated_voltage_v": 380.0,
     "rated_current_a": 42.0, "rated_rpm": 1750, "location": "Planta SP - Linha 2",
     "installation_date": "2018-02-20", "status": "ACTIVE"},
    {"tag": "MTR-004", "name": "Motor Exaustor Casa de Maquinas", "manufacturer": "WEG",
     "model": "W22 IR4", "rated_power_kw": 45.0, "rated_voltage_v": 440.0,
     "rated_current_a": 80.0, "rated_rpm": 1185, "location": "Planta SP - Exaustao",
     "installation_date": "2021-11-15", "status": "ACTIVE"},
    {"tag": "MTR-005", "name": "Motor Bomba de Utilidades", "manufacturer": "ABB",
     "model": "M3BP 200", "rated_power_kw": 30.0, "rated_voltage_v": 400.0,
     "rated_current_a": 55.0, "rated_rpm": 1470, "location": "Planta Campinas - Utilidades",
     "installation_date": "2022-03-01", "status": "ACTIVE"},
]
_BY_TAG = {asset["tag"]: asset for asset in ASSETS}


def _grid_floor(moment: datetime) -> datetime:
    minute = (moment.minute // GRID_MINUTES) * GRID_MINUTES
    return moment.replace(minute=minute, second=0, microsecond=0)


def reading_at(asset: dict[str, Any], when: datetime) -> dict[str, Any]:
    """Medição determinística (mesmo instante → mesmos valores)."""
    epoch = int(when.timestamp())
    rng = random.Random(f"{asset['tag']}:{epoch}")
    phase = 2 * math.pi * (when.hour + when.minute / 60) / 24
    return {
        "id": f"{asset['tag']}-{epoch}",
        "asset_tag": asset["tag"],
        "timestamp": when.isoformat(),
        "temperature": round(58 + 6 * math.sin(phase) + rng.uniform(-1.5, 1.5), 2),
        "temperature_unit": "°C",
        "vibration": round(2.2 + 0.5 * math.sin(phase / 2) + rng.uniform(-0.25, 0.25), 2),
        "vibration_unit": "mm/s",
        "current": round(asset["rated_current_a"] * rng.uniform(0.70, 0.85), 2),
        "current_unit": "A",
        "voltage": round(asset["rated_voltage_v"] * rng.uniform(0.99, 1.01), 1),
        "voltage_unit": "V",
        "power": round(asset["rated_power_kw"] * rng.uniform(0.62, 0.80), 2),
        "power_unit": "kW",
        "rpm": int(asset["rated_rpm"] * rng.uniform(0.995, 1.005)),
    }


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/assets")
def list_assets() -> list[dict[str, Any]]:
    return ASSETS


@app.get("/assets/{tag}/readings")
def get_readings(tag: str, since: str = "1970-01-01T00:00:00+00:00") -> list[dict[str, Any]]:
    asset = _BY_TAG.get(tag.upper())
    if asset is None:
        raise HTTPException(404, f"Ativo não encontrado: {tag}")
    try:
        since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(400, f"`since` inválido: {since!r}") from exc
    if since_dt.tzinfo is None:
        since_dt = since_dt.replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)
    slots: list[datetime] = []
    slot = _grid_floor(now)
    while slot > since_dt and len(slots) < MAX_READINGS:
        slots.append(slot)
        slot -= timedelta(minutes=GRID_MINUTES)
    return [reading_at(asset, moment) for moment in reversed(slots)]


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("LEGACY_API_PORT", "8001")))
