"""Simulador de sensores IoT (HTTP com buffer) — com injeção de falhas.

Origem: Sprint 1, onde as leituras eram aleatórias (uniformes em faixas largas e
com "anomalias" sorteadas). Isso servia para exercitar a normalização, mas não
para a camada de inteligência: com dado aleatório não existe "comportamento
normal" a aprender, e o motor de regras dispararia o tempo todo.

Versão final (Sprint 4):

* cada motor tem um **regime normal próprio** (ciclo diário de temperatura,
  carga entre 70–85 % da nominal, ruído realista) — o mesmo perfil do histórico
  do seed, então o baseline aprendido vale para o dado ao vivo;
* **falhas progressivas** podem ser injetadas por API, evoluindo a cada
  mensagem como numa degradação real — o operador vê a curva subir, o sistema
  detecta, abre a OS e avisa;
* mantém de propósito as **unidades heterogêneas** (°F, kV, hp, in/s) em ~70 %
  das mensagens, para continuar exercitando a normalização SI da Camada 1.

Endpoints:
  GET    /readings            → mensagens ainda não confirmadas
  POST   /ack                 → {"ids": [...]} confirma o processamento
  GET    /faults              → falhas ativas
  POST   /faults/{tag}        → {"mode": "sobreaquecimento" | "rolamento" |
                                  "sobrecarga" | "subtensao" | "anomalia_sutil"}
  DELETE /faults/{tag}        → encerra a falha (o motor volta ao normal)
  GET    /healthz
"""

import math
import os
import random
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException

PERIOD_S = float(os.getenv("SENSOR_PERIOD_S", "10"))
IMPERIAL_RATIO = float(os.getenv("SENSOR_IMPERIAL_RATIO", "0.7"))

# Mesmos motores e dados de placa do cadastro (legado / RPA de placa).
ASSETS: dict[str, dict[str, float]] = {
    "MTR-001": {"current_a": 130, "voltage_v": 440, "rpm": 3550, "power_kw": 75},
    "MTR-002": {"current_a": 280, "voltage_v": 440, "rpm": 1780, "power_kw": 160},
    "MTR-003": {"current_a": 42, "voltage_v": 380, "rpm": 1750, "power_kw": 22},
    "MTR-004": {"current_a": 80, "voltage_v": 440, "rpm": 1185, "power_kw": 45},
    "MTR-005": {"current_a": 55, "voltage_v": 400, "rpm": 1470, "power_kw": 30},
}

FAULT_MODES = {
    "sobreaquecimento": "temperatura sobe ~3 °C por leitura (ventilação obstruída)",
    "rolamento": "vibração cresce ~0,6 mm/s por leitura (desgaste de rolamento)",
    "sobrecarga": "corrente sobe ~5 % da nominal por leitura, com aquecimento",
    "subtensao": "tensão cai para 86 % da nominal, corrente sobe 8 %",
    "anomalia_sutil": "corrente +10 % e rotação −1,5 %, tudo DENTRO dos limites",
}

_buffer: list[dict[str, Any]] = []
_faults: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()
_seq = 0
_rng = random.Random(int(os.getenv("SENSOR_SEED", "2026")))


def physical_reading(tag: str, now: datetime, fault: dict[str, Any] | None,
                     rng: random.Random) -> dict[str, float]:
    """Leitura física em SI para o instante `now` (regime normal + falha)."""
    spec = ASSETS[tag]
    phase = 2 * math.pi * (now.hour + now.minute / 60) / 24
    temperature = 58 + 6 * math.sin(phase) + rng.uniform(-1.5, 1.5)
    vibration = 2.2 + 0.5 * math.sin(phase / 2) + rng.uniform(-0.25, 0.25)
    current = spec["current_a"] * rng.uniform(0.70, 0.85)
    voltage = spec["voltage_v"] * rng.uniform(0.99, 1.01)
    rpm = spec["rpm"] * rng.uniform(0.995, 1.005)
    power = spec["power_kw"] * rng.uniform(0.62, 0.80)

    if fault:
        step = fault["step"]
        mode = fault["mode"]
        if mode == "sobreaquecimento":
            temperature += min(3.0 * step, 55)
        elif mode == "rolamento":
            vibration += min(0.6 * step, 7.5)
            temperature += min(0.5 * step, 8)
        elif mode == "sobrecarga":
            current = spec["current_a"] * (1.0 + min(0.05 * step, 0.45))
            temperature += min(1.5 * step, 25)
            power = spec["power_kw"] * (0.95 + min(0.03 * step, 0.25))
        elif mode == "subtensao":
            voltage = spec["voltage_v"] * rng.uniform(0.855, 0.865)
            current *= 1.08
        elif mode == "anomalia_sutil":
            current *= 1.10
            rpm *= 0.985
            power *= 1.08

    return {"temperature_c": temperature, "vibration_mm_s": max(vibration, 0.1),
            "current_a": current, "voltage_v": voltage, "rpm": rpm, "power_kw": power}


