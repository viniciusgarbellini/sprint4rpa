"""Política de manutenção — funções puras (sem banco), testáveis isoladamente.

Transforma o que a Camada 3 produz (alerta + guia de troubleshooting coletado
por scraping) em decisões operacionais:

* **ordem de serviço** — título, prioridade e prazo (SLA);
* **notificações** — o texto que chega ao responsável.

Regras de prioridade e prazo:

| Situação                         | Prioridade                  | Prazo (a partir da detecção)        |
|----------------------------------|-----------------------------|-------------------------------------|
| alerta CRÍTICO                   | ALTA (sempre)               | `target_hours` do guia, senão 8 h   |
| alerta ALERTA escalonado         | do guia, senão MEDIA        | `target_hours` do guia, senão 48 h  |

Como na recomendação da Sprint 3, o conteúdo (prioridade/prazo) vem do guia
externo: mudar o guia no portal do fabricante muda o SLA sem tocar no código.
"""

from datetime import datetime, timedelta, timezone
from typing import Any

from digitaltwin.models import Notification, Severity, WorkOrderDraft

DEFAULT_HOURS = {"ALTA": 8, "MEDIA": 48, "BAIXA": 720}
_VALID_PRIORITIES = {"ALTA", "MEDIA", "BAIXA"}

_STATUS_LABEL = {
    "OPERACAO_NORMAL": "Operação Normal",
    "ALERTA": "Alerta",
    "CRITICO_MANUTENCAO": "Crítico / Manutenção",
}


def work_order_priority(severity: str, guide_priority: str | None) -> str:
    if severity == Severity.CRITICO.value:
        return "ALTA"
    candidate = (guide_priority or "").strip().upper()
    return candidate if candidate in _VALID_PRIORITIES else "MEDIA"


def work_order_due(detected_at: datetime, priority: str, guide_hours: int | None) -> datetime:
    hours = guide_hours if guide_hours and guide_hours > 0 else DEFAULT_HOURS[priority]
    base = detected_at if detected_at.tzinfo else detected_at.replace(tzinfo=timezone.utc)
    return base + timedelta(hours=int(hours))


def build_work_order(alert: dict[str, Any]) -> WorkOrderDraft:
    """Monta a OS a partir de uma linha de `alerts_needing_work_order`."""
    priority = work_order_priority(alert["severity"], alert.get("guide_priority"))
    due_at = work_order_due(alert["detected_at"], priority, alert.get("guide_hours"))
    symptom = alert.get("symptom") or alert["rule_code"].replace("_", " ").title()
    escalated = alert["severity"] != Severity.CRITICO.value
    title = f"{alert['asset_tag']} — {symptom}"[:200]
    description = "\n".join(filter(None, [
        f"Origem: alerta #{alert['alert_id']} ({alert['severity']}, {alert['rule_code']})"
        + (" — escalonado por persistência" if escalated else ""),
        f"Detecção: {alert.get('message')}",
        f"Apoio à decisão: {alert.get('recommendation')}" if alert.get("recommendation") else None,
    ]))
    return WorkOrderDraft(
        asset_tag=alert["asset_tag"],
        asset_id=alert.get("asset_id"),
        alert_id=alert["alert_id"],
        rule_code=alert["rule_code"],
        title=title,
        description=description,
        priority=priority,
        due_at=due_at,
        context={
            "severity": alert["severity"],
            "escalated": escalated,
            "metric": alert.get("metric"),
            "value": float(alert["value"]) if alert.get("value") is not None else None,
            "limit_value": (float(alert["limit_value"])
                            if alert.get("limit_value") is not None else None),
            "guide_hours": alert.get("guide_hours"),
        },
    )


# ------------------------------------------------------------- notificações
def notify_critical_alert(alert: dict[str, Any]) -> Notification:
    return Notification(
        event_type="ALERTA_CRITICO",
        dedupe_key=f"alert:{alert['id']}",
        asset_tag=alert["asset_tag"],
        severity=Severity.CRITICO,
        title=f"[CRÍTICO] {alert['asset_tag']} — {alert['rule_code']}",
        body=(f"{alert['message']}\nAção inicial: {alert.get('recommendation') or '—'}"),
        payload={"alert_id": alert["id"], "detected_at": str(alert["detected_at"])},
    )


def notify_health_change(change: dict[str, Any]) -> Notification:
    new = change["new_status"]
    severity = {"CRITICO_MANUTENCAO": Severity.CRITICO,
                "ALERTA": Severity.ALERTA}.get(new, Severity.INFO)
    return Notification(
        event_type="STATUS_ALTERADO",
        dedupe_key=f"health:{change['id']}",
        asset_tag=change["asset_tag"],
        severity=severity,
        title=(f"{change['asset_tag']}: {_STATUS_LABEL.get(change['previous_status'], '—')}"
               f" → {_STATUS_LABEL.get(new, new)}"),
        body=change.get("reason") or "Mudança automática de status de saúde.",
        payload={"changed_at": str(change["changed_at"])},
    )


def notify_work_order_opened(code: str, draft: WorkOrderDraft) -> Notification:
    severity = Severity.CRITICO if draft.priority == "ALTA" else Severity.ALERTA
    return Notification(
        event_type="OS_ABERTA",
        dedupe_key=f"wo:{code}:aberta",
        asset_tag=draft.asset_tag,
        severity=severity,
        title=f"{code} aberta — {draft.title}"[:200],
        body=(f"Prioridade {draft.priority}; prazo {draft.due_at:%d/%m/%Y %H:%M} (UTC).\n"
              f"{draft.description or ''}"),
        payload={"code": code, "priority": draft.priority, "due_at": draft.due_at.isoformat()},
    )


def notify_work_order_overdue(order: dict[str, Any]) -> Notification:
    return Notification(
        event_type="OS_VENCIDA",
        dedupe_key=f"wo:{order['code']}:vencida",
        asset_tag=order["asset_tag"],
        severity=Severity.CRITICO,
        title=f"{order['code']} VENCIDA — {order['title']}"[:200],
        body=(f"Prazo era {order['due_at']:%d/%m/%Y %H:%M} (UTC); status atual "
              f"{order['status']}. Escalar para a supervisão de manutenção."),
        payload={"code": order["code"], "due_at": str(order["due_at"])},
    )
