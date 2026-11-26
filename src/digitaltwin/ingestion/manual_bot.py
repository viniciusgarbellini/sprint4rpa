"""ManualBot — RPA de leitura das planilhas de ronda preenchidas pelo operador.

Lê todos os `.xlsx` de `data/manual/`. A planilha é "viva" (o operador continua
preenchendo), então NÃO é arquivada: a idempotência por arquivo/aba/linha em
`readings_raw` impede que as linhas já lidas sejam duplicadas.
"""

from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import openpyxl

from digitaltwin.config import settings
from digitaltwin.ingestion.base import IngestionBot
from digitaltwin.models import AssetReadingRaw


class ManualBot(IngestionBot):
    name = "manual_bot"
    source = "manual"

    def __init__(self, manual_dir: Path | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.manual_dir = manual_dir or settings.manual_folder

    def extract(self) -> Iterable[dict[str, Any]]:
        self.manual_dir.mkdir(parents=True, exist_ok=True)
        for path in sorted(self.manual_dir.glob("*.xlsx")):
            workbook = openpyxl.load_workbook(path, data_only=True, read_only=True)
            try:
                for sheet in workbook.worksheets:
                    rows = sheet.iter_rows(values_only=True)
                    header = next(rows, None)
                    if not header:
                        continue
                    columns = [str(c).strip().lower() if c else "" for c in header]
                    for line_no, row in enumerate(rows, start=2):
                        if all(value in (None, "") for value in row):
                            continue
                        record = dict(zip(columns, row))
                        record.update(_file=path.name, _sheet=sheet.title, _line=line_no)
                        yield record
            finally:
                workbook.close()

    def parse(self, record: dict[str, Any], run_id: UUID) -> AssetReadingRaw:
        raw_tag = record.get("asset_tag")
        tag = raw_tag.strip().upper() if isinstance(raw_tag, str) else ""
        if not tag:
            raise ValueError("asset_tag ausente na linha da planilha")
        payload: dict[str, Any] = {}
        for key, value in record.items():
            if key.startswith("_") or value in (None, ""):
                continue
            payload[key] = value.isoformat() if isinstance(value, datetime) else value
        return AssetReadingRaw(
            asset_tag=tag,
            source=self.source,
            source_id=f"{record['_file']}:{record['_sheet']}:L{record['_line']}",
            payload=payload,
            received_at=datetime.now(timezone.utc),
            run_id=run_id,
        )
