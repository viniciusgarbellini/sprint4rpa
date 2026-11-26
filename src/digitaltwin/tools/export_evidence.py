"""Exporta as evidências de execução da plataforma para `evidencias/run_<data>/`.

Um arquivo por camada, todos gerados a partir do banco real:

* `camada1_coleta.txt`        — leituras por fonte, qualidade e versões do cadastro;
* `camada2_cadastro.txt`      — ativos ↔ TAG ↔ localização e proveniência da placa;
* `camada3_contexto.txt`      — o que o robô de scraping trouxe, de onde e quando;
* `camada3_ocorrencias.txt`   — alertas (com confirmações, reconhecimento,
                                fechamento) e transições de status;
* `camada4_manutencao.txt`    — ordens de serviço e notificações;
* `kpis.txt`                  — indicadores operacionais;
* `execucoes_rpa.txt`         — auditoria (`execution_logs`) e resumo por bot;
* `SUMMARY.md`                — resumo da rodada.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

from digitaltwin.logger import get_logger
from digitaltwin.repository import Repository

log = get_logger("evidencias")

_ROOT = Path(__file__).resolve().parents[3]
_EVIDENCE_ROOT = _ROOT / "evidencias"


def _table(rows: list[dict[str, Any]], columns: list[str] | None = None,
           width: int = 70) -> str:
    """Tabela de texto alinhada (valores longos truncados em `width`)."""
    if not rows:
        return "(sem registros)\n"
    cols = columns or list(rows[0].keys())

    def cell(value: Any) -> str:
        text = json.dumps(value, ensure_ascii=False, default=str) if isinstance(
            value, (dict, list)) else str(value if value is not None else "")
        text = text.replace("\n", " ")
        return text if len(text) <= width else text[: width - 1] + "…"

    widths = {c: max(len(c), *(len(cell(r.get(c))) for r in rows)) for c in cols}
    header = " | ".join(c.ljust(widths[c]) for c in cols)
    sep = "-+-".join("-" * widths[c] for c in cols)
    body = "\n".join(" | ".join(cell(r.get(c)).ljust(widths[c]) for c in cols) for r in rows)
    return f"{header}\n{sep}\n{body}\n"


def export_all(output_dir: Path | None = None) -> Path:
    repo = Repository()
    target = output_dir or (_EVIDENCE_ROOT / f"run_{date.today().isoformat()}")
    target.mkdir(parents=True, exist_ok=True)

    ingestion = repo.ingestion_summary(hours=24 * 8)
    panel = repo.health_panel()
    freshness = repo.scraping_freshness()
    alerts = repo.alert_history(limit=200)
    transitions = repo.health_history(limit=100)
    orders = repo.work_orders(limit=200)
    notifications = repo.recent_notifications(limit=200)
    kpis = repo.kpis(hours=24)
    executions = repo.recent_executions(limit=60)
    exec_summary = repo.execution_summary(hours=24)

    (target / "camada1_coleta.txt").write_text(
        "== Leituras por fonte (bronze → silver), últimos 8 dias ==\n" + _table(ingestion)
        + "\n== Versões do cadastro MTR-001 (SCD tipo 2) ==\n"
        + _table(repo.asset_registry_history("MTR-001"),
                 ["valid_from", "valid_to", "changed_by", "change_reason"]),
        encoding="utf-8")
    nameplates = []
    for row in panel:
        for item in repo.nameplate_history(row["tag"])[:1]:
            nameplates.append({"tag": row["tag"], **item})
    (target / "camada2_cadastro.txt").write_text(
        "== Ativo ↔ TAG ↔ Localização ==\n"
        + _table([repo.asset_location(r["tag"]) for r in panel],
                 ["tag", "name", "plant_code", "plant_name", "area_code", "area_name"])
        + "\n== Proveniência da extração da placa ==\n" + _table(nameplates),
        encoding="utf-8")
    (target / "camada3_contexto.txt").write_text(
        "== Frescor da coleta externa (web scraping) ==\n" + _table(freshness)
        + "\n== Catálogo do fabricante (limites operacionais) ==\n"
        + _table(repo.catalog(), ["model", "manufacturer", "temp_alarm_c", "temp_trip_c",
                                  "vibration_alert_mm_s", "vibration_critical_mm_s",
                                  "source_url", "scrape_mode"])
        + "\n== Classes térmicas (IEC 60085) ==\n"
        + _table(repo.thermal_classes(), ["iec_class", "old_iec_class", "max_hotspot_c",
                                          "source_url", "scrape_mode"])
        + "\n== Guia de troubleshooting ==\n"
        + _table(repo.troubleshooting_all(), ["code", "priority", "target_hours", "symptom"]),
        encoding="utf-8")
    (target / "camada3_ocorrencias.txt").write_text(
        "== Painel de saúde ==\n"
        + _table(panel, ["tag", "name", "health_status", "open_critical", "open_alerta",
                         "open_info", "open_work_orders", "health_reason"])
        + "\n== Ocorrências (log histórico) ==\n"
        + _table(alerts, ["id", "asset_tag", "rule_code", "severity", "source", "status",
                          "confirmations", "detected_at", "acknowledged_by",
                          "acknowledged_at", "closed_at", "closed_by", "message"])
        + "\n== Transições automáticas de status ==\n" + _table(transitions),
        encoding="utf-8")
    (target / "camada4_manutencao.txt").write_text(
        "== Ordens de serviço ==\n"
        + _table(orders, ["code", "asset_tag", "rule_code", "priority", "status", "origin",
                          "opened_at", "due_at", "started_at", "completed_at",
                          "condition_cleared_at", "within_sla", "assigned_to", "closed_by"])
        + "\n== Notificações (caixa de saída) ==\n"
        + _table(notifications, ["created_at", "event_type", "severity", "asset_tag",
                                 "title", "status", "attempts", "channels"]),
        encoding="utf-8")
    (target / "kpis.txt").write_text(
        "\n".join(f"{k}: {v}" for k, v in kpis.items()) + "\n\n== Ocorrências por regra ==\n"
        + _table(repo.alerts_by_rule(hours=24)), encoding="utf-8")
    (target / "execucoes_rpa.txt").write_text(
        "== Resumo por bot (24 h) ==\n" + _table(exec_summary)
        + "\n== Execuções recentes ==\n"
        + _table(executions, ["bot_name", "started_at", "status", "records_in", "records_ok",
                              "records_failed", "duration_ms", "error_message"]),
        encoding="utf-8")

    critical_ever = sorted({a["asset_tag"] for a in alerts if a["severity"] == "CRITICO"})
    (target / "SUMMARY.md").write_text(f"""# Evidências de execução — versão final (Sprint 4)

