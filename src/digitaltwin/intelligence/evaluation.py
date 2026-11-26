"""Benchmark do detector — mede, com cenários rotulados, o que a Sprint 3 só afirmava.

Pergunta respondida: *quantos alarmes falsos o sistema gera em operação normal
e quão rápido ele detecta cada tipo de falha?* — comparando quatro
configurações da Camada 3:

| Configuração              | O que roda                                          |
|---------------------------|-----------------------------------------------------|
| `regras`                  | só limites técnicos externos (scraping)             |
| `regras+baseline`         | + z-score por métrica frente ao baseline do ativo   |
| `sprint3` (completo)      | + Isolation Forest (contaminação 5 %) — última leitura |
| `final` (Sprint 4)        | + modelo calibrado (1 %) + confirmação 2-de-3       |

Além disso, uma **grade de calibração** mostra o efeito da contaminação do
Isolation Forest (5 %, 2 %, 1 %, 0,5 %) com e sem confirmação — foi ela que
justificou o novo padrão de 1 %.

Metodologia (100% reprodutível, sem banco e sem rede):

* **Ativos e limites reais do projeto** — os 5 motores e os limites coletados
  pelo robô de scraping (`data/external/*.json`).
* **Regime normal** — o mesmo modelo físico do simulador de sensores (ciclo
  diário de temperatura, carga 70–85 %, ruído). Treino: 7 dias, 1 leitura/hora.
* **Operação normal** — 300 leituras por ativo (1.500 no total) para medir
  alarmes falsos.
* **Falhas** — 5 cenários progressivos × 5 ativos, 30 leituras cada, com a
  falha ativa desde a 1ª leitura: sobreaquecimento, rolamento, sobrecarga,
  subtensão e anomalia sutil (tudo dentro dos limites do fabricante).

Métricas: taxa de leituras com alarme falso, aberturas de alarme falso por
1.000 leituras (o "pisca-pisca"), taxa de detecção e latência em leituras.
Ocorrências INFO (rendimento normativo) ficam fora: não são falha.

Uso: `python -m digitaltwin.main benchmark` → `evidencias/benchmark/`.
"""

import json
import math
import random
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from digitaltwin.events import rules
from digitaltwin.intelligence.detector import AnomalyDetector
from digitaltwin.models import Alert, AnomalyVerdict, SensorReading, Severity

_ROOT = Path(__file__).resolve().parents[3]
EXTERNAL = _ROOT / "data" / "external"
OUTPUT = _ROOT / "evidencias" / "benchmark"

ASSETS = {
    "MTR-001": {"model": "W22 IR3", "rated_current_a": 130, "rated_voltage_v": 440,
                "rated_rpm": 3550, "rated_power_kw": 75},
    "MTR-002": {"model": "GA-160", "rated_current_a": 280, "rated_voltage_v": 440,
                "rated_rpm": 1780, "rated_power_kw": 160},
    "MTR-003": {"model": "SIMOTICS GP", "rated_current_a": 42, "rated_voltage_v": 380,
                "rated_rpm": 1750, "rated_power_kw": 22},
    "MTR-004": {"model": "W22 IR4", "rated_current_a": 80, "rated_voltage_v": 440,
                "rated_rpm": 1185, "rated_power_kw": 45},
    "MTR-005": {"model": "M3BP 200", "rated_current_a": 55, "rated_voltage_v": 400,
                "rated_rpm": 1470, "rated_power_kw": 30},
}

FAULTS = ["sobreaquecimento", "rolamento", "sobrecarga", "subtensao", "anomalia_sutil"]
CONFIGS = ["regras", "regras+baseline", "sprint3", "final"]
SPRINT3_CONTAMINATION = 0.05
CALIBRATION_GRID = [0.05, 0.02, 0.01, 0.005]
NORMAL_PER_ASSET = 300
FAULT_LENGTH = 30


