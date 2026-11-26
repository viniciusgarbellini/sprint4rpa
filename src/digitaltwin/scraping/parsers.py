"""Parsers HTML → modelos validados (BeautifulSoup, sem rede).

Separar *baixar* de *interpretar* é o que torna o scraping testável: todas as
funções deste módulo recebem **texto HTML** e devolvem **objetos Pydantic**, e
por isso rodam nos testes sem depender da internet.

Cada parser é tolerante ao ruído típico de páginas reais — notas de rodapé
(`[3]`), espaço não separável (`&nbsp;`), travessões no lugar de valores
ausentes, unidades coladas ao número e quebras de linha dentro das células.
"""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from digitaltwin.models import (
    CatalogSpec,
    EfficiencyPoint,
    ThermalClass,
    TroubleshootingEntry,
)

# Parser HTML embutido na biblioteca padrão: zero dependência nativa a compilar,
# build do container mais leve e reprodutível.
_HTML_PARSER = "html.parser"

# Marcadores de "valor ausente" usados nas tabelas normativas.
_EMPTY_MARKERS = {"", "-", "–", "—", "―", "n/a", "na", "�"}


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, _HTML_PARSER)


def _clean(text: str) -> str:
    """Normaliza o texto de uma célula: remove notas, nbsp e espaços extras."""
    text = re.sub(r"\[\s*\d+\s*\]", " ", text)       # notas de rodapé [3]
    text = text.replace("\xa0", " ").replace("​", "")
    return re.sub(r"\s+", " ", text).strip()


def _cell_text(cell: Tag) -> str:
    """Texto de uma célula, descartando <sup> de referência antes de ler."""
    clone = BeautifulSoup(str(cell), _HTML_PARSER)
    for sup in clone.find_all("sup"):
        sup.decompose()
    return _clean(clone.get_text(" "))


def _is_empty(value: str) -> bool:
    return value.strip().lower() in _EMPTY_MARKERS


def _to_float(value: str) -> float | None:
    """Extrai o primeiro número de um texto ('155 °C' → 155.0, '—' → None).

    O marcador de tolerância ('±', '+/-') é removido antes da busca para não
    ser lido como sinal negativo: '+/- 10 %' vale 10, não -10.
    """
    if _is_empty(value):
        return None
    normalized = value.replace("±", "").replace("+/-", "").replace(" ", "")
    match = re.search(r"-?\d+(?:[.,]\d+)?", normalized)
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def _to_int(value: str) -> int | None:
    number = _to_float(value)
    return int(number) if number is not None else None


def _rows(table: Tag) -> list[list[Tag]]:
    """Linhas da tabela como listas de células (th/td), na ordem do documento."""
    return [
        cells
        for row in table.find_all("tr")
        if (cells := row.find_all(["th", "td"]))
    ]


def _wikitables(html: str) -> list[Tag]:
    soup = _soup(html)
    return [t for t in soup.find_all("table") if "wikitable" in (t.get("class") or [])]


def _pick_table(html: str, required: list[str]) -> Tag:
    """Escolhe a wikitable cujo cabeçalho contém todos os termos exigidos.

    Selecionar por *conteúdo do cabeçalho* (e não por posição) mantém o parser
    funcionando quando a página ganha ou perde tabelas ao redor.
    """
    tables = _wikitables(html)
    if not tables:
        raise ValueError("Nenhuma tabela 'wikitable' encontrada na página")

    for table in tables:
        header = " ".join(_cell_text(c) for c in table.find_all("th")[:20]).lower()
        if all(term.lower() in header for term in required):
            return table

    raise ValueError(f"Nenhuma tabela com o cabeçalho esperado {required!r}")


