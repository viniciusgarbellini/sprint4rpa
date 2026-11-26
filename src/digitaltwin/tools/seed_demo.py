"""Popula a demonstração ponta a ponta da plataforma consolidada.

Diferença para os seeds das sprints: aqui o cadastro **não** é inserido por
SQL direto. Ele nasce pelas próprias RPAs, como nasceria em produção:

1. **Cadastro mestre** — `api_bot` sincroniza do sistema legado; se o serviço
   legado não estiver no ar (execução local sem simuladores), o seed aplica o
   mesmo cadastro pelo repositório, com histórico SCD tipo 2.
2. **Placa do motor** — gera as imagens das placas e roda o `nameplate_bot`.
3. **Localização** — garante o `layout.csv` e roda o `association_bot`.
4. **Histórico** — 7 dias de operação normal (1 leitura/hora/ativo) em
   `readings_raw`/`readings_clean` com origem `seed` (identificada como tal).
5. **Contexto externo** — `scraping_bot`.
6. **Ciclo inicial** — `event_bot` e `maintenance_bot`.

Idempotente: chaves naturais e `ON CONFLICT` em todos os inserts.
"""

import csv
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Jsonb

from digitaltwin.config import settings
from digitaltwin.db import get_connection
from digitaltwin.logger import get_logger
from digitaltwin.models import Asset

log = get_logger("seed")

DEMO_ASSETS = [
    dict(tag="MTR-001", name="Motor Bomba Principal", manufacturer="WEG",
         model="W22 IR3", rated_power_kw=75, rated_voltage_v=440, rated_current_a=130,
         rated_rpm=3550, location="Planta SP - Bombeamento", installation_date="2019-05-12",
         plant_code="PLT-SP", plant_name="Planta Sao Paulo",
         area_code="A-BOMBAS", area_name="Bombeamento"),
    dict(tag="MTR-002", name="Motor Compressor de Ar", manufacturer="Atlas Copco",
         model="GA-160", rated_power_kw=160, rated_voltage_v=440, rated_current_a=280,
         rated_rpm=1780, location="Planta SP - Compressores", installation_date="2020-09-03",
         plant_code="PLT-SP", plant_name="Planta Sao Paulo",
         area_code="A-COMPRESSORES", area_name="Casa de Compressores"),
    dict(tag="MTR-003", name="Motor Esteira Linha 2", manufacturer="Siemens",
         model="SIMOTICS GP", rated_power_kw=22, rated_voltage_v=380, rated_current_a=42,
         rated_rpm=1750, location="Planta SP - Linha 2", installation_date="2018-02-20",
         plant_code="PLT-SP", plant_name="Planta Sao Paulo",
         area_code="A-ESTEIRAS", area_name="Linha 2 - Conveyor"),
    dict(tag="MTR-004", name="Motor Exaustor Casa de Maquinas", manufacturer="WEG",
         model="W22 IR4", rated_power_kw=45, rated_voltage_v=440, rated_current_a=80,
         rated_rpm=1185, location="Planta SP - Exaustao", installation_date="2021-11-15",
         plant_code="PLT-SP", plant_name="Planta Sao Paulo",
         area_code="A-EXAUSTAO", area_name="Casa de Maquinas - Exaustao"),
    dict(tag="MTR-005", name="Motor Bomba de Utilidades", manufacturer="ABB",
         model="M3BP 200", rated_power_kw=30, rated_voltage_v=400, rated_current_a=55,
         rated_rpm=1470, location="Planta Campinas - Utilidades",
         installation_date="2022-03-01", plant_code="PLT-CP", plant_name="Planta Campinas",
         area_code="A-UTILIDADES", area_name="Utilidades"),
]
_ASSET_FIELDS = set(Asset.model_fields)

HISTORY_HOURS = 168


def _registry() -> str:
    from digitaltwin.ingestion.api_bot import ApiBot

    result = ApiBot().run()
    if result["status"] != "FAILED":
        return "legado (api_bot)"
    log.warning("Sistema legado indisponível — aplicando o cadastro de referência localmente.")
    from digitaltwin.repository import Repository

    repo = Repository()
    for spec in DEMO_ASSETS:
        repo.upsert_asset(Asset(**{k: v for k, v in spec.items() if k in _ASSET_FIELDS}),
                          changed_by="seed", reason="cadastro de referência (legado offline)")
    return "cadastro de referência local"