# ------------------------------------------------------------ modelo físico
def physical(spec: dict[str, Any], when: datetime, rng: random.Random,
             mode: str | None = None, step: int = 0) -> dict[str, float]:
    """Mesmas equações do simulador de sensores (services/sensor_simulator)."""
    phase = 2 * math.pi * (when.hour + when.minute / 60) / 24
    values = {
        "temperature_c": 58 + 6 * math.sin(phase) + rng.uniform(-1.5, 1.5),
        "vibration_mm_s": 2.2 + 0.5 * math.sin(phase / 2) + rng.uniform(-0.25, 0.25),
        "current_a": spec["rated_current_a"] * rng.uniform(0.70, 0.85),
        "voltage_v": spec["rated_voltage_v"] * rng.uniform(0.99, 1.01),
        "rpm": spec["rated_rpm"] * rng.uniform(0.995, 1.005),
        "power_kw": spec["rated_power_kw"] * rng.uniform(0.62, 0.80),
    }
    if mode == "sobreaquecimento":
        values["temperature_c"] += min(3.0 * step, 55)
    elif mode == "rolamento":
        values["vibration_mm_s"] += min(0.6 * step, 7.5)
        values["temperature_c"] += min(0.5 * step, 8)
    elif mode == "sobrecarga":
        values["current_a"] = spec["rated_current_a"] * (1.0 + min(0.05 * step, 0.45))
        values["temperature_c"] += min(1.5 * step, 25)
        values["power_kw"] = spec["rated_power_kw"] * (0.95 + min(0.03 * step, 0.25))
    elif mode == "subtensao":
        values["voltage_v"] = spec["rated_voltage_v"] * rng.uniform(0.855, 0.865)
        values["current_a"] *= 1.08
    elif mode == "anomalia_sutil":
        values["current_a"] *= 1.10
        values["rpm"] *= 0.985
        values["power_kw"] *= 1.08
    return values


def reading(tag: str, when: datetime, values: dict[str, float]) -> SensorReading:
    return SensorReading(
        asset_tag=tag, measured_at=when,
        temperature_c=round(values["temperature_c"], 2),
        vibration_mm_s=round(values["vibration_mm_s"], 2),
        current_a=round(values["current_a"], 2), voltage_v=round(values["voltage_v"], 1),
        rpm=int(values["rpm"]), power_kw=round(values["power_kw"], 2),
    )


# ------------------------------------------------------- contexto (scraping)
def load_context() -> dict[str, dict[str, Any]]:
    """Monta o equivalente da view v_asset_context a partir dos JSON coletados."""
    catalog = {item["model"].upper(): item for item in
               json.loads((EXTERNAL / "portal_catalogo.json").read_text(encoding="utf-8"))["records"]}
    thermal = {(item.get("old_iec_class") or "").upper(): item for item in
               json.loads((EXTERNAL / "iec60085_thermal_classes.json")
                          .read_text(encoding="utf-8"))["records"]}
    contexts = {}
    for tag, spec in ASSETS.items():
        item = catalog[spec["model"].upper()]
        limit = thermal.get((item.get("insulation_class") or "").upper(), {})
        contexts[tag] = {
            "tag": tag, **spec, **{k: item.get(k) for k in (
                "poles", "frequency_hz", "insulation_class", "service_factor",
                "efficiency_pct", "ie_class", "temp_alarm_c", "temp_trip_c",
                "vibration_alert_mm_s", "vibration_critical_mm_s",
                "voltage_tolerance_pct")},
            "insulation_limit_c": limit.get("max_hotspot_c"),
        }
    return contexts


# ------------------------------------------------------------ simulação
def _evaluate(config: str, detector: AnomalyDetector, item: SensorReading,
              context: dict[str, Any]) -> list[Alert]:
    if config == "regras":
        verdict = AnomalyVerdict(asset_tag=item.asset_tag, measured_at=item.measured_at)
    else:
        verdict = detector.evaluate(item)
    found = rules.evaluate(item, context, verdict, None)
    return [a for a in found if a.severity is not Severity.INFO]


def simulate(config: str, detector: AnomalyDetector, stream: list[SensorReading],
             context: dict[str, Any], window: int = 3, hits: int = 2
             ) -> list[set[str]]:
    """Conjunto de regras com alarme ativo após cada leitura do fluxo."""
    states: list[set[str]] = []
    history: list[list[Alert]] = []
    active: set[str] = set()
    for item in stream:
        history.append(_evaluate(config, detector, item, context))
        if config == "final":
            confirmed = rules.confirm(history[-window:], active, hits)
            active = {a.rule_code for a in confirmed}
        else:
            active = {a.rule_code for a in history[-1]}
        states.append(set(active))
    return states


