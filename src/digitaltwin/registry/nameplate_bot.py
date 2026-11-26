"""RPA de placa — automatiza: imagem da placa → cadastro do ativo.

Varre a pasta de drop por imagens (.png/.jpg), executa o pipeline de extração,
preenche/atualiza o cadastro, registra a proveniência (`asset_nameplates`) e
arquiva a imagem processada. Uma placa ilegível é descartada com log e não
interrompe o lote.
"""

import shutil
from pathlib import Path
from typing import Any
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.config import settings
from digitaltwin.models import BotResult
from digitaltwin.registry.nameplate_extractor import extract_nameplate

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


class NameplateBot(AutomationBot):
    """Bot RPA que transforma imagens de placa em cadastro de ativo."""

    name = "nameplate_bot"

    def __init__(self, repo: Any = None) -> None:
        super().__init__(repo)
        self.drop = Path(settings.nameplate_drop_folder)
        self.archive = Path(settings.nameplate_archive_folder)

    def _images(self) -> list[Path]:
        if not self.drop.exists():
            return []
        return sorted(p for p in self.drop.iterdir()
                      if p.is_file() and p.suffix.lower() in _IMAGE_SUFFIXES)

    def execute(self, run_id: UUID, log: Any) -> BotResult:
        images = self._images()
        result = BotResult(records_in=len(images))
        created = updated = 0

        for image in images:
            try:
                data, ocr_text = extract_nameplate(str(image))
                asset_id, was_created = self.repo.upsert_asset_from_nameplate(data)
                self.repo.insert_nameplate_record(
                    asset_id=asset_id, np=data, source_image=image.name,
                    ocr_text=ocr_text, extracted_by=self.name,
                )
                created += int(was_created)
                updated += int(not was_created)
                result.records_ok += 1
                self.archive.mkdir(parents=True, exist_ok=True)
                shutil.move(str(image), str(self.archive / image.name))
                log.info(f"Placa OK: {image.name} → TAG={data.tag} "
                         f"({'novo' if was_created else 'atualizado'}, "
                         f"conf={data.ocr_confidence})")
            except Exception as exc:
                result.records_failed += 1
                result.last_error = f"{type(exc).__name__}: {exc}"
                log.warning(f"Placa descartada {image.name}: {result.last_error}")

        result.metadata = {"created": created, "updated": updated}
        return result
