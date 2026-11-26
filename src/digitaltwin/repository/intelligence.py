"""Repositório da Camada 3 — contexto externo e ciclo de eventos (origem Sprint 3).

* **Contexto externo** — persistência do que o robô de scraping coleta, sempre
  com a proveniência (fonte, URL, modo e `run_id`).
* **Ciclo de eventos** — baseline, alertas, status de saúde e seu histórico.

Evoluções da Sprint 4 aqui dentro:
* `readings_tail` — as últimas N leituras, base da confirmação (histerese);
* `insert_alert` grava quantas leituras confirmaram a condição;
* `touch_alerts` marca até quando a condição continuou sendo observada;
* `close_resolved_alerts` também encerra alertas já RECONHECIDOS pelo operador
  (antes ficariam abertos para sempre) e registra quem e por que fechou;
* `acknowledge_alert` — o reconhecimento do operador, com nota e auditoria.
"""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from digitaltwin.db import get_connection
from digitaltwin.models import (
    Alert,
    CatalogSpec,
    EfficiencyPoint,
    HealthDecision,
    MetricBaseline,
    ScrapingMode,
    SensorReading,
    ThermalClass,
    TroubleshootingEntry,
)
from digitaltwin.repository._base import one as _one
from digitaltwin.repository._base import rows_as_dicts as _rows_as_dicts

# Métricas monitoradas pelo ciclo de eventos (mesma ordem em todo o projeto).
MONITORED_METRICS = (
    "temperature_c",
    "vibration_mm_s",
    "current_a",
    "voltage_v",
    "rpm",
    "power_kw",
)