def _openings(states: list[set[str]]) -> int:
    previous: set[str] = set()
    total = 0
    for state in states:
        total += len(state - previous)
        previous = state
    return total


def _build_data(seed: int) -> dict[str, Any]:
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    data: dict[str, Any] = {}
    for index, (tag, spec) in enumerate(ASSETS.items()):
        rng = random.Random(seed + index)
        history = [reading(tag, start + timedelta(hours=h),
                           physical(spec, start + timedelta(hours=h), rng))
                   for h in range(168)]
        t0 = start + timedelta(days=8)
        normal = [reading(tag, t0 + timedelta(seconds=60 * i),
                          physical(spec, t0 + timedelta(seconds=60 * i), rng))
                  for i in range(NORMAL_PER_ASSET)]
        faults = {}
        for mode in FAULTS:
            t1 = start + timedelta(days=9, hours=rng.randint(0, 23))
            faults[mode] = [reading(tag, t1 + timedelta(seconds=60 * i),
                                    physical(spec, t1 + timedelta(seconds=60 * i), rng,
                                             mode, i + 1))
                            for i in range(FAULT_LENGTH)]
        data[tag] = {"history": history, "normal": normal, "faults": faults}
    return data


def _detector(config: str, tag: str, history: list[SensorReading],
              contamination: float | None) -> AnomalyDetector:
    if config in ("regras", "regras+baseline"):
        return AnomalyDetector(tag, use_ml=False).fit(history)
    return AnomalyDetector(tag, contamination=contamination).fit(history)


def evaluate_config(config: str, data: dict[str, Any], contexts: dict[str, Any],
                    contamination: float | None = None) -> dict[str, Any]:
    alarm_readings = openings = 0
    per_fault: dict[str, Any] = {mode: {"lat": [], "caught": {}} for mode in FAULTS}
    for tag, item in data.items():
        detector = _detector(config, tag, item["history"], contamination)
        states = simulate(config, detector, item["normal"], contexts[tag])
        alarm_readings += sum(1 for state in states if state)
        openings += _openings(states)
        for mode in FAULTS:
            states = simulate(config, detector, item["faults"][mode], contexts[tag])
            first = next((i for i, state in enumerate(states) if state), None)
            if first is not None:
                per_fault[mode]["lat"].append(first + 1)
                for code in states[first]:
                    per_fault[mode]["caught"][code] = per_fault[mode]["caught"].get(code, 0) + 1

    total_normal = NORMAL_PER_ASSET * len(ASSETS)
    faults = {
        mode: {
            "detectados": len(v["lat"]),
            "casos": len(ASSETS),
            "latencia_media": round(statistics.fmean(v["lat"]), 1) if v["lat"] else None,
            "latencia_max": max(v["lat"]) if v["lat"] else None,
            "regras_que_detectaram": v["caught"],
        }
        for mode, v in per_fault.items()
    }
    detected = sum(v["detectados"] for v in faults.values())
    latencies = [lat for v in per_fault.values() for lat in v["lat"]]
    return {
        "contaminacao": contamination,
        "taxa_alarme_falso_pct": round(100 * alarm_readings / total_normal, 2),
        "aberturas_falsas_por_1000": round(1000 * openings / total_normal, 1),
        "deteccao_pct": round(100 * detected / (len(FAULTS) * len(ASSETS)), 1),
        "latencia_media_geral": round(statistics.fmean(latencies), 2) if latencies else None,
        "falhas": faults,
    }


def run_benchmark(seed: int = 2026, calibration: bool = True) -> dict[str, Any]:
    from digitaltwin.config import settings

    contexts = load_context()
    data = _build_data(seed)
    contamination = {"regras": None, "regras+baseline": None,
                     "sprint3": SPRINT3_CONTAMINATION, "final": settings.ml_contamination}
    results: dict[str, Any] = {
        "seed": seed,
        "normal_readings": NORMAL_PER_ASSET * len(ASSETS),
        "fault_cases": len(FAULTS) * len(ASSETS),
        "configs": {c: evaluate_config(c, data, contexts, contamination[c]) for c in CONFIGS},
        "calibracao": [],
    }
    if calibration:
        for value in CALIBRATION_GRID:
            for config in ("sprint3", "final"):
                item = evaluate_config(config, data, contexts, value)
                results["calibracao"].append({
                    "contaminacao": value,
                    "confirmacao": config == "final",
                    **{k: item[k] for k in ("taxa_alarme_falso_pct",
                                            "aberturas_falsas_por_1000", "deteccao_pct",
                                            "latencia_media_geral")},
                })
    return results


