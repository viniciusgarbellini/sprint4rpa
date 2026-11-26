"""Auditoria unificada — execuções das RPAs e acessos/ações na interface.

`execution_logs` sempre foi a tabela compartilhada pelas três sprints, mas cada
uma tinha a sua própria cópia do código que grava nela. Na versão consolidada
existe uma única implementação, usada por todos os bots via `AutomationBot`.
"""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from digitaltwin.db import get_connection
from digitaltwin.models import AccessEvent
from digitaltwin.repository._base import rows_as_dicts


class AuditRepository:
    """execution_logs (RPAs) e access_logs (interface)."""

    def log_execution(
        self,
        run_id: UUID,
        bot_name: str,
        started_at: datetime,
        status: str,
        records_in: int,
        records_ok: int,
        records_failed: int,
        duration_ms: int,
        error_message: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO execution_logs
                    (run_id, bot_name, started_at, finished_at, status,
                     records_in, records_ok, records_failed, duration_ms,
                     error_message, metadata)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (str(run_id), bot_name, started_at, datetime.now(timezone.utc),
                 status, records_in, records_ok, records_failed, duration_ms,
                 error_message, Jsonb(metadata or {})),
            )
            conn.commit()

    def recent_executions(self, limit: int = 30, bot_name: str | None = None
                          ) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            base = (
                "SELECT bot_name, started_at, finished_at, status, records_in, "
                "records_ok, records_failed, duration_ms, error_message, metadata "
                "FROM execution_logs "
            )
            if bot_name:
                cur.execute(base + "WHERE bot_name = %s ORDER BY started_at DESC LIMIT %s",
                            (bot_name, limit))
            else:
                cur.execute(base + "ORDER BY started_at DESC LIMIT %s", (limit,))
            return rows_as_dicts(cur)

    def execution_summary(self, hours: int = 24) -> list[dict[str, Any]]:
        """Execuções por bot na janela: quantas, sucesso, falha, tempo médio."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT bot_name,
                       COUNT(*)                                    AS execucoes,
                       COUNT(*) FILTER (WHERE status = 'SUCCESS')  AS sucesso,
                       COUNT(*) FILTER (WHERE status = 'PARTIAL')  AS parcial,
                       COUNT(*) FILTER (WHERE status = 'FAILED')   AS falha,
                       COALESCE(SUM(records_ok), 0)                AS registros_ok,
                       ROUND(AVG(duration_ms))                     AS duracao_media_ms,
                       MAX(started_at)                             AS ultima_execucao
                FROM execution_logs
                WHERE started_at >= NOW() - (%s || ' hours')::interval
                GROUP BY bot_name
                ORDER BY bot_name
                """,
                (str(hours),),
            )
            return rows_as_dicts(cur)

    def log_access(self, event: AccessEvent) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO access_logs (username, role, action, target) "
                "VALUES (%s, %s, %s, %s)",
                (event.username, event.role, event.action, event.target),
            )
            conn.commit()

    def recent_access_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT username, role, action, target, at "
                "FROM access_logs ORDER BY at DESC LIMIT %s",
                (limit,),
            )
            return rows_as_dicts(cur)
