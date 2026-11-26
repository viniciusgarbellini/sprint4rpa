"""Injeta / encerra falhas progressivas no simulador de sensores (demonstração).

Diferente do `inject_anomaly` da Sprint 3 — que gravava a leitura anômala
direto no banco —, aqui a falha nasce **no equipamento simulado**. O dado
percorre o caminho real inteiro: sensor → sensor_bot → normalização →
readings_clean → event_bot → alerta → maintenance_bot → OS + notificação.
"""

import requests

from digitaltwin.config import settings


def inject_fault(tag: str, mode: str) -> dict:
    response = requests.post(f"{settings.sensor_api_url.rstrip('/')}/faults/{tag.upper()}",
                             json={"mode": mode}, timeout=10)
    response.raise_for_status()
    return response.json()


def clear_fault(tag: str) -> dict:
    response = requests.delete(f"{settings.sensor_api_url.rstrip('/')}/faults/{tag.upper()}",
                               timeout=10)
    response.raise_for_status()
    return response.json()
