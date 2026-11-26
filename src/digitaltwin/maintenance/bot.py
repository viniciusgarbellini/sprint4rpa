"""RPA de manutenção (Sprint 4) — do alerta registrado à ação com responsável.

A Sprint 3 terminava no alerta com a recomendação anexada. Esta RPA executa o
passo seguinte, que antes dependia de alguém olhar a tela:

1. **Abre ordens de serviço** para alertas CRÍTICOS (na hora) e para ALERTAS
   que persistem além de `ALERT_ESCALATION_MINUTES` (escalonamento), com
   prioridade e prazo vindos do guia de troubleshooting.
2. **Sinaliza OS cuja condição normalizou** (sem fechá-las: quem fecha é o
   técnico, depois de verificar a causa em campo).
3. **Detecta OS vencidas** (SLA estourado) e escala por notificação.
4. **Gera notificações** de alertas críticos e mudanças de status de saúde.
5. **Entrega a caixa de saída** (arquivo + webhook), com retentativa.

Idempotência: índice único "uma OS ativa por ativo + regra" e `dedupe_key`
única por notificação — rodar a RPA de novo nunca duplica OS nem aviso.
"""

from typing import Any
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.config import settings
from digitaltwin.maintenance import notifier, policy
from digitaltwin.models import BotResult

MAX_ATTEMPTS = 3


class MaintenanceBot(AutomationBot):
    """Abre OS, acompanha SLA e entrega as notificações operacionais."""

    name = "maintenance_bot"

    def __init__(self, repo: Any = None, channels: list[Any] | None = None) -> None:
        super().__init__(repo)
        self.channels = channels

    # ------------------------------------------------------------------ etapas
    def _open_work_orders(self, run_id: UUID, log: Any, result: BotResult) -> list[str]:
        opened: list[str] = []
        for alert in self.repo.alerts_needing_work_order(settings.alert_escalation_minutes):
            result.records_in += 1
            try:
                draft = policy.build_work_order(alert)
                code = self.repo.create_work_order(draft, run_id)
                if code is None:          # outra execução já abriu a OS equivalente
                    result.skipped += 1
                    continue
                opened.append(code)
                self.repo.enqueue_notification(policy.notify_work_order_opened(code, draft))
                result.records_ok += 1
                log.info(f"{code} aberta: {draft.title} (prioridade {draft.priority}, "
                         f"prazo {draft.due_at:%d/%m %H:%M} UTC)")
            except Exception as exc:
                result.records_failed += 1
                result.last_error = f"alerta {alert.get('alert_id')}: {type(exc).__name__}: {exc}"
                log.warning(f"OS não aberta — {result.last_error}")
        return opened

    def _overdue(self, log: Any) -> int:
        count = 0
        for order in self.repo.overdue_work_orders(only_unnotified=True):
            self.repo.enqueue_notification(policy.notify_work_order_overdue(order))
            self.repo.mark_overdue_notified(order["id"])
            log.warning(f"{order['code']} vencida (prazo {order['due_at']}) — escalada.")
            count += 1
        return count

    def _collect_events(self) -> int:
        queued = 0
        for alert in self.repo.recent_critical_alerts(hours=24):
            queued += int(self.repo.enqueue_notification(policy.notify_critical_alert(alert)))
        for change in self.repo.recent_health_changes(hours=24):
            queued += int(self.repo.enqueue_notification(policy.notify_health_change(change)))
        return queued

    def _deliver(self, log: Any) -> dict[str, int]:
        delivered = {"SENT": 0, "PARTIAL": 0, "FAILED": 0}
        for item in self.repo.pending_notifications(max_attempts=MAX_ATTEMPTS):
            status, channels, error = notifier.dispatch(item, self.channels)
            self.repo.mark_notification(item["id"], status, channels, error)
            delivered[status] += 1
            if error:
                log.warning(f"Notificação {item['dedupe_key']}: {status} — {error}")
        return delivered

    # ------------------------------------------------------------- execute
    def execute(self, run_id: UUID, log: Any) -> BotResult:
        result = BotResult()
        opened = self._open_work_orders(run_id, log, result)
        cleared = self.repo.mark_cleared_work_orders()
        for order in cleared:
            log.info(f"{order['code']}: condição de origem normalizou — "
                     "aguardando verificação em campo para encerrar.")
        overdue = self._overdue(log)
        queued = self._collect_events()
        delivered = self._deliver(log)

        result.metadata = {
            "os_abertas": opened,
            "os_condicao_normalizada": [o["code"] for o in cleared],
            "os_vencidas_escaladas": overdue,
            "notificacoes_enfileiradas": queued,
            "notificacoes_entregues": delivered,
        }
        return result