# =============================================================================
# Fonte 1 — Classes térmicas de isolamento (IEC 60085)
#           → limite de tolerância de temperatura do motor
# =============================================================================
def parse_thermal_classes(html: str, source_url: str) -> list[ThermalClass]:
    """Extrai as classes térmicas e seu limite máximo de ponto quente (°C)."""
    table = _pick_table(html, ["thermal class", "hot spot"])
    rows = _rows(table)
    if not rows:
        return []

    header = [_cell_text(c).lower() for c in rows[0]]

    def column(*terms: str) -> int | None:
        for index, name in enumerate(header):
            if all(term in name for term in terms):
                return index
        return None

    col_iec = column("thermal class") or 0
    col_old = column("old", "thermal class")
    col_nema_letter = column("letter class")
    col_max = column("hot spot")
    if col_max is None:
        raise ValueError("Coluna de temperatura máxima não encontrada")

    classes: list[ThermalClass] = []
    for cells in rows[1:]:
        values = [_cell_text(c) for c in cells]
        if len(values) <= col_max:
            continue  # linha malformada (ex.: subcabeçalho) — descartada

        max_c = _to_float(values[col_max])
        iec_class = values[col_iec] if col_iec < len(values) else ""
        if max_c is None or _is_empty(iec_class):
            continue

        def optional(index: int | None) -> str | None:
            if index is None or index >= len(values) or _is_empty(values[index]):
                return None
            return values[index]

        classes.append(
            ThermalClass(
                iec_class=iec_class,
                old_iec_class=optional(col_old),
                nema_letter=optional(col_nema_letter),
                max_hotspot_c=max_c,
                typical_materials=(values[-1] or None) if values else None,
            )
        )
    return classes


# =============================================================================
# Fonte 2 — Curva de rendimento nominal mínimo (IEC 60034-30, nível IE3)
# =============================================================================
def parse_efficiency_curve(html: str, source_url: str) -> list[EfficiencyPoint]:
    """Extrai a matriz potência × (polos, frequência) → rendimento mínimo (%).

    A tabela tem cabeçalho em dois níveis: a primeira linha declara os polos
    (com `colspan`) e a segunda, as frequências. O parser reconstrói a ordem
    real das colunas a partir do `colspan`, em vez de assumir posições fixas.
    """
    table = _pick_table(html, ["kw", "pole"])
    rows = _rows(table)
    if len(rows) < 3:
        return []

    # Nível 1 do cabeçalho: quantos polos cada bloco de colunas representa.
    poles_sequence: list[int] = []
    for cell in rows[0]:
        text = _cell_text(cell)
        poles = _to_int(text) if "pole" in text.lower() else None
        if poles is None:
            continue  # a célula 'kW' tem rowspan e não descreve polos
        poles_sequence.extend([poles] * int(cell.get("colspan", 1)))

    # Nível 2 do cabeçalho: a frequência de cada coluna do bloco.
    freq_sequence = [_to_int(_cell_text(c)) for c in rows[1]]

    if not poles_sequence or len(freq_sequence) != len(poles_sequence):
        raise ValueError("Cabeçalho de dois níveis inesperado na tabela de eficiência")

    points: list[EfficiencyPoint] = []
    for cells in rows[2:]:
        values = [_cell_text(c) for c in cells]
        power_kw = _to_float(values[0]) if values else None
        if power_kw is None or power_kw <= 0:
            continue

        for offset, raw in enumerate(values[1:]):
            if offset >= len(poles_sequence):
                break
            efficiency = _to_float(raw)
            frequency = freq_sequence[offset]
            if efficiency is None or frequency is None:
                continue  # célula com travessão: não há mínimo definido
            points.append(
                EfficiencyPoint(
                    power_kw=power_kw,
                    poles=poles_sequence[offset],
                    frequency_hz=frequency,
                    efficiency_pct=efficiency,
                )
            )
    return points


# =============================================================================
# Fonte 3 — Portal do fabricante: catálogo (índice → fichas técnicas)
# =============================================================================
def parse_catalog_index(html: str, base_url: str) -> list[str]:
    """Descobre as URLs das fichas técnicas a partir da página de catálogo.

    É este passo que caracteriza a **navegação** do robô: ele não recebe a lista
    de páginas pronta — descobre os links no índice e só então visita cada um.
    """
    soup = _soup(html)
    urls: list[str] = []
    for anchor in soup.select("table.catalogo a[href]"):
        href = anchor["href"]
        absolute = urljoin(base_url, href)
        if absolute not in urls:
            urls.append(absolute)
    return urls


