"""Configuração comum dos testes.

Todos os testes rodam **sem banco e sem rede**: os parsers recebem HTML já
gravado (os snapshots de `data/fixtures/` e as páginas do portal em
`portal/site/`), e o motor de regras, o baseline e o recomendador são funções
puras sobre modelos Pydantic.
"""

from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = PROJECT_ROOT / "data" / "fixtures"
PORTAL_DIR = PROJECT_ROOT / "portal" / "site"


def _read(path: Path) -> str:
    if not path.exists():
        pytest.skip(f"Snapshot ausente: {path}")
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def thermal_html() -> str:
    """Snapshot da página de classes térmicas de isolamento (IEC 60085)."""
    return _read(FIXTURES_DIR / "iec60085_thermal_classes.html")


@pytest.fixture(scope="session")
def efficiency_html() -> str:
    """Snapshot da página da curva de rendimento IE3 (IEC 60034-30)."""
    return _read(FIXTURES_DIR / "iec60034_efficiency.html")


@pytest.fixture(scope="session")
def catalog_index_html() -> str:
    return _read(PORTAL_DIR / "index.html")


@pytest.fixture(scope="session")
def catalog_model_html() -> str:
    return _read(PORTAL_DIR / "modelos" / "simotics-gp.html")


@pytest.fixture(scope="session")
def troubleshooting_html() -> str:
    return _read(PORTAL_DIR / "suporte" / "troubleshooting.html")
