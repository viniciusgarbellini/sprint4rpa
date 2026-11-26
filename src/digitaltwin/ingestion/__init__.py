"""Camada 1 — coleta multi-fonte, normalização SI e persistência bronze → silver.

Origem: Sprint 1 (repositório rpa-cs), modernizada na consolidação: pacote
`digitaltwin.ingestion` (src-layout), tipagem `X | None`, `collections.abc` e a
classe-base comum `AutomationBot`.
"""

from digitaltwin.ingestion.normalizer import normalize_payload
from digitaltwin.ingestion.validator import validate_and_score

__all__ = ["normalize_payload", "validate_and_score"]
