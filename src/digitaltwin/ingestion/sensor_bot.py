"""SensorBot — RPA de coleta dos sensores IoT (simulador HTTP com buffer).

O simulador (`services/sensor_simulator`) expõe a semântica de um broker:

* `GET  /readings` → mensagens ainda não confirmadas;
* `POST /ack`      → o consumidor confirma o que processou (at-least-once).

Se o bot cair entre ler e confirmar, as mensagens são relidas no ciclo seguinte
— e a idempotência de `readings_raw (source, source_id)` impede duplicidade.
"""

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from digitaltwin.config import settings
from digitaltwin.ingestion.base import IngestionBot
from digitaltwin.models import AssetReadingRaw


class SensorBot(IngestionBot):
    name = "sensor_bot"
    source = "sensor_iot"

    def __init__(self, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.base_url = (base_url or settings.sensor_api_url).rstrip("/")

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, min=1, max=5),
        retry=retry_if_exception_type(requests.RequestException),
        reraise=True,
    )
    def _get(self, path: str) -> Any:
        response = requests.get(f"{self.base_url}{path}", timeout=10)
        response.raise_for_status()
        return response.json()

    def extract(self) -> Iterable[dict[str, Any]]:
        consumed: list[str] = []
        for message in self._get("/readings"):
            yield message
            if message.get("id"):
                consumed.append(str(message["id"]))

        # ACK ao final do lote. Se falhar, as mensagens voltam no próximo ciclo
        # e a idempotência da camada bronze descarta as repetidas.
        if consumed:
            try:
                requests.post(f"{self.base_url}/ack", json={"ids": consumed},
                              timeout=10).raise_for_status()
            except requests.RequestException:
                pass

    def parse(self, record: dict[str, Any], run_id: UUID) -> AssetReadingRaw:
        tag = str(record.get("asset_tag") or "").upper()
        if not tag:
            raise ValueError("asset_tag ausente na mensagem do sensor")
        message_id = record.get("id")
        if not message_id:
            raise ValueError("id da mensagem ausente — sem chave de idempotência")
        return AssetReadingRaw(
            asset_tag=tag,
            source=self.source,
            source_id=f"sensor:{message_id}",
            payload=record,
            received_at=datetime.now(timezone.utc),
            run_id=run_id,
        )