def _nameplates() -> dict:
    from digitaltwin.registry.nameplate_bot import NameplateBot
    from digitaltwin.tools.gen_nameplates import generate_all

    generate_all(Path(settings.nameplate_drop_folder))
    return NameplateBot().run()


def _associations() -> dict:
    from digitaltwin.registry.association_bot import AssociationBot

    layout = Path(settings.association_source)
    if not layout.exists():
        layout.parent.mkdir(parents=True, exist_ok=True)
        with layout.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["tag", "plant_code", "plant_name", "area_code", "area_name"])
            for spec in DEMO_ASSETS:
                writer.writerow([spec["tag"], spec["plant_code"], spec["plant_name"],
                                 spec["area_code"], spec["area_name"]])
    return AssociationBot().run()


def _history() -> int:
    """7 dias de operação NORMAL — mesmo regime do simulador de sensores."""
    rng = random.Random(2026)
    now = datetime.now(timezone.utc)
    inserted = 0
    with get_connection() as conn:
        for spec in DEMO_ASSETS:
            tag = spec["tag"]
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM assets WHERE tag = %s", (tag,))
                row = cur.fetchone()
            if row is None:
                continue
            asset_id = row[0]
            for index in range(HISTORY_HOURS):
                measured_at = now - timedelta(hours=HISTORY_HOURS - index)
                phase = 2 * math.pi * (measured_at.hour + measured_at.minute / 60) / 24
                values = (
                    round(58 + 6 * math.sin(phase) + rng.uniform(-1.5, 1.5), 2),
                    round(2.2 + 0.5 * math.sin(phase / 2) + rng.uniform(-0.25, 0.25), 2),
                    round(spec["rated_current_a"] * rng.uniform(0.70, 0.85), 2),
                    round(spec["rated_voltage_v"] * rng.uniform(0.99, 1.01), 2),
                    int(spec["rated_rpm"] * rng.uniform(0.995, 1.005)),
                    round(spec["rated_power_kw"] * rng.uniform(0.62, 0.80), 2),
                )
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO readings_raw
                            (asset_tag, source, source_id, payload, received_at, run_id)
                        VALUES (%s,'seed',%s,%s,%s,%s)
                        ON CONFLICT (source, source_id) DO NOTHING
                        RETURNING id
                        """,
                        (tag, f"seed:{tag}:{index}",
                         Jsonb({"tag": tag, "origem": "historico_sintetico"}),
                         measured_at, str(uuid4())),
                    )
                    raw = cur.fetchone()
                    if raw is None:
                        continue
                    cur.execute(
                        """
                        INSERT INTO readings_clean
                            (raw_id, asset_id, asset_tag, measured_at, temperature_c,
                             vibration_mm_s, current_a, voltage_v, rpm, power_kw,
                             quality_score, flags)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1.0,'{}'::jsonb)
                        ON CONFLICT (raw_id) DO NOTHING
                        """,
                        (raw[0], asset_id, tag, measured_at, *values),
                    )
                    inserted += 1
        conn.commit()
    return inserted


def seed() -> None:
    from digitaltwin.events.bot import EventBot
    from digitaltwin.maintenance.bot import MaintenanceBot
    from digitaltwin.scraping.bot import ScrapingBot

    log.info("== Seed da plataforma consolidada ==")
    log.info(f"1) Cadastro mestre: {_registry()}")
    log.info(f"2) RPA de placa: {_nameplates()}")
    log.info(f"3) RPA de associação: {_associations()}")
    log.info(f"4) Histórico sintético: {_history()} leitura(s) ({HISTORY_HOURS} h)")
    log.info(f"5) RPA de scraping: {ScrapingBot().run()}")
    log.info(f"6) RPA de ocorrências: {EventBot().run()}")
    log.info(f"7) RPA de manutenção: {MaintenanceBot().run()}")
    log.info("== Seed concluído. Abra o painel em http://localhost:8501 ==")
