"""Esqueleto das RPAs de coleta: extrair → validar → bronze → normalizar → silver.

Cada bot de coleta implementa só duas coisas:

* `extract()` — de onde vêm os registros brutos (API, pasta, planilha…);
* `parse(record)` — como transformar um registro bruto em `AssetReadingRaw`.

O resto é comum: gravação idempotente da leitura bruta (`readings_raw`),
normalização para SI, validação/score de qualidade e gravação da leitura limpa
(`readings_clean`). Um registro inválido é descartado com log e conta como
falha — o lote continua (status PARTIAL).
"""

from abc import abstractmethod
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.ingestion.normalizer import normalize_payload
from digitaltwin.ingestion.validator import validate_and_score
from digitaltwin.models import AssetReadingClean, AssetReadingRaw, BotResult


class IngestionBot(AutomationBot):
    """Base das RPAs de coleta (sensor, legado, arquivo, planilha)."""

    source: str = "file"

    @abstractmethod
    def extract(self) -> Iterable[Any]:
        """Gera os registros brutos da fonte."""

    @abstractmethod
    def parse(self, record: Any, run_id: UUID) -> AssetReadingRaw:
        """Converte um registro bruto em leitura bronze validada."""

    def execute(self, run_id: UUID, log: Any) -> BotResult:
        result = BotResult()
        duplicated = 0
        for record in self.extract():
            result.records_in += 1
            try:
                raw = self.parse(record, run_id=run_id)
                if self._process_record(raw):
                    result.records_ok += 1
                else:
                    duplicated += 1
                    result.skipped += 1
            except Exception as exc:
                result.records_failed += 1
                result.last_error = f"{type(exc).__name__}: {exc}"
                log.warning(f"Registro descartado: {exc!r}")
        result.metadata = {"source": self.source, "duplicados": duplicated}
        return result

    def _process_record(self, raw: AssetReadingRaw) -> bool:
        """Bronze → normalização → validação → silver. False se já existia."""
        raw_id = self.repo.insert_raw(raw)
        if raw_id is None:
            return False

        scored = validate_and_score(normalize_payload(raw.payload))
        clean = AssetReadingClean(
            raw_id=raw_id,
            asset_id=self.repo.get_asset_id_by_tag(raw.asset_tag),
            asset_tag=raw.asset_tag,
            measured_at=scored["measured_at"] or raw.received_at,
            temperature_c=scored.get("temperature_c"),
            vibration_mm_s=scored.get("vibration_mm_s"),
            current_a=scored.get("current_a"),
            voltage_v=scored.get("voltage_v"),
            rpm=scored.get("rpm"),
            power_kw=scored.get("power_kw"),
            quality_score=scored["quality_score"],
            flags=scored.get("flags", {}),
        )
        self.repo.insert_clean(clean)
        return True