class IntelligenceRepository:
    """Contexto externo (scraping) e ciclo de eventos."""

    # =====================================================================
    # PILAR 1 — Persistência dos dados externos (scraping)
    # =====================================================================
    def upsert_thermal_classes(
        self,
        classes: list[ThermalClass],
        source: str,
        source_url: str,
        mode: ScrapingMode,
        run_id: UUID,
    ) -> int:
        """Grava as classes térmicas (idempotente por `iec_class`)."""
        if not classes:
            return 0
        with get_connection() as conn, conn.cursor() as cur:
            for item in classes:
                cur.execute(
                    """
                    INSERT INTO thermal_classes
                        (iec_class, old_iec_class, nema_letter, max_hotspot_c,
                         typical_materials, source, source_url, scrape_mode,
                         run_id, scraped_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
                    ON CONFLICT (iec_class) DO UPDATE SET
                        old_iec_class     = EXCLUDED.old_iec_class,
                        nema_letter       = EXCLUDED.nema_letter,
                        max_hotspot_c     = EXCLUDED.max_hotspot_c,
                        typical_materials = EXCLUDED.typical_materials,
                        source_url        = EXCLUDED.source_url,
                        scrape_mode       = EXCLUDED.scrape_mode,
                        run_id            = EXCLUDED.run_id,
                        scraped_at        = NOW()
                    """,
                    (item.iec_class, item.old_iec_class, item.nema_letter,
                     item.max_hotspot_c, item.typical_materials, source,
                     source_url, mode.value, str(run_id)),
                )
            conn.commit()
        return len(classes)

    def upsert_efficiency_points(
        self,
        points: list[EfficiencyPoint],
        source: str,
        source_url: str,
        mode: ScrapingMode,
        run_id: UUID,
    ) -> int:
        """Grava a curva de rendimento (idempotente por potência/polos/frequência)."""
        if not points:
            return 0
        with get_connection() as conn, conn.cursor() as cur:
            for point in points:
                cur.execute(
                    """
                    INSERT INTO efficiency_curve
                        (power_kw, poles, frequency_hz, efficiency_pct, standard,
                         source, source_url, scrape_mode, run_id, scraped_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
                    ON CONFLICT (power_kw, poles, frequency_hz) DO UPDATE SET
                        efficiency_pct = EXCLUDED.efficiency_pct,
                        standard       = EXCLUDED.standard,
                        source_url     = EXCLUDED.source_url,
                        scrape_mode    = EXCLUDED.scrape_mode,
                        run_id         = EXCLUDED.run_id,
                        scraped_at     = NOW()
                    """,
                    (point.power_kw, point.poles, point.frequency_hz,
                     point.efficiency_pct, point.standard, source, source_url,
                     mode.value, str(run_id)),
                )
            conn.commit()
        return len(points)

    def upsert_catalog_spec(
        self,
        spec: CatalogSpec,
        source: str,
        mode: ScrapingMode,
        run_id: UUID,
    ) -> int:
        """Grava a ficha técnica de um modelo (idempotente por `model`)."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO motor_catalog (
                    model, manufacturer, product_line,
                    rated_power_kw, rated_voltage_v, rated_current_a, rated_rpm,
                    poles, frequency_hz, insulation_class, ip_rating,
                    service_factor, efficiency_pct, ie_class,
                    temp_alarm_c, temp_trip_c,
                    vibration_alert_mm_s, vibration_critical_mm_s,
                    voltage_tolerance_pct, overload_pct, vibration_criteria,
                    source, source_url, scrape_mode, run_id, scraped_at
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                          %s,%s,%s,%s,%s,%s,%s,%s,NOW())
                ON CONFLICT (model) DO UPDATE SET
                    manufacturer            = EXCLUDED.manufacturer,
                    product_line            = EXCLUDED.product_line,
                    rated_power_kw          = EXCLUDED.rated_power_kw,
                    rated_voltage_v         = EXCLUDED.rated_voltage_v,
                    rated_current_a         = EXCLUDED.rated_current_a,
                    rated_rpm               = EXCLUDED.rated_rpm,
                    poles                   = EXCLUDED.poles,
                    frequency_hz            = EXCLUDED.frequency_hz,
                    insulation_class        = EXCLUDED.insulation_class,
                    ip_rating               = EXCLUDED.ip_rating,
                    service_factor          = EXCLUDED.service_factor,
                    efficiency_pct          = EXCLUDED.efficiency_pct,
                    ie_class                = EXCLUDED.ie_class,
                    temp_alarm_c            = EXCLUDED.temp_alarm_c,
                    temp_trip_c             = EXCLUDED.temp_trip_c,
                    vibration_alert_mm_s    = EXCLUDED.vibration_alert_mm_s,
                    vibration_critical_mm_s = EXCLUDED.vibration_critical_mm_s,
                    voltage_tolerance_pct   = EXCLUDED.voltage_tolerance_pct,
                    overload_pct            = EXCLUDED.overload_pct,
                    vibration_criteria      = EXCLUDED.vibration_criteria,
                    source_url              = EXCLUDED.source_url,
                    scrape_mode             = EXCLUDED.scrape_mode,
                    run_id                  = EXCLUDED.run_id,
                    scraped_at              = NOW()
                """,
                (spec.model, spec.manufacturer, spec.product_line,
                 spec.rated_power_kw, spec.rated_voltage_v, spec.rated_current_a,
                 spec.rated_rpm, spec.poles, spec.frequency_hz,
                 spec.insulation_class, spec.ip_rating, spec.service_factor,
                 spec.efficiency_pct, spec.ie_class, spec.temp_alarm_c,
                 spec.temp_trip_c, spec.vibration_alert_mm_s,
                 spec.vibration_critical_mm_s, spec.voltage_tolerance_pct,
                 spec.overload_pct, spec.vibration_criteria, source,
                 spec.source_url or "", mode.value, str(run_id)),
            )
            conn.commit()
        return 1

    def upsert_troubleshooting(
        self,
        entries: list[TroubleshootingEntry],
        source: str,
        source_url: str,
        mode: ScrapingMode,
        run_id: UUID,
    ) -> int:
        """Grava o guia de troubleshooting (idempotente por `code`)."""
        if not entries:
            return 0
        with get_connection() as conn, conn.cursor() as cur:
            for entry in entries:
                cur.execute(
                    """
                    INSERT INTO troubleshooting_guide
                        (code, symptom, probable_causes, recommended_actions,
                         priority, target_hours, source, source_url, scrape_mode,
                         run_id, scraped_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
                    ON CONFLICT (code) DO UPDATE SET
                        symptom             = EXCLUDED.symptom,
                        probable_causes     = EXCLUDED.probable_causes,
                        recommended_actions = EXCLUDED.recommended_actions,
                        priority            = EXCLUDED.priority,
                        target_hours        = EXCLUDED.target_hours,
                        source_url          = EXCLUDED.source_url,
                        scrape_mode         = EXCLUDED.scrape_mode,
                        run_id              = EXCLUDED.run_id,
                        scraped_at          = NOW()
                    """,
                    (entry.code, entry.symptom, Jsonb(entry.probable_causes),
                     Jsonb(entry.recommended_actions), entry.priority,
                     entry.target_hours, source, source_url, mode.value,
                     str(run_id)),
                )
            conn.commit()
        return len(entries)

    # ------------------------- leitura do contexto externo -----------------
    def efficiency_minimum(
        self, power_kw: float, poles: int, frequency_hz: int
    ) -> dict[str, Any] | None:
        """Rendimento mínimo normativo para uma combinação potência/polos/frequência.

        Se não houver linha para a frequência pedida (a tabela normativa tem
        lacunas), cai para a mesma potência na outra frequência e sinaliza a
        aproximação — a decisão fica auditável em vez de simplesmente sumir.
        """
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT efficiency_pct, standard, source_url, frequency_hz, power_kw
                FROM efficiency_curve
                WHERE poles = %s AND frequency_hz = %s
                ORDER BY ABS(power_kw - %s) ASC
                LIMIT 1
                """,
                (poles, frequency_hz, power_kw),
            )
            row = _one(cur)
            if row is not None:
                row["approximated"] = float(row["power_kw"]) != float(power_kw)
                return row

            cur.execute(
                """
                SELECT efficiency_pct, standard, source_url, frequency_hz, power_kw
                FROM efficiency_curve
                WHERE poles = %s
                ORDER BY ABS(power_kw - %s) ASC
                LIMIT 1
                """,
                (poles, power_kw),
            )
            row = _one(cur)
            if row is not None:
                row["approximated"] = True
            return row

    def troubleshooting_by_code(self, code: str) -> dict[str, Any] | None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT code, symptom, probable_causes, recommended_actions, "
                "priority, target_hours, source_url "
                "FROM troubleshooting_guide WHERE code = %s",
                (code,),
            )
            return _one(cur)

    def troubleshooting_all(self) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT code, symptom, probable_causes, recommended_actions, "
                "priority, target_hours FROM troubleshooting_guide ORDER BY code"
            )
            return _rows_as_dicts(cur)

    def thermal_classes(self) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT iec_class, old_iec_class, nema_letter, max_hotspot_c, "
                "source_url, scrape_mode, scraped_at "
                "FROM thermal_classes ORDER BY max_hotspot_c"
            )
            return _rows_as_dicts(cur)

    def efficiency_curve(self, poles: int | None = None) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            if poles is None:
                cur.execute(
                    "SELECT power_kw, poles, frequency_hz, efficiency_pct "
                    "FROM efficiency_curve ORDER BY poles, frequency_hz, power_kw"
                )
            else:
                cur.execute(
                    "SELECT power_kw, poles, frequency_hz, efficiency_pct "
                    "FROM efficiency_curve WHERE poles = %s "
                    "ORDER BY frequency_hz, power_kw",
                    (poles,),
                )
            return _rows_as_dicts(cur)

    def catalog(self) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT model, manufacturer, rated_power_kw, poles, frequency_hz, "
                "insulation_class, efficiency_pct, ie_class, temp_alarm_c, "
                "temp_trip_c, vibration_alert_mm_s, vibration_critical_mm_s, "
                "source_url, scrape_mode, scraped_at "
                "FROM motor_catalog ORDER BY model"
            )
            return _rows_as_dicts(cur)

    def scraping_freshness(self) -> list[dict[str, Any]]:
        """Quando cada categoria de dado externo foi coletada e em que modo."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT 'thermal_classes' AS tabela, COUNT(*) AS registros,
                       MAX(scraped_at) AS ultima_coleta, MAX(scrape_mode) AS modo
                FROM thermal_classes
                UNION ALL
                SELECT 'efficiency_curve', COUNT(*), MAX(scraped_at), MAX(scrape_mode)
                FROM efficiency_curve
                UNION ALL
                SELECT 'motor_catalog', COUNT(*), MAX(scraped_at), MAX(scrape_mode)
                FROM motor_catalog
                UNION ALL
                SELECT 'troubleshooting_guide', COUNT(*), MAX(scraped_at), MAX(scrape_mode)
                FROM troubleshooting_guide
                """
            )
            return _rows_as_dicts(cur)

    # =====================================================================
    # PILAR 2 — Ciclo de eventos
    # =====================================================================
    def assets_with_context(self) -> list[dict[str, Any]]:
        """Ativos com o contexto técnico externo já resolvido (v_asset_context)."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM v_asset_context ORDER BY tag")
            return _rows_as_dicts(cur)

    def asset_context(self, tag: str) -> dict[str, Any] | None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM v_asset_context WHERE tag = %s", (tag,))
            return _one(cur)

    def latest_reading(self, tag: str) -> SensorReading | None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT asset_tag, measured_at, temperature_c, vibration_mm_s,
                       current_a, voltage_v, rpm, power_kw
                FROM readings_clean
                WHERE asset_tag = %s
                ORDER BY measured_at DESC
                LIMIT 1
                """,
                (tag,),
            )
            row = _one(cur)
        return SensorReading(**row) if row else None

    def readings_window(self, tag: str, hours: int, limit: int = 2000
                        ) -> list[SensorReading]:
        """Janela histórica usada para calcular baseline e treinar o modelo.

        Sprint 4: com coleta contínua a janela de 7 dias passa de dezenas de
        milhares de leituras por ativo; `limit` mantém as mais recentes, o que
        deixa o tempo do ciclo estável à medida que o histórico cresce.
        """
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM (
                    SELECT asset_tag, measured_at, temperature_c, vibration_mm_s,
                           current_a, voltage_v, rpm, power_kw
                    FROM readings_clean
                    WHERE asset_tag = %s
                      AND measured_at >= NOW() - (%s || ' hours')::interval
                    ORDER BY measured_at DESC
                    LIMIT %s
                ) t ORDER BY measured_at ASC
                """,
                (tag, str(hours), limit),
            )
            rows = _rows_as_dicts(cur)
        return [SensorReading(**row) for row in rows]

    def readings_tail(self, tag: str, limit: int) -> list[SensorReading]:
        """As últimas `limit` leituras do ativo, em ordem cronológica."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM (
                    SELECT asset_tag, measured_at, temperature_c, vibration_mm_s,
                           current_a, voltage_v, rpm, power_kw
                    FROM readings_clean
                    WHERE asset_tag = %s
                    ORDER BY measured_at DESC
                    LIMIT %s
                ) t ORDER BY measured_at ASC
                """,
                (tag, limit),
            )
            rows = _rows_as_dicts(cur)
        return [SensorReading(**row) for row in rows]

    def readings_history_raw(self, tag: str, hours: int = 24) -> list[dict[str, Any]]:
        """Histórico bruto para os gráficos da interface."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT measured_at, temperature_c, vibration_mm_s, current_a,
                       voltage_v, rpm, power_kw, quality_score
                FROM readings_clean
                WHERE asset_tag = %s
                  AND measured_at >= NOW() - (%s || ' hours')::interval
                ORDER BY measured_at ASC
                """,
                (tag, str(hours)),
            )
            return _rows_as_dicts(cur)

    # ------------------------- baseline ------------------------------------
    def upsert_baseline(self, baseline: MetricBaseline, window_hours: int) -> None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO asset_baselines
                    (asset_tag, metric, mean_value, stddev_value, p05_value,
                     p95_value, samples, window_hours, computed_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NOW())
                ON CONFLICT (asset_tag, metric) DO UPDATE SET
                    mean_value   = EXCLUDED.mean_value,
                    stddev_value = EXCLUDED.stddev_value,
                    p05_value    = EXCLUDED.p05_value,
                    p95_value    = EXCLUDED.p95_value,
                    samples      = EXCLUDED.samples,
                    window_hours = EXCLUDED.window_hours,
                    computed_at  = NOW()
                """,
                (baseline.asset_tag, baseline.metric, baseline.mean,
                 baseline.stddev, baseline.p05, baseline.p95, baseline.samples,
                 window_hours),
            )
            conn.commit()

    def baselines(self, tag: str) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT metric, mean_value, stddev_value, p05_value, p95_value, "
                "samples, window_hours, computed_at "
                "FROM asset_baselines WHERE asset_tag = %s ORDER BY metric",
                (tag,),
            )
            return _rows_as_dicts(cur)

    # ------------------------- alertas -------------------------------------
    def insert_alert(self, alert: Alert, asset_id: int | None, run_id: UUID) -> bool:
        """Registra a ocorrência no log histórico. Retorna False se já existia.

        Duas proteções contra duplicidade:
        * UNIQUE (asset_tag, rule_code, detected_at) — reexecutar o ciclo sobre a
          mesma leitura não duplica o evento (Sprint 3);
        * (Sprint 4) se já existe alerta ATIVO da mesma regra no mesmo ativo, a
          condição é a mesma ocorrência em curso: só se atualiza `last_seen_at`
          (e a severidade, se piorou) em vez de abrir outro alerta a cada leitura.
        """
        detected_at = alert.detected_at or datetime.now(timezone.utc)
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, severity FROM alerts WHERE asset_tag = %s "
                "AND rule_code = %s AND status IN ('OPEN','ACKNOWLEDGED') "
                "ORDER BY detected_at DESC LIMIT 1",
                (alert.asset_tag, alert.rule_code),
            )
            active = cur.fetchone()
            if active is not None:
                alert_id, severity = active
                escalated = severity != "CRITICO" and alert.severity.value == "CRITICO"
                if escalated:
                    cur.execute(
                        "UPDATE alerts SET severity = 'CRITICO', message = %s, "
                        "value = %s, limit_value = %s, recommendation = %s, "
                        "status = 'OPEN', last_seen_at = %s WHERE id = %s",
                        (alert.message, alert.value, alert.limit_value,
                         alert.recommendation, detected_at, alert_id),
                    )
                else:
                    cur.execute(
                        "UPDATE alerts SET last_seen_at = GREATEST("
                        "COALESCE(last_seen_at, detected_at), %s) WHERE id = %s",
                        (detected_at, alert_id),
                    )
                conn.commit()
                return escalated

            cur.execute(
                """
                INSERT INTO alerts
                    (asset_id, asset_tag, rule_code, severity, source, metric,
                     value, limit_value, anomaly_score, message, recommendation,
                     context, detected_at, run_id, confirmations, last_seen_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (asset_tag, rule_code, detected_at) DO NOTHING
                RETURNING id
                """,
                (asset_id, alert.asset_tag, alert.rule_code, alert.severity.value,
                 alert.source.value, alert.metric, alert.value, alert.limit_value,
                 alert.anomaly_score, alert.message, alert.recommendation,
                 Jsonb(alert.context), detected_at, str(run_id),
                 alert.confirmations, detected_at),
            )
            inserted = cur.fetchone() is not None
            conn.commit()
            return inserted

    def close_resolved_alerts(self, tag: str, active_codes: list[str]) -> int:
        """Fecha alertas ativos (abertos ou reconhecidos) cuja condição sumiu.

        É o que fecha o ciclo de vida do evento: se a temperatura voltou à
        faixa, o alerta de sobreaquecimento não fica aberto para sempre e o
        status de saúde consegue voltar a NORMAL sozinho.
        """
        reason = "Condição normalizada — não observada nas últimas leituras."
        with get_connection() as conn, conn.cursor() as cur:
            if active_codes:
                cur.execute(
                    "UPDATE alerts SET status = 'CLOSED', closed_at = NOW(), "
                    "closed_by = 'event_bot', close_reason = %s "
                    "WHERE asset_tag = %s AND status IN ('OPEN','ACKNOWLEDGED') "
                    "AND NOT (rule_code = ANY(%s))",
                    (reason, tag, active_codes),
                )
            else:
                cur.execute(
                    "UPDATE alerts SET status = 'CLOSED', closed_at = NOW(), "
                    "closed_by = 'event_bot', close_reason = %s "
                    "WHERE asset_tag = %s AND status IN ('OPEN','ACKNOWLEDGED')",
                    (reason, tag),
                )
            closed = cur.rowcount
            conn.commit()
            return closed

    def active_alert_codes(self, tag: str) -> set[str]:
        """Regras com ocorrência ativa no ativo (para a histerese de fechamento)."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT rule_code FROM alerts WHERE asset_tag = %s "
                "AND status IN ('OPEN','ACKNOWLEDGED')",
                (tag,),
            )
            return {row[0] for row in cur.fetchall()}

    def acknowledge_alert(self, alert_id: int, username: str, note: str | None) -> bool:
        """Operador reconhece a ocorrência (assume o tratamento). Auditável."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE alerts SET status = 'ACKNOWLEDGED', acknowledged_by = %s, "
                "acknowledged_at = NOW(), ack_note = %s "
                "WHERE id = %s AND status = 'OPEN'",
                (username, note, alert_id),
            )
            changed = cur.rowcount == 1
            conn.commit()
            return changed

    def open_alerts(self, tag: str | None = None) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            if tag is None:
                cur.execute("SELECT * FROM v_active_alerts")
            else:
                cur.execute("SELECT * FROM v_active_alerts WHERE asset_tag = %s",
                            (tag,))
            return _rows_as_dicts(cur)

    def alert_history(self, tag: str | None = None, limit: int = 100
                      ) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            base = (
                "SELECT id, asset_tag, rule_code, severity, source, metric, value, "
                "limit_value, message, recommendation, status, confirmations, "
                "detected_at, last_seen_at, acknowledged_by, acknowledged_at, "
                "closed_at, closed_by, close_reason FROM alerts "
            )
            if tag is None:
                cur.execute(base + "ORDER BY detected_at DESC LIMIT %s", (limit,))
            else:
                cur.execute(
                    base + "WHERE asset_tag = %s ORDER BY detected_at DESC LIMIT %s",
                    (tag, limit),
                )
            return _rows_as_dicts(cur)

    # ------------------------- status de saúde -----------------------------
    def current_health(self, tag: str) -> str | None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT health_status FROM assets WHERE tag = %s", (tag,))
            row = cur.fetchone()
            return row[0] if row else None

    def update_health(self, decision: HealthDecision, run_id: UUID) -> bool:
        """Atualiza o status do ativo; historia a transição apenas se mudou.

        Retorna True quando houve mudança de estado (o que a interface destaca).
        """
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, health_status FROM assets WHERE tag = %s",
                (decision.asset_tag,),
            )
            row = cur.fetchone()
            if row is None:
                return False
            asset_id, previous = row
            changed = previous != decision.status.value

            cur.execute(
                "UPDATE assets SET health_status = %s, health_reason = %s, "
                "health_updated_at = NOW() WHERE id = %s",
                (decision.status.value, decision.reason, asset_id),
            )
            if changed:
                cur.execute(
                    """
                    INSERT INTO asset_health_history
                        (asset_id, asset_tag, previous_status, new_status,
                         reason, changed_by, run_id)
                    VALUES (%s,%s,%s,%s,%s,'event_bot',%s)
                    """,
                    (asset_id, decision.asset_tag, previous,
                     decision.status.value, decision.reason, str(run_id)),
                )
            conn.commit()
            return changed

    def health_panel(self) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM v_asset_health")
            return _rows_as_dicts(cur)

    def health_history(self, tag: str | None = None, limit: int = 50
                       ) -> list[dict[str, Any]]:
        with get_connection() as conn, conn.cursor() as cur:
            base = (
                "SELECT asset_tag, previous_status, new_status, reason, "
                "changed_by, changed_at FROM asset_health_history "
            )
            if tag is None:
                cur.execute(base + "ORDER BY changed_at DESC LIMIT %s", (limit,))
            else:
                cur.execute(
                    base + "WHERE asset_tag = %s ORDER BY changed_at DESC LIMIT %s",
                    (tag, limit),
                )
            return _rows_as_dicts(cur)
