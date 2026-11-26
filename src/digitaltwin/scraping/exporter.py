"""Exportação dos dados coletados para arquivos estruturados (JSON + CSV).

O enunciado pede, como entregável do Pilar 1, "o arquivo estruturado gerado
(JSON, CSV ou tabelas) como evidência da coleta". Este módulo produz os dois
formatos em `data/external/`:

* **JSON** — fiel ao modelo (listas aninhadas de causas/ações preservadas);
* **CSV**  — pronto para abrir em planilha durante a avaliação;
* **`coleta_manifest.json`** — resumo da execução: quantos registros por fonte,
  em que modo (live/offline), de qual URL e quando. É a evidência de auditoria.

Os arquivos são regravados a cada execução (o estado autoritativo é o banco);
o manifesto guarda o `run_id` que os liga às linhas de `execution_logs`.
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from digitaltwin.config import settings
from digitaltwin.logger import get_logger
from digitaltwin.models import ScrapeResult

log = get_logger("exporter")

MANIFEST_NAME = "coleta_manifest.json"


def _output_dir() -> Path:
    path = Path(settings.external_folder)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _flatten(value: Any) -> Any:
    """Achata listas para o CSV (o JSON preserva a estrutura original)."""
    if isinstance(value, (list, tuple)):
        return "; ".join(str(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return value


def write_json(name: str, payload: Any) -> Path:
    """Grava um arquivo JSON legível (UTF-8, indentado)."""
    path = _output_dir() / f"{name}.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return path


def write_csv(name: str, rows: list[dict[str, Any]]) -> Path | None:
    """Grava um CSV com o union das chaves encontradas (None se não houver dados)."""
    if not rows:
        log.warning(f"Sem registros para exportar em CSV: {name}")
        return None

    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)

    path = _output_dir() / f"{name}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: _flatten(row.get(col)) for col in columns})
    return path


def export_result(result: ScrapeResult) -> list[Path]:
    """Exporta uma fonte coletada em JSON + CSV. Retorna os caminhos gerados."""
    paths: list[Path] = []
    envelope = {
        "source": result.source,
        "category": result.category,
        "source_url": result.source_url,
        "mode": result.mode.value,
        "fetched_at": result.fetched_at.isoformat(),
        "count": result.count,
        "records": result.records,
    }
    paths.append(write_json(result.source, envelope))

    csv_path = write_csv(result.source, result.records)
    if csv_path is not None:
        paths.append(csv_path)

    log.info(f"Exportado {result.source}: {result.count} registro(s) → "
             f"{', '.join(p.name for p in paths)}")
    return paths


def write_manifest(run_id: str, results: list[ScrapeResult]) -> Path:
    """Grava o manifesto da execução — evidência auditável da coleta."""
    manifest = {
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_records": sum(r.count for r in results),
        "sources": [
            {
                "source": r.source,
                "category": r.category,
                "source_url": r.source_url,
                "mode": r.mode.value,
                "fetched_at": r.fetched_at.isoformat(),
                "records": r.count,
                "files": [f"{r.source}.json", f"{r.source}.csv"],
            }
            for r in results
        ],
    }
    path = _output_dir() / MANIFEST_NAME
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    log.info(f"Manifesto da coleta gravado: {path}")
    return path