def to_message(seq: int, tag: str, now: datetime, values: dict[str, float],
               rng: random.Random) -> dict[str, Any]:
    """Empacota a leitura como o sensor envia — às vezes em unidades imperiais."""
    imperial = rng.random() < IMPERIAL_RATIO
    message: dict[str, Any] = {
        "id": f"sim-{seq:010d}",
        "asset_tag": tag,
        "timestamp": now.isoformat(),
        "current": round(values["current_a"], 2),
        "current_unit": "A",
        "rpm": int(values["rpm"]),
    }
    if imperial:
        message.update(
            temperature=round(values["temperature_c"] * 9 / 5 + 32, 2), temperature_unit="°F",
            voltage=round(values["voltage_v"] / 1000, 5), voltage_unit="kV",
            power=round(values["power_kw"] / 0.7457, 2), power_unit="hp",
            vibration=round(values["vibration_mm_s"] / 25.4, 5), vibration_unit="in/s",
        )
    else:
        message.update(
            temperature=round(values["temperature_c"], 2), temperature_unit="°C",
            voltage=round(values["voltage_v"], 1), voltage_unit="V",
            power=round(values["power_kw"], 2), power_unit="kW",
            vibration=round(values["vibration_mm_s"], 3), vibration_unit="mm/s",
        )
    return message


def _produce_once() -> None:
    global _seq
    now = datetime.now(timezone.utc)
    with _lock:
        for tag in ASSETS:
            fault = _faults.get(tag)
            if fault:
                fault["step"] += 1
            _seq += 1
            values = physical_reading(tag, now, fault, _rng)
            _buffer.append(to_message(_seq, tag, now, values, _rng))
        if len(_buffer) > 5000:          # consumidor parado: descarta as mais antigas
            del _buffer[:1000]


def _producer_loop() -> None:
    while True:
        try:
            _produce_once()
        except Exception:
            pass
        time.sleep(PERIOD_S)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    threading.Thread(target=_producer_loop, daemon=True).start()
    yield


app = FastAPI(title="Simulador de sensores IoT (HTTP)", lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    return {"status": "ok", "buffer_size": len(_buffer), "faults": list(_faults)}


@app.get("/readings")
def readings() -> list[dict[str, Any]]:
    with _lock:
        return list(_buffer)


@app.post("/ack")
def ack(body: dict[str, Any]) -> dict[str, Any]:
    ids = set(body.get("ids", []))
    with _lock:
        before = len(_buffer)
        _buffer[:] = [m for m in _buffer if m["id"] not in ids]
        remaining = len(_buffer)
    return {"acked": before - remaining, "remaining": remaining}


@app.get("/faults")
def list_faults() -> dict[str, Any]:
    return {"active": _faults, "modes": FAULT_MODES}


@app.post("/faults/{tag}")
def inject_fault(tag: str, body: dict[str, Any]) -> dict[str, Any]:
    tag = tag.upper()
    mode = str(body.get("mode", "")).lower()
    if tag not in ASSETS:
        raise HTTPException(404, f"Ativo desconhecido: {tag}")
    if mode not in FAULT_MODES:
        raise HTTPException(400, f"Modo inválido. Use um de: {list(FAULT_MODES)}")
    with _lock:
        _faults[tag] = {"mode": mode, "step": 0,
                        "since": datetime.now(timezone.utc).isoformat()}
    return {"tag": tag, "mode": mode, "descricao": FAULT_MODES[mode]}


@app.delete("/faults/{tag}")
def clear_fault(tag: str) -> dict[str, Any]:
    with _lock:
        removed = _faults.pop(tag.upper(), None)
    return {"tag": tag.upper(), "removida": removed is not None}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("SENSOR_API_PORT", "8002")))