def render_markdown(results: dict[str, Any]) -> str:
    labels = {"regras": "Só regras (limites externos)",
              "regras+baseline": "Regras + baseline (z-score)",
              "sprint3": "Sprint 3 — regras + baseline + Isolation Forest (5 %)",
              "final": "**Final — modelo calibrado (1 %) + confirmação 2-de-3**"}
    lines = [
        "# Benchmark do detector de anomalias",
        "",
        f"Gerado por `python -m digitaltwin.main benchmark` (semente {results['seed']}). "
        f"{results['normal_readings']} leituras de operação normal e "
        f"{results['fault_cases']} casos de falha (5 cenários × 5 motores), com os "
        "limites reais coletados pelo robô de scraping.",
        "",
        "## Resumo",
        "",
        "| Configuração | Leituras com alarme falso | Aberturas falsas / 1.000 leituras | Falhas detectadas |",
        "|---|---|---|---|",
    ]
    for config in CONFIGS:
        item = results["configs"][config]
        lines.append(f"| {labels[config]} | {item['taxa_alarme_falso_pct']} % | "
                     f"{item['aberturas_falsas_por_1000']} | {item['deteccao_pct']} % |")
    lines += ["", "## Detecção por cenário (detectados / casos · latência média em leituras)", "",
              "| Cenário | " + " | ".join(labels[c].replace("**", "") for c in CONFIGS) + " |",
              "|---" * (len(CONFIGS) + 1) + "|"]
    for mode in FAULTS:
        cells = []
        for config in CONFIGS:
            item = results["configs"][config]["falhas"][mode]
            latency = "—" if item["latencia_media"] is None else f"{item['latencia_media']}"
            cells.append(f"{item['detectados']}/{item['casos']} · {latency}")
        lines.append(f"| {mode} | " + " | ".join(cells) + " |")
    if results.get("calibracao"):
        lines += ["", "## Calibração do Isolation Forest (contaminação × confirmação)", "",
                  "| Contaminação | Confirmação 2-de-3 | Leituras com alarme falso | "
                  "Aberturas falsas / 1.000 | Detecção | Latência média |",
                  "|---|---|---|---|---|---|"]
        for row in results["calibracao"]:
            lines.append(
                f"| {row['contaminacao'] * 100:g} % | "
                f"{'sim' if row['confirmacao'] else 'não'} | "
                f"{row['taxa_alarme_falso_pct']} % | {row['aberturas_falsas_por_1000']} | "
                f"{row['deteccao_pct']} % | {row['latencia_media_geral']} |")
    lines += ["", "## Quem detectou primeiro (configuração final)", ""]
    for mode in FAULTS:
        caught = results["configs"]["final"]["falhas"][mode]["regras_que_detectaram"]
        lines.append(f"- **{mode}**: " + (", ".join(f"{k} ({v})" for k, v in
                                                    sorted(caught.items())) or "—"))
    lines += [
        "",
        "## Como ler",
        "",
        "- *Leituras com alarme falso*: fração das leituras normais em que havia algum "
        "alarme (não-INFO) ativo.",
        "- *Aberturas falsas*: quantas vezes um alarme falso **abriu** — cada abertura "
        "viraria notificação e possivelmente OS. É a medida do \"pisca-pisca\".",
        "- *Latência*: em quantas leituras a falha foi detectada (1 = já na primeira).",
        "- Treino feito uma vez sobre 7 dias de histórico normal; em produção o "
        "`event_bot` retreina a cada ciclo (resultado equivalente para regime estável).",
    ]
    return "\n".join(lines) + "\n"


def main() -> Path:
    results = run_benchmark()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "benchmark.json").write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
    markdown = render_markdown(results)
    (OUTPUT / "benchmark.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    return OUTPUT / "benchmark.md"


if __name__ == "__main__":
    main()
