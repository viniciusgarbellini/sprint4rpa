"""RPA do ciclo de ocorrências — detecção → confirmação → registro → status.

Fecha o ciclo de ponta a ponta, sem intervenção manual. Para cada ativo:

1. **Baseline** — recalcula o comportamento normal a partir da janela
   histórica de `readings_clean` (persistido em `asset_baselines`).
2. **Detecção** — treina o Isolation Forest do ativo e avalia as últimas N
   leituras (N = `CONFIRM_WINDOW`).
3. **Regras** — cruza cada leitura com o contexto técnico externo coletado por
   scraping (fabricante, IEC 60085, IEC 60034-30).
4. **Confirmação (Sprint 4)** — `rules.confirm` aplica a histerese: abre com
   `CONFIRM_HITS` de N leituras (ou na hora, se romper limite crítico), mantém
   enquanto a condição aparecer e fecha quando sumir de todas.
5. **Registro** — grava cada ocorrência em `alerts` com a recomendação do guia.
6. **Encerramento** — fecha os alertas cuja condição deixou de existir.
7. **Status** — atualiza `assets.health_status` e historia a transição.

Robustez: cada ativo roda isolado em `try/except` — um ativo com dado
corrompido conta como falha e o ciclo segue nos demais. A auditoria em
`execution_logs` é feita pela classe-base `AutomationBot`.
"""

from typing import Any
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.config import settings
from digitaltwin.events import recommender, rules
from digitaltwin.intelligence.detector import AnomalyDetector
from digitaltwin.models import Alert, BotResult, HealthStatus


class EventBot(AutomationBot):
    """Bot RPA que automatiza o ciclo de eventos do Digital Twin."""

    name = "event_bot"

    # ------------------------------------------------------------------ apoio
    def _efficiency_reference(self, context: dict[str, Any]) -> dict[str, Any] | None:
        """Rendimento mínimo normativo aplicável ao ativo."""
        power = context.get("rated_power_kw")
        poles = context.get("poles")
        frequency = context.get("frequency_hz")
        if power is None or poles is None or frequency is None:
            return None
        return self.repo.efficiency_minimum(float(power), int(poles), int(frequency))

    def _register(self, alert: Alert, asset_id: int | None, run_id: UUID) -> bool:
        """Anexa a recomendação (guia externo) e grava a ocorrência."""
        guide = self.repo.troubleshooting_by_code(alert.rule_code)
        recommender.enrich(alert, guide)
        return self.repo.insert_alert(alert, asset_id, run_id)

    # ------------------------------------------------------------- por ativo
    def _process_asset(self, context: dict[str, Any], run_id: UUID, log: Any) -> dict:
        tag = context["tag"]
        asset_id = context.get("asset_id")

        readings = self.repo.readings_window(
            tag, settings.baseline_window_hours, settings.baseline_max_samples
        )
        if not readings:
            log.warning(f"{tag}: sem leituras na janela — ciclo pulado.")
            return {"tag": tag, "skipped": True}

        # 1-2. Baseline + modelo
        detector = AnomalyDetector(tag).fit(readings)
        for item in detector.baselines:
            self.repo.upsert_baseline(item, settings.baseline_window_hours)

        # 3. Regras sobre as últimas N leituras
        efficiency = self._efficiency_reference(context)
        tail = readings[-max(1, settings.confirm_window):]
        evaluations = [
            rules.evaluate(reading, context, detector.evaluate(reading), efficiency)
            for reading in tail
        ]

        # 4. Confirmação / histerese
        active_before = self.repo.active_alert_codes(tag)
        alerts = rules.confirm(evaluations, active_before, settings.confirm_hits)
        missing = rules.missing_context(context)
        if missing:
            log.warning(f"{tag}: contexto externo incompleto ({', '.join(missing)}) "
                        "— regras correspondentes não avaliadas.")

        # 5. Registro (com recomendação)
        new_alerts = sum(self._register(alert, asset_id, run_id) for alert in alerts)

        # 6. Encerramento das ocorrências resolvidas
        closed = self.repo.close_resolved_alerts(tag, sorted({a.rule_code for a in alerts}))

        # 7. Status de saúde
        previous = self.repo.current_health(tag)
        known = {status.value for status in HealthStatus}
        previous_status = HealthStatus(previous) if previous in known else None
        decision = rules.decide_health(tag, alerts, previous_status)
        changed = self.repo.update_health(decision, run_id)

        if changed:
            log.info(f"{tag}: status {previous_status or '—'} → {decision.status.value} "
                     f"({decision.reason})")

        raw_hits = sum(len(found) for found in evaluations)
        return {
            "tag": tag,
            "skipped": False,
            "alerts": len(alerts),
            "new_alerts": new_alerts,
            "closed_alerts": closed,
            "suppressed": max(0, len({a.rule_code for e in evaluations for a in e})
                              - len(alerts)),
            "raw_hits": raw_hits,
            "status": decision.status.value,
            "status_changed": changed,
            "ml_available": detector.ml_available,
        }

    # -------------------------------------------------------------- execute
    def execute(self, run_id: UUID, log: Any) -> BotResult:
        assets = self.repo.assets_with_context()
        result = BotResult(records_in=len(assets))
        totals = {"alertas_ativos": 0, "alertas_novos": 0, "alertas_encerrados": 0,
                  "suprimidos_por_confirmacao": 0, "mudancas_de_status": 0}
        critical: list[str] = []

        for context in assets:
            tag = context.get("tag", "?")
            try:
                summary = self._process_asset(context, run_id, log)
                if summary["skipped"]:
                    result.skipped += 1
                    continue
                result.records_ok += 1
                totals["alertas_ativos"] += summary["alerts"]
                totals["alertas_novos"] += summary["new_alerts"]
                totals["alertas_encerrados"] += summary["closed_alerts"]
                totals["suprimidos_por_confirmacao"] += summary["suppressed"]
                totals["mudancas_de_status"] += int(summary["status_changed"])
                if summary["status"] == HealthStatus.CRITICO_MANUTENCAO.value:
                    critical.append(tag)
            except Exception as exc:
                result.records_failed += 1
                result.last_error = f"{tag}: {type(exc).__name__}: {exc}"
                log.warning(f"Ativo descartado neste ciclo — {result.last_error}")

        result.metadata = {**totals, "ativos_criticos": critical}
        return result