def _spec_table(soup: BeautifulSoup, bloco: str) -> dict[str, str]:
    """Converte uma tabela rótulo→valor da ficha técnica em dicionário."""
    table = soup.find("table", attrs={"data-bloco": bloco})
    if table is None:
        return {}
    data: dict[str, str] = {}
    for row in table.find_all("tr"):
        label = row.find("th")
        value = row.find("td")
        if label is not None and value is not None:
            data[_cell_text(label).lower()] = _cell_text(value)
    return data


def parse_catalog_model(html: str, source_url: str) -> CatalogSpec:
    """Extrai a ficha técnica de um modelo (dados nominais + limites)."""
    soup = _soup(html)
    nominais = _spec_table(soup, "nominais")
    limites = _spec_table(soup, "limites")

    if not nominais:
        raise ValueError(f"Ficha sem tabela de dados nominais: {source_url}")

    def text(source: dict[str, str], key: str) -> str | None:
        value = source.get(key)
        return None if value is None or _is_empty(value) else value

    def number(source: dict[str, str], key: str) -> float | None:
        value = source.get(key)
        return None if value is None else _to_float(value)

    def integer(source: dict[str, str], key: str) -> int | None:
        value = number(source, key)
        return int(value) if value is not None else None

    model = text(nominais, "modelo")
    manufacturer = text(nominais, "fabricante")
    if not model or not manufacturer:
        raise ValueError(f"Ficha sem modelo/fabricante identificáveis: {source_url}")

    return CatalogSpec(
        model=model,
        manufacturer=manufacturer,
        product_line=text(nominais, "linha"),
        rated_power_kw=number(nominais, "potencia nominal"),
        rated_voltage_v=number(nominais, "tensao nominal"),
        rated_current_a=number(nominais, "corrente nominal"),
        rated_rpm=integer(nominais, "rotacao nominal"),
        poles=integer(nominais, "numero de polos"),
        frequency_hz=integer(nominais, "frequencia"),
        insulation_class=text(nominais, "classe de isolamento"),
        ip_rating=text(nominais, "grau de protecao"),
        service_factor=number(nominais, "fator de servico"),
        efficiency_pct=number(nominais, "rendimento nominal"),
        ie_class=text(nominais, "classe de rendimento"),
        temp_alarm_c=number(limites, "temperatura de alarme"),
        temp_trip_c=number(limites, "temperatura de desligamento"),
        vibration_alert_mm_s=number(limites, "vibracao - limite de alerta"),
        vibration_critical_mm_s=number(limites, "vibracao - limite critico"),
        voltage_tolerance_pct=number(limites, "tolerancia de tensao"),
        overload_pct=number(limites, "sobrecarga admissivel"),
        vibration_criteria=text(limites, "criterio de vibracao"),
        source_url=source_url,
    )


# =============================================================================
# Fonte 4 — Portal do fabricante: guia de troubleshooting
# =============================================================================
def _split_list(value: str) -> list[str]:
    """Quebra 'a; b; c' em uma lista limpa (o portal separa por ponto e vírgula)."""
    return [part.strip() for part in value.split(";") if part.strip()]


def parse_troubleshooting(html: str, source_url: str) -> list[TroubleshootingEntry]:
    """Extrai o guia sintoma → causas prováveis → ações iniciais recomendadas."""
    soup = _soup(html)
    table = soup.find("table", class_="troubleshooting")
    if table is None:
        raise ValueError(f"Guia de troubleshooting não encontrado em {source_url}")

    entries: list[TroubleshootingEntry] = []
    for row in table.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 4:
            continue  # linha de cabeçalho
        values = [_cell_text(c) for c in cells]
        entries.append(
            TroubleshootingEntry(
                code=values[0].upper().replace(" ", "_"),
                symptom=values[1],
                probable_causes=_split_list(values[2]),
                recommended_actions=_split_list(values[3]),
                priority=values[4] if len(values) > 4 and not _is_empty(values[4]) else None,
                target_hours=_to_int(values[5]) if len(values) > 5 else None,
            )
        )
    return entries
