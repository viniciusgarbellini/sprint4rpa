"""Orquestrador único das RPAs da plataforma (APScheduler).

Até a Sprint 3 existiam **três** orquestradores, um por repositório, cada um
agendando só os bots da sua sprint — e para ver o fluxo inteiro era preciso
subir três stacks. Agora um único processo agenda os dez bots, em cadências
pensadas para o papel de cada um:

| Bot               | Cadência padrão | Por quê                                          |
|-------------------|-----------------|--------------------------------------------------|
| sensor_bot        | 1 min           | telemetria: o que dá o "tempo quase real"        |
| api_bot           | 3 min           | cadastro mestre + medições do legado             |
| file_bot          | 2 min           | remessas CSV do PCM                              |
| manual_bot        | 5 min           | planilhas de ronda                               |
| nameplate_bot     | 5 min           | placas novas são raras                           |
| association_bot   | 10 min          | layout da planta muda pouco                      |
| scraping_bot      | 6 h             | normas e catálogos mudam devagar                 |
| event_bot         | 1 min           | acompanha a chegada de leituras                  |
| maintenance_bot   | 1 min           | OS e avisos logo após a detecção                 |
| report_bot        | diário 06:00    | passagem de turno                                |

Os bots são instâncias persistentes (estado como o buffer do sensor fica vivo
entre execuções). Uma exceção em um job é capturada e registrada; nunca derruba
o scheduler nem os outros bots. Encerramento gracioso em SIGINT/SIGTERM.
"""

import signal
import sys
from typing import Any

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from digitaltwin.config import settings
from digitaltwin.logger import get_logger

log = get_logger("orchestrator")


def build_bots() -> dict[str, Any]:
    """Instancia todos os bots (ordem = ordem do warm-up)."""
    from digitaltwin.events.bot import EventBot
    from digitaltwin.ingestion.api_bot import ApiBot
    from digitaltwin.ingestion.file_bot import FileBot
    from digitaltwin.ingestion.manual_bot import ManualBot
    from digitaltwin.ingestion.sensor_bot import SensorBot
    from digitaltwin.maintenance.bot import MaintenanceBot
    from digitaltwin.registry.association_bot import AssociationBot
    from digitaltwin.registry.nameplate_bot import NameplateBot
    from digitaltwin.reporting.fleet_report import ReportBot
    from digitaltwin.scraping.bot import ScrapingBot

    return {
        "api": ApiBot(),
        "nameplate": NameplateBot(),
        "association": AssociationBot(),
        "scraping": ScrapingBot(),
        "sensor": SensorBot(),
        "file": FileBot(),
        "manual": ManualBot(),
        "events": EventBot(),
        "maintenance": MaintenanceBot(),
        "report": ReportBot(),
    }


SCHEDULES = {
    "api": "schedule_api_bot",
    "nameplate": "schedule_nameplate_bot",
    "association": "schedule_association_bot",
    "scraping": "schedule_scraping_bot",
    "sensor": "schedule_sensor_bot",
    "file": "schedule_file_bot",
    "manual": "schedule_manual_bot",
    "events": "schedule_event_bot",
    "maintenance": "schedule_maintenance_bot",
    "report": "schedule_report_bot",
}

# Ordem de um ciclo completo de dados (usado no warm-up e no comando `cycle`).
PIPELINE = ["api", "nameplate", "association", "scraping", "sensor", "file",
            "manual", "events", "maintenance"]


def safe_run(bot: Any) -> dict[str, Any] | None:
    """Executa um bot capturando exceções (um job nunca derruba o scheduler)."""
    try:
        return bot.run()
    except Exception as exc:
        log.exception(f"Job {getattr(bot, 'name', bot)} falhou: {type(exc).__name__}: {exc}")
        return None


def run_pipeline(bots: dict[str, Any], names: list[str] | None = None) -> dict[str, Any]:
    return {name: safe_run(bots[name]) for name in (names or PIPELINE)}


def run_forever() -> None:
    bots = build_bots()
    scheduler = BlockingScheduler(timezone="UTC")
    for name, bot in bots.items():
        cron = getattr(settings, SCHEDULES[name])
        scheduler.add_job(
            safe_run, CronTrigger.from_crontab(cron, timezone="UTC"), args=[bot],
            id=bot.name, name=bot.name, max_instances=1, coalesce=True,
            misfire_grace_time=60,
        )

    def _shutdown(signum, _frame):
        log.info(f"Sinal {signum} recebido — encerrando scheduler…")
        scheduler.shutdown(wait=True)
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    log.info("Warm-up: um ciclo completo (cadastro → contexto → coleta → eventos → OS)…")
    run_pipeline(bots)

    for job in scheduler.get_jobs():
        log.info(f"  • {job.name} → {job.trigger}")
    scheduler.start()
