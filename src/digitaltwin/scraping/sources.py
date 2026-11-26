"""Registro declarativo das fontes externas do robô de scraping.

Manter as fontes em um único lugar (nome, URL, categoria, parser e snapshot)
torna o robô extensível: incluir uma nova fonte é acrescentar uma entrada aqui
e uma função de parsing — nenhum `if` novo dentro do bot.

As três fontes cobrem exatamente os exemplos do enunciado:

| Fonte                       | Tipo                 | O que enriquece                     |
|-----------------------------|----------------------|-------------------------------------|
| `iec60085_thermal_classes`  | tabela normativa     | limites de tolerância de temperatura|
| `iec60034_efficiency`       | tabela normativa     | curva de eficiência nominal         |
| `portal_fabricante`         | portal do fabricante | limites operacionais + troubleshooting |
"""

from dataclasses import dataclass
from enum import StrEnum

from digitaltwin.config import settings


class Category(StrEnum):
    """Categoria do dado externo — define em qual tabela ele é persistido."""

    THERMAL_CLASS = "THERMAL_CLASS"
    EFFICIENCY = "EFFICIENCY"
    CATALOG = "CATALOG"
    TROUBLESHOOTING = "TROUBLESHOOTING"


@dataclass(frozen=True)
class Source:
    """Uma fonte web a ser coletada pelo robô."""

    name: str
    category: Category
    url: str
    fixture: str          # nome do snapshot em data/fixtures/<fixture>.html
    description: str


# Fontes públicas (web aberta) --------------------------------------------------
THERMAL_SOURCE = Source(
    name="iec60085_thermal_classes",
    category=Category.THERMAL_CLASS,
    url="https://en.wikipedia.org/wiki/Insulation_system",
    fixture="iec60085_thermal_classes",
    description=(
        "Tabela de classes térmicas de isolamento (IEC 60085) com a máxima "
        "temperatura de ponto quente admissível por classe."
    ),
)

EFFICIENCY_SOURCE = Source(
    name="iec60034_efficiency",
    category=Category.EFFICIENCY,
    url="https://en.wikipedia.org/wiki/Premium_efficiency",
    fixture="iec60034_efficiency",
    description=(
        "Curva de rendimento nominal mínimo IE3 (IEC 60034-30) por potência, "
        "número de polos e frequência."
    ),
)


# Portal do fabricante (servido pelo serviço `portal` do compose) ---------------
def catalog_index_source() -> Source:
    """Página de catálogo — ponto de partida da navegação do robô."""
    return Source(
        name="portal_catalogo",
        category=Category.CATALOG,
        url=f"{settings.portal_base_url.rstrip('/')}/index.html",
        fixture="portal_catalogo",
        description="Índice do catálogo técnico; contém os links das fichas.",
    )


def troubleshooting_source() -> Source:
    """Guia de troubleshooting — base do apoio inicial à decisão."""
    return Source(
        name="portal_troubleshooting",
        category=Category.TROUBLESHOOTING,
        url=f"{settings.portal_base_url.rstrip('/')}/suporte/troubleshooting.html",
        fixture="portal_troubleshooting",
        description="Guia sintoma → causas prováveis → ações iniciais.",
    )


def model_fixture_name(url: str) -> str:
    """Nome do snapshot de uma ficha técnica, derivado do último trecho da URL."""
    slug = url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
    return f"portal_modelo_{slug}"


def all_sources() -> list[Source]:
    """Fontes de entrada do robô (as fichas são descobertas navegando o índice)."""
    return [
        THERMAL_SOURCE,
        EFFICIENCY_SOURCE,
        catalog_index_source(),
        troubleshooting_source(),
    ]
