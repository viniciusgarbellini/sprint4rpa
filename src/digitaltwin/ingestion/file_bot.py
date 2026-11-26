"""FileBot — RPA clássico de "pasta de drop" (remessas CSV do PCM).

1. varre `data/drop/`; 2. lê cada CSV; 3. processa as linhas; 4. arquiva o
arquivo com carimbo de data/hora em `data/archive/`; 5. em erro de leitura,
arquiva como `.failed` com o motivo ao lado.
"""

import csv
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from digitaltwin.config import settings
from digitaltwin.ingestion.base import IngestionBot
from digitaltwin.models import AssetReadingRaw


class FileBot(IngestionBot):
    name = "file_bot"
    source = "file"

    def __init__(self, drop_dir: Path | None = None, archive_dir: Path | None = None,
                 **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.drop_dir = drop_dir or settings.drop_folder
        self.archive_dir = archive_dir or settings.archive_folder

    def extract(self) -> Iterable[dict[str, Any]]:
        self.drop_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        for path in sorted(self.drop_dir.glob("*.csv")):
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as handle:
                    rows = list(csv.DictReader(handle))
            except Exception as exc:
                self._archive(path, success=False, reason=str(exc))
                yield {"_skip": True, "_error": f"{path.name} ilegível: {exc}"}
                continue
            for line_no, row in enumerate(rows, start=2):  # linha 1 = cabeçalho
                row["_file"] = path.name
                row["_line"] = line_no
                yield row
            self._archive(path, success=True)

    def parse(self, record: dict[str, Any], run_id: UUID) -> AssetReadingRaw:
        if record.get("_skip"):
            raise ValueError(record["_error"])
        tag = str(record.get("asset_tag") or record.get("tag") or "").strip().upper()
        if not tag:
            raise ValueError("asset_tag ausente na linha do CSV")
        payload = {k: v for k, v in record.items() if not k.startswith("_") and v != ""}
        return AssetReadingRaw(
            asset_tag=tag,
            source=self.source,
            source_id=f"{record['_file']}:L{record['_line']}",
            payload=payload,
            received_at=datetime.now(timezone.utc),
            run_id=run_id,
        )

    def _archive(self, path: Path, success: bool, reason: str = "") -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        suffix = "" if success else ".failed"
        target = self.archive_dir / f"{path.stem}.{stamp}{suffix}{path.suffix}"
        try:
            path.rename(target)
        except OSError:  # Windows com arquivo travado: copia e remove
            target.write_bytes(path.read_bytes())
            path.unlink(missing_ok=True)
        if not success and reason:
            target.with_suffix(target.suffix + ".reason.txt").write_text(reason, encoding="utf-8")
