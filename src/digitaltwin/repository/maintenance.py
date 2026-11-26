"""Repositório da Camada 4 — ordens de serviço, notificações e KPIs (Sprint 4)."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from digitaltwin.db import get_connection
from digitaltwin.models import Notification, WorkOrderDraft
from digitaltwin.repository._base import one, rows_as_dicts

_ACTIVE_WO = "('ABERTA','EM_ANDAMENTO')"


class MaintenanceRepository:
    """Ordens de serviço (OS), caixa de saída de notificações e indicadores."""

    # ================================================================ OS
    def alerts_needing_work_order(self, escalation_minutes: int) -> list[dict[str, Any]]:
        """Alertas ativos que pedem OS e ainda não têm uma OS ativa.

        * CRÍTICO → imediatamente;
        * ALERTA  → se continua ativo há mais de `escalation_minutes`
          (escalonamento: o desvio persistiu, deixou de ser ruído).
        INFO nunca gera OS (constatação de eficiência, não falha).
        """
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT al.id AS alert_id, al.asset_id, al.asset_tag, al.rule_code,
                       al.severity, al.message, al.recommendation, al.detected_at,
                       al.metric, al.value, al.limit_value,
                       tg.priority AS guide_priority, tg.target_hours AS guide_hours,
                       tg.symptom
                FROM alerts al
                LEFT JOIN troubleshooting_guide tg ON tg.code = al.rule_code
                WHERE al.status IN ('OPEN','ACKNOWLEDGED')
                  AND (
                        al.severity = 'CRITICO'
                     OR (al.severity = 'ALERTA'
                         AND al.detected_at <= NOW() - (%s || ' minutes')::interval)
                  )
                  AND NOT EXISTS (
                        SELECT 1 FROM work_orders wo
                        WHERE wo.asset_tag = al.asset_tag
                          AND wo.rule_code = al.rule_code
                          AND wo.status IN {_ACTIVE_WO}
                  )
                ORDER BY CASE al.severity WHEN 'CRITICO' THEN 0 ELSE 1 END,
                         al.detected_at
                """,
                (str(escalation_minutes),),
            )
            return rows_as_dicts(cur)

    def create_work_order(self, draft: WorkOrderDraft, run_id: UUID | None = None,
                          origin: str = "AUTOMATICA") -> str | None:
        """Abre a OS. Retorna o código, ou None se já houver OS ativa equivalente."""
        try:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO work_orders
                        (code, asset_id, asset_tag, alert_id, rule_code, title,
                         description, priority, origin, due_at, run_id, context)
                    VALUES ('OS-' || LPAD(nextval('work_order_seq')::text, 6, '0'),
                            %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    RETURNING code
                    """,
                    (draft.asset_id, draft.asset_tag, draft.alert_id, draft.rule_code,
                     draft.title, draft.description, draft.priority, origin,
                     draft.due_at, str(run_id) if run_id else None,
                     Jsonb(draft.context)),
                )
                code = cur.fetchone()[0]
                conn.commit()
                return code
        except psycopg.errors.UniqueViolation:
            return None

    def mark_cleared_work_orders(self) -> list[dict[str, Any]]:
        """OS ativas cuja condição de origem já normalizou (alerta fechado).

        A OS continua aberta — normalizar o sinal não prova que a causa foi
        tratada —, mas fica sinalizada para o planejador decidir.
        """
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE work_orders wo SET condition_cleared_at = al.closed_at
                FROM alerts al
                WHERE wo.alert_id = al.id
                  AND wo.status IN {_ACTIVE_WO}
                  AND wo.condition_cleared_at IS NULL
                  AND al.status = 'CLOSED'
                RETURNING wo.code, wo.asset_tag, wo.rule_code
                """
            )
            rows = rows_as_dicts(cur)
            conn.commit()
            return rows

    def overdue_work_orders(self, only_unnotified: bool = True) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            extra = "AND overdue_notified_at IS NULL" if only_unnotified else ""
            cur.execute(
                f"SELECT * FROM work_orders WHERE status IN {_ACTIVE_WO} "
                f"AND due_at < NOW() {extra} ORDER BY due_at"
            )
            return rows_as_dicts(cur)

    def mark_overdue_notified(self, work_order_id: int) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE work_orders SET overdue_notified_at = NOW() WHERE id = %s",
                (work_order_id,),
            )
            conn.commit()

    def work_orders(self, status: list[str] | None = None, tag: str | None = None,
                    limit: int = 200) -> list[dict[str, Any]]:
        clauses, params = [], []
        if status:
            clauses.append("status = ANY(%s)")
            params.append(status)
        if tag:
            clauses.append("asset_tag = %s")
            params.append(tag)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT * FROM v_work_orders {where} LIMIT %s", (*params, limit))
            return rows_as_dicts(cur)

    def work_order(self, code: str) -> dict[str, Any] | None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM v_work_orders WHERE code = %s", (code,))
            return one(cur)

    def start_work_order(self, code: str, username: str) -> bool:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE work_orders SET status = 'EM_ANDAMENTO', started_at = NOW(), "
                "assigned_to = COALESCE(assigned_to, %s) "
                "WHERE code = %s AND status = 'ABERTA'",
                (username, code),
            )
            changed = cur.rowcount == 1
            conn.commit()
            return changed

    def complete_work_order(self, code: str, username: str, notes: str) -> bool:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE work_orders SET status = 'CONCLUIDA', completed_at = NOW(), "
                "started_at = COALESCE(started_at, NOW()), closed_by = %s, "
                "resolution_notes = %s "
                f"WHERE code = %s AND status IN {_ACTIVE_WO}",
                (username, notes, code),
            )
            changed = cur.rowcount == 1
            conn.commit()
            return changed

    def cancel_work_order(self, code: str, username: str, reason: str) -> bool:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE work_orders SET status = 'CANCELADA', completed_at = NOW(), "
                "closed_by = %s, resolution_notes = %s "
                f"WHERE code = %s AND status IN {_ACTIVE_WO}",
                (username, reason, code),
            )
            changed = cur.rowcount == 1
            conn.commit()
            return changed

    # ======================================================== notificações
    def enqueue_notification(self, notification: Notification) -> bool:
        """Enfileira a notificação; False se a mesma `dedupe_key` já existia."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO notifications
                    (event_type, dedupe_key, asset_tag, severity, title, body, payload)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (dedupe_key) DO NOTHING
                RETURNING id
                """,
                (notification.event_type, notification.dedupe_key,
                 notification.asset_tag, notification.severity.value,
                 notification.title, notification.body, Jsonb(notification.payload)),
            )
            inserted = cur.fetchone() is not None
            conn.commit()
            return inserted

    def pending_notifications(self, max_attempts: int = 3, limit: int = 100
                              ) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM notifications "
                "WHERE status IN ('PENDING','FAILED','PARTIAL') AND attempts < %s "
                "ORDER BY created_at LIMIT %s",
                (max_attempts, limit),
            )
            return rows_as_dicts(cur)

    def mark_notification(self, notification_id: int, status: str,
                          channels: dict[str, Any], error: str | None) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE notifications SET status = %s, channels = %s, "
                "attempts = attempts + 1, last_error = %s, "
                "sent_at = CASE WHEN %s IN ('SENT','PARTIAL') THEN NOW() ELSE sent_at END "
                "WHERE id = %s",
                (status, Jsonb(channels), error, status, notification_id),
            )
            conn.commit()

    def recent_notifications(self, limit: int = 50) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT created_at, event_type, severity, asset_tag, title, status, "
                "attempts, channels, last_error FROM notifications "
                "ORDER BY created_at DESC LIMIT %s",
                (limit,),
            )
            return rows_as_dicts(cur)

    # Fontes de eventos a notificar (a deduplicação garante uma vez por evento)
    def recent_critical_alerts(self, hours: int = 24) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, asset_tag, rule_code, message, recommendation, detected_at "
                "FROM alerts WHERE severity = 'CRITICO' "
                "AND detected_at >= NOW() - (%s || ' hours')::interval "
                "ORDER BY detected_at",
                (str(hours),),
            )
            return rows_as_dicts(cur)

    def recent_health_changes(self, hours: int = 24) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, asset_tag, previous_status, new_status, reason, changed_at "
                "FROM asset_health_history "
                "WHERE changed_at >= NOW() - (%s || ' hours')::interval "
                "AND previous_status IS NOT NULL ORDER BY changed_at",
                (str(hours),),
            )
            return rows_as_dicts(cur)

    # =============================================================== KPIs
    def kpis(self, hours: int = 24 * 7) -> dict[str, Any]:
        """Indicadores operacionais da janela (padrão: 7 dias).

        * MTTA — tempo médio até o operador reconhecer o alerta;
        * MTTR do alerta — tempo médio até a condição normalizar;
        * OS — abertas, concluídas, cumprimento de SLA, atrasadas agora;
        * notificações — entregues e com falha.
        """
        window = str(hours)
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                  COUNT(*)                                            AS alertas,
                  COUNT(*) FILTER (WHERE severity = 'CRITICO')        AS criticos,
                  COUNT(*) FILTER (WHERE severity = 'ALERTA')         AS alertas_alerta,
                  COUNT(*) FILTER (WHERE severity = 'INFO')           AS informativos,
                  ROUND(AVG(EXTRACT(EPOCH FROM acknowledged_at - detected_at) / 60)
                        FILTER (WHERE acknowledged_at IS NOT NULL)::numeric, 1) AS mtta_min,
                  ROUND(AVG(EXTRACT(EPOCH FROM closed_at - detected_at) / 60)
                        FILTER (WHERE closed_at IS NOT NULL)::numeric, 1)       AS mttr_alerta_min
                FROM alerts
                WHERE detected_at >= NOW() - (%s || ' hours')::interval
                """,
                (window,),
            )
            alerts = one(cur) or {}

            cur.execute(
                """
                SELECT
                  COUNT(*)                                             AS os_abertas_periodo,
                  COUNT(*) FILTER (WHERE status = 'CONCLUIDA')         AS os_concluidas,
                  COUNT(*) FILTER (WHERE status IN ('ABERTA','EM_ANDAMENTO')) AS os_ativas,
                  COUNT(*) FILTER (WHERE status IN ('ABERTA','EM_ANDAMENTO')
                                   AND due_at < NOW())                 AS os_atrasadas,
                  ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'CONCLUIDA'
                                                 AND completed_at <= due_at)
                        / NULLIF(COUNT(*) FILTER (WHERE status = 'CONCLUIDA'), 0), 1)
                                                                       AS sla_pct,
                  ROUND(AVG(EXTRACT(EPOCH FROM completed_at - opened_at) / 3600)
                        FILTER (WHERE status = 'CONCLUIDA')::numeric, 2) AS mttr_os_h
                FROM work_orders
                WHERE opened_at >= NOW() - (%s || ' hours')::interval
                """,
                (window,),
            )
            orders = one(cur) or {}

            cur.execute(
                """
                SELECT
                  COUNT(*) FILTER (WHERE status = 'SENT')    AS notif_enviadas,
                  COUNT(*) FILTER (WHERE status = 'PARTIAL') AS notif_parciais,
                  COUNT(*) FILTER (WHERE status = 'FAILED')  AS notif_falhas,
                  COUNT(*) FILTER (WHERE status = 'PENDING') AS notif_pendentes
                FROM notifications
                WHERE created_at >= NOW() - (%s || ' hours')::interval
                """,
                (window,),
            )
            notifications = one(cur) or {}

        return {
            "janela_horas": hours,
            "gerado_em": datetime.now(timezone.utc),
            **alerts, **orders, **notifications,
        }

    def alerts_by_rule(self, hours: int = 24 * 7) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT rule_code, severity, COUNT(*) AS ocorrencias "
                "FROM alerts WHERE detected_at >= NOW() - (%s || ' hours')::interval "
                "GROUP BY rule_code, severity ORDER BY ocorrencias DESC",
                (str(hours),),
            )
            return rows_as_dicts(cur)
