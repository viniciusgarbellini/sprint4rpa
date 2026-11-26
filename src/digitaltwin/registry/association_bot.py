"""RPA de associação — vincula automaticamente Ativo ↔ TAG ↔ Localização.

Fonte: CSV de layout da planta (exportado da engenharia) com as colunas
`tag, plant_code, plant_name, area_code, area_name`. A cada execução:

1. garante (upsert) as plantas e áreas declaradas;
2. vincula cada TAG à sua planta/área (idempotente — só grava se mudou);
3. registra TAGs ainda sem cadastro como pendências (NO_ASSET).
"""

import csv
from pathlib import Path
from typing import Any
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.config import settings
from digitaltwin.models import Area, AssetAssociation, BotResult, Plant


class AssociationBot(AutomationBot):
    """Bot RPA que mantém a associação Ativo-TAG-Localização em dia."""

    name = "association_bot"

    def __init__(self, repo: Any = None) -> None:
        super().__init__(repo)
        self.source = Path(settings.association_source)

    def _rows(self) -> list[dict[str, str]]:
        if not self.source.exists():
            return []
        with self.source.open(encoding="utf-8-sig", newline="") as handle:
            return [{(k or "").strip(): (v or "").strip() for k, v in row.items()}
                    for row in csv.DictReader(handle)]

    def execute(self, run_id: UUID, log: Any) -> BotResult:
        rows = self._rows()
        result = BotResult(records_in=len(rows))
        counters = {"linked": 0, "unchanged": 0, "pending": 0}

        for row in rows:
            try:
                assoc = AssetAssociation(
                    tag=row["tag"], plant_code=row["plant_code"],
                    area_code=row["area_code"], plant_name=row.get("plant_name"),
                    area_name=row.get("area_name"),
                )
                self.repo.upsert_plant(
                    Plant(code=assoc.plant_code, name=assoc.plant_name or assoc.plant_code))
                self.repo.upsert_area(
                    Area(plant_code=assoc.plant_code, code=assoc.area_code,
                         name=assoc.area_name or assoc.area_code))
                outcome = self.repo.associate_location(assoc)
                key = {"LINKED": "linked", "UNCHANGED": "unchanged"}.get(outcome, "pending")
                counters[key] += 1
                if key == "pending":
                    log.warning(f"TAG sem cadastro (vínculo pendente): {assoc.tag}")
                result.records_ok += 1
            except Exception as exc:
                result.records_failed += 1
                result.last_error = f"{type(exc).__name__}: {exc}"
                log.warning(f"Linha de layout descartada {row!r}: {result.last_error}")

        result.metadata = counters
        return result