Gerado em {date.today().isoformat()} a partir do banco PostgreSQL da execução.

| Camada | Indicador | Valor |
|---|---|---|
| 1 — Coleta | fontes com leituras (8 dias) | **{len(ingestion)}** ({', '.join(r['fonte'] for r in ingestion)}) |
| 1 — Coleta | leituras normalizadas (8 dias) | **{sum(int(r['leituras']) for r in ingestion)}** |
| 2 — Cadastro | ativos com TAG ↔ planta ↔ área | **{sum(1 for r in panel if r.get('plant_name'))}/{len(panel)}** |
| 3 — Contexto | registros técnicos externos | **{sum(int(r['registros'] or 0) for r in freshness)}** |
| 3 — Ocorrências | alertas registrados | **{len(alerts)}** (ativos com crítico: {', '.join(critical_ever) or '—'}) |
| 3 — Ocorrências | transições automáticas de status | **{len(transitions)}** |
| 4 — Manutenção | ordens de serviço abertas automaticamente | **{len(orders)}** |
| 4 — Manutenção | notificações entregues | **{sum(1 for n in notifications if n['status'] == 'SENT')}/{len(notifications)}** |
| KPIs | MTTA (min) · MTTR do alerta (min) · SLA cumprido | **{kpis.get('mtta_min')} · {kpis.get('mttr_alerta_min')} · {kpis.get('sla_pct')} %** |
| Auditoria | execuções de RPA registradas (24 h) | **{sum(int(r['execucoes']) for r in exec_summary)}** em {len(exec_summary)} bots |

Arquivos: `camada1_coleta.txt`, `camada2_cadastro.txt`, `camada3_contexto.txt`,
`camada3_ocorrencias.txt`, `camada4_manutencao.txt`, `kpis.txt`, `execucoes_rpa.txt`
e as linhas do tempo `linha_do_tempo_<TAG>_<falha>.md`.
""", encoding="utf-8")

    log.info(f"Evidências exportadas em {target}")
    return target


if __name__ == "__main__":
    export_all()
