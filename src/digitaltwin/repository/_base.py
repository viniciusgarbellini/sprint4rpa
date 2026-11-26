"""Utilitários comuns da camada de dados."""

from typing import Any


def rows_as_dicts(cur) -> list[dict[str, Any]]:
    """Converte o resultado do cursor em lista de dicionários (coluna → valor)."""
    columns = [d.name for d in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


def one(cur) -> dict[str, Any] | None:
    rows = rows_as_dicts(cur)
    return rows[0] if rows else None
