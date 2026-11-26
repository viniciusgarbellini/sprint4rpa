"""Cliente HTTP do robô de scraping — navegação resiliente e reprodutível.

Responsabilidades (separadas dos parsers de propósito: aqui só entra rede):

* **Retry com backoff** para erros transitórios de rede/servidor (Tenacity).
* **Cortesia**: `User-Agent` identificável e intervalo mínimo entre requisições
  ao mesmo host — o robô não martela a fonte.
* **Snapshot local (fixture)**: toda coleta ao vivo bem-sucedida grava uma cópia
  do HTML em `data/fixtures/`. Isso dá dois ganhos importantes:
  1. **evidência** do que foi efetivamente lido na execução;
  2. **reprodutibilidade** — se a rede cair ou a página mudar, o robô continua
     executando a partir do snapshot em vez de quebrar.

Modos (`SCRAPING_MODE`):
    live    → exige a web ao vivo; falha explicitamente se indisponível.
    offline → usa apenas os snapshots locais (execução 100% determinística).
    auto    → tenta ao vivo e cai para o snapshot se a rede falhar (padrão).
"""

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from digitaltwin.config import settings
from digitaltwin.logger import get_logger
from digitaltwin.models import ScrapingMode

log = get_logger("http_client")

_last_request_at: float = 0.0


class ScrapingError(RuntimeError):
    """Falha irrecuperável na coleta de uma página (sem rede e sem snapshot)."""


@dataclass(frozen=True)
class FetchResult:
    """Uma página baixada, com a proveniência de como ela foi obtida."""

    url: str
    html: str
    mode: ScrapingMode
    fetched_at: datetime
    fixture_path: Path | None = None


def _fixture_path(fixture: str) -> Path:
    return Path(settings.fixtures_folder) / f"{fixture}.html"


def _throttle() -> None:
    """Garante o intervalo mínimo configurado entre duas requisições."""
    global _last_request_at
    elapsed = time.monotonic() - _last_request_at
    remaining = settings.scraping_delay - elapsed
    if remaining > 0:
        time.sleep(remaining)
    _last_request_at = time.monotonic()


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    retry=retry_if_exception_type(requests.RequestException),
    reraise=True,
)
def _get_live(url: str) -> str:
    """GET com retry exponencial. Levanta requests.RequestException se falhar."""
    _throttle()
    response = requests.get(
        url,
        timeout=settings.scraping_timeout,
        headers={
            "User-Agent": settings.scraping_user_agent,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        },
    )
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    return response.text


def _save_fixture(fixture: str, html: str) -> Path | None:
    """Grava o snapshot da página (evidência + fallback offline)."""
    try:
        path = _fixture_path(fixture)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        return path
    except OSError as exc:
        # Não conseguir gravar o snapshot não pode derrubar a coleta.
        log.warning(f"Não foi possível gravar o snapshot {fixture}: {exc}")
        return None


def _load_fixture(fixture: str) -> str:
    path = _fixture_path(fixture)
    if not path.exists():
        raise ScrapingError(
            f"Snapshot ausente para {fixture!r} em {path}. "
            "Rode ao menos uma coleta com SCRAPING_MODE=live/auto e rede."
        )
    return path.read_text(encoding="utf-8")


def fetch(url: str, fixture: str) -> FetchResult:
    """Baixa uma página respeitando o modo configurado.

    Nunca levanta exceção de rede para o chamador em modo `auto`: se a web
    falhar e existir snapshot, a coleta segue em modo offline (registrado no
    log e na proveniência gravada no banco).
    """
    now = datetime.now(timezone.utc)
    mode = settings.scraping_mode.lower().strip()

    if mode == "offline":
        log.info(f"[offline] Lendo snapshot local de {url}")
        return FetchResult(url, _load_fixture(fixture), ScrapingMode.OFFLINE, now,
                           _fixture_path(fixture))

    try:
        html = _get_live(url)
        saved = _save_fixture(fixture, html)
        log.info(f"[live] {url} → {len(html)} bytes")
        return FetchResult(url, html, ScrapingMode.LIVE, now, saved)
    except requests.RequestException as exc:
        if mode == "live":
            raise ScrapingError(
                f"Coleta ao vivo obrigatória falhou para {url}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        log.warning(
            f"Rede indisponível para {url} ({type(exc).__name__}: {exc}). "
            "Caindo para o snapshot local."
        )
        return FetchResult(url, _load_fixture(fixture), ScrapingMode.OFFLINE, now,
                           _fixture_path(fixture))
