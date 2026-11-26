"""Entrega de notificações por múltiplos canais, com resultado por canal.

Canais:

* **outbox** (sempre ativo) — acrescenta a notificação em
  `data/outbox/notifications.jsonl`. É o canal "à prova de rede": a evidência
  do que foi avisado existe mesmo sem internet.
* **webhook** (se `NOTIFY_WEBHOOK_URL` estiver definido) — POST JSON com os
  campos `text` (aceito por Slack, Microsoft Teams via workflow, Discord e
  Mattermost) e `notification` (estruturado, para integrações próprias).

O status final combina os canais: todos ok → SENT; algum ok → PARTIAL;
nenhum → FAILED. Notificações FAILED/PARTIAL são retentadas pela RPA de
manutenção até 3 vezes (a contagem fica em `notifications.attempts`).
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from digitaltwin.config import settings

_ICON = {"CRITICO": "🔴", "ALERTA": "🟡", "INFO": "🔵"}


class OutboxChannel:
    name = "outbox"

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = Path(folder or settings.outbox_folder)

    def send(self, notification: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        record = {
            "sent_at": datetime.now(timezone.utc).isoformat(),
            **{k: notification.get(k) for k in
               ("event_type", "severity", "asset_tag", "title", "body", "dedupe_key")},
        }
        with (self.folder / "notifications.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


class WebhookChannel:
    name = "webhook"

    def __init__(self, url: str, timeout: int | None = None) -> None:
        self.url = url
        self.timeout = timeout or settings.notify_timeout

    def send(self, notification: dict[str, Any]) -> None:
        icon = _ICON.get(notification.get("severity", "INFO"), "🔵")
        body = {
            "text": f"{icon} *{notification['title']}*\n{notification['body']}",
            "notification": {k: notification.get(k) for k in
                             ("event_type", "severity", "asset_tag", "title", "body")},
        }
        response = requests.post(self.url, json=body, timeout=self.timeout)
        response.raise_for_status()


def default_channels() -> list[Any]:
    channels: list[Any] = [OutboxChannel()]
    if settings.notify_webhook_url.strip():
        channels.append(WebhookChannel(settings.notify_webhook_url.strip()))
    return channels


def dispatch(notification: dict[str, Any], channels: list[Any] | None = None
             ) -> tuple[str, dict[str, str], str | None]:
    """Entrega em todos os canais. Retorna (status, resultado por canal, erro)."""
    channels = channels if channels is not None else default_channels()
    results: dict[str, str] = {}
    errors: list[str] = []
    for channel in channels:
        try:
            channel.send(notification)
            results[channel.name] = "ok"
        except Exception as exc:
            results[channel.name] = "erro"
            errors.append(f"{channel.name}: {type(exc).__name__}: {exc}")

    delivered = sum(1 for value in results.values() if value == "ok")
    if delivered == len(channels):
        status = "SENT"
    elif delivered > 0:
        status = "PARTIAL"
    else:
        status = "FAILED"
    return status, results, ("; ".join(errors) or None)
