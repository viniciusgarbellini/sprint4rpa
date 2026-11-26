"""Gera dados de campo para as RPAs de arquivo e de planilha (demonstração).

* `data/manual/ronda_manutencao.xlsx` — planilha de ronda preenchida pelos
  operadores (lida pelo `manual_bot`);
* `data/drop/remessa_pcm_<data>.csv` — remessa do PCM (lida e arquivada pelo
  `file_bot`), com uma linha propositalmente sem TAG e outra em °F/in/s, para
  evidenciar o descarte com log (status PARTIAL) e a conversão de unidades.

Os valores seguem o regime normal de cada motor (mesma física do simulador):
dado de campo realista não distorce o baseline aprendido.

Origem: `gen_manual_xlsx` da Sprint 1, que sorteava valores em faixas largas.
"""

import csv
import random
from datetime import datetime, timedelta, timezone

import openpyxl

from digitaltwin.config import settings

RATED = {"MTR-001": (130, 440, 3550), "MTR-002": (280, 440, 1780),
         "MTR-003": (42, 380, 1750), "MTR-004": (80, 440, 1185),
         "MTR-005": (55, 400, 1470)}
OPERATORS = ["Operador A", "Operador B", "Operador C"]
HEADER = ["asset_tag", "timestamp", "temperature", "temperature_unit", "vibration",
          "vibration_unit", "current", "current_unit", "voltage", "voltage_unit", "rpm"]


def _row(rng: random.Random, tag: str, when: datetime) -> list:
    current, voltage, rpm = RATED[tag]
    return [tag, when.isoformat(), round(rng.uniform(55, 64), 1), "°C",
            round(rng.uniform(1.9, 2.6), 2), "mm/s", round(current * rng.uniform(0.70, 0.85), 1),
            "A", round(voltage * rng.uniform(0.99, 1.01), 1), "V",
            int(rpm * rng.uniform(0.995, 1.005))]


def generate(seed: int = 4) -> dict[str, str]:
    rng = random.Random(seed)
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    settings.manual_folder.mkdir(parents=True, exist_ok=True)
    xlsx = settings.manual_folder / "ronda_manutencao.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Ronda"
    sheet.append([*HEADER, "operator"])
    for index in range(15):                     # 3 rondas × 5 motores
        tag = list(RATED)[index % 5]
        when = now - timedelta(hours=48 - 12 * (index // 5))
        sheet.append([*_row(rng, tag, when), OPERATORS[index % 3]])
    workbook.save(xlsx)

    settings.drop_folder.mkdir(parents=True, exist_ok=True)
    csv_path = settings.drop_folder / f"remessa_pcm_{now:%Y-%m-%d}.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        for index, tag in enumerate(RATED):
            writer.writerow(_row(rng, tag, now - timedelta(hours=30 - index)))
        writer.writerow(["MTR-003", (now - timedelta(hours=20)).isoformat(), 140.0, "°F",
                         0.09, "in/s", 31.5, "A", 381.0, "V", 1748])   # termografia em °F
        writer.writerow(["", (now - timedelta(hours=19)).isoformat(), 60.0, "°C",
                         2.1, "mm/s", 30.0, "A", 380.0, "V", 1750])    # sem TAG → descarte
    return {"planilha": str(xlsx), "remessa": str(csv_path)}


if __name__ == "__main__":
    print(generate())
