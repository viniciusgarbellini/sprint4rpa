"""Camada de dados — todo o SQL da plataforma, organizado por domínio.

Na versão consolidada, os três `repository.py` das sprints viraram módulos de um
mesmo pacote. `Repository` é a fachada única usada por bots, interface e
ferramentas — quem consome não precisa saber em qual módulo está a consulta.
"""

from digitaltwin.repository.audit import AuditRepository
from digitaltwin.repository.ingestion import IngestionRepository
from digitaltwin.repository.intelligence import MONITORED_METRICS, IntelligenceRepository
from digitaltwin.repository.maintenance import MaintenanceRepository
from digitaltwin.repository.registry import RegistryRepository


class Repository(
    AuditRepository,
    IngestionRepository,
    RegistryRepository,
    IntelligenceRepository,
    MaintenanceRepository,
):
    """Fachada única de acesso a dados (todas as camadas)."""


__all__ = ["MONITORED_METRICS", "Repository"]
