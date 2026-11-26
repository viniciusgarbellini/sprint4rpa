"""ApiBot — RPA de integração com o sistema legado de manutenção (REST).

Duas tarefas por execução:

1. **Sincroniza o cadastro** (`GET /assets`) — o legado é a fonte oficial dos
   dados mestres; cada mudança real vira uma versão SCD tipo 2.
2. **Puxa leituras incrementais** (`GET /assets/{tag}/readings?since=`).

Evolução da Sprint 4 — *watermark* persistente: na Sprint 1 o "desde quando"
de cada ativo vivia só na memória do processo; se o container reiniciasse, o
bot voltava a pedir tudo desde 1970. Agora o ponto de partida é lido do próprio
banco (última leitura desta fonte para o ativo), então a coleta é retomável.
"""

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from digitaltwin.config import settings
from digitaltwin.db import get_connection
from digitaltwin.ingestion.base import IngestionBot
from digitaltwin.models import Asset, AssetReadingRaw

_EPOCH = "1970-01-01T00:00:00+00:00"


class ApiBot(IngestionBot):
    name = "api_bot"
    source = "legacy_api"

    def __init__(self, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.base_url = (base_url or settings.legacy_api_url).rstrip("/")
        self.registry_synced = 0

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, min=1, max=5),
        retry=retry_if_exception_type(requests.RequestException),
        reraise=True,
    )
    def _get(self, path: str, **params: Any) -> Any:
        response = requests.get(f"{self.base_url}{path}", params=params, timeout=10)
        response.raise_for_status()
        return response.json()

    def _watermark(self, tag: str) -> str:
        """Última leitura já recebida do legado para o ativo (retomada segura)."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT MAX(c.measured_at) FROM readings_clean c "
                "JOIN readings_raw r ON r.id = c.raw_id "
                "WHERE r.source = 'legacy_api' AND c.asset_tag = %s",
                (tag,),
            )
            value = cur.fetchone()[0]
        return value.isoformat() if value else _EPOCH

    def extract(self) -> Iterable[dict[str, Any]]:
        assets_payload = self._get("/assets")
        for item in assets_payload:
            try:
                self.repo.upsert_asset(Asset(**item), changed_by=self.name,
                                       reason="sync_legacy")
                self.registry_synced += 1
            except Exception as exc:
                yield {"_skip": True, "_error": f"cadastro inválido: {exc!r}"}

        for item in assets_payload:
            tag = item.get("tag")
            if not tag:
                continue
            for reading in self._get(f"/assets/{tag}/readings", since=self._watermark(tag)):
                reading["_tag"] = tag
                yield reading

    def parse(self, record: dict[str, Any], run_id: UUID) -> AssetReadingRaw:
        if record.get("_skip"):
            raise ValueError(record.get("_error", "registro ignorado"))
        tag = record.pop("_tag", None) or record.get("asset_tag")
        if not tag:
            raise ValueError("asset_tag ausente no payload da API")
        message_id = record.get("id") or record.get("message_id")
        if not message_id:
            raise ValueError("id ausente — sem chave de idempotência")
        return AssetReadingRaw(
            asset_tag=str(tag).upper(),
            source=self.source,
            source_id=f"{tag}:{message_id}",
            payload=record,
            received_at=datetime.now(timezone.utc),
            run_id=run_id,
        )
