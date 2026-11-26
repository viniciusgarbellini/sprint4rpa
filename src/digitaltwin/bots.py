"""Classe-base única das RPAs da plataforma (template method).

Consolidação da Sprint 4: cada sprint implementava o próprio "esqueleto" de
execução — gerar `run_id`, medir duração, contar registros, decidir o status
SUCCESS/PARTIAL/FAILED e gravar em `execution_logs`. Eram três versões do mesmo
código (o `BaseBot` da Sprint 1 e os `run()` escritos à mão das Sprints 2 e 3),
com pequenas diferenças de comportamento.

Agora todos os bots herdam `AutomationBot` e implementam só `execute()`. O
esqueleto garante, para qualquer RPA da plataforma:

* `run_id` próprio, ligado a todos os logs da execução;
* registro em `execution_logs` — inclusive quando a execução falha por inteiro;
* status derivado das contagens (falha de um registro → PARTIAL, não aborta);
* nenhuma exceção escapa de `run()`: o orquestrador nunca é derrubado por um bot.
"""

import time
import traceback
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from digitaltwin.logger import get_logger
from digitaltwin.models import BotResult


class AutomationBot(ABC):
    """Esqueleto comum de execução e auditoria de toda RPA."""

    name: str = "bot"

    def __init__(self, repo: Any = None) -> None:
        if repo is None:
            from digitaltwin.repository import Repository

            repo = Repository()
        self.repo = repo

    @abstractmethod
    def execute(self, run_id: UUID, log: Any) -> BotResult:
        """Trabalho específico do bot. Exceções aqui viram execução FAILED."""

    def run(self) -> dict[str, Any]:
        run_id = uuid4()
        log = get_logger(self.name, str(run_id))
        started = datetime.now(timezone.utc)
        t0 = time.perf_counter()
        log.info(f"[{self.name}] Execução iniciada")

        try:
            result = self.execute(run_id, log)
            status = result.status
            error = result.last_error if status != "SUCCESS" else None
        except Exception as exc:
            result = BotResult(records_failed=1)
            status = "FAILED"
            error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"[:2000]
            log.error(f"[{self.name}] Falha fatal: {type(exc).__name__}: {exc}")

        duration_ms = int((time.perf_counter() - t0) * 1000)
        metadata = {**result.metadata, "skipped": result.skipped}
        try:
            self.repo.log_execution(
                run_id=run_id,
                bot_name=self.name,
                started_at=started,
                status=status,
                records_in=result.records_in,
                records_ok=result.records_ok,
                records_failed=result.records_failed,
                duration_ms=duration_ms,
                error_message=error,
                metadata=metadata,
            )
        except Exception as exc:  # auditoria indisponível não pode derrubar o bot
            log.error(f"[{self.name}] Não foi possível gravar execution_logs: {exc}")

        log.info(
            f"[{self.name}] Fim: status={status} in={result.records_in} "
            f"ok={result.records_ok} fail={result.records_failed} "
            f"pulados={result.skipped} dur={duration_ms}ms"
        )
        return {
            "bot": self.name,
            "run_id": str(run_id),
            "status": status,
            "records_in": result.records_in,
            "ok": result.records_ok,
            "failed": result.records_failed,
            "skipped": result.skipped,
            "duration_ms": duration_ms,
            **result.metadata,
        }
