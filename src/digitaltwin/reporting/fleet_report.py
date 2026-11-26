"""Relatório da frota — gerado pela RPA de relatório (diário, 06:00 UTC).

Produz dois arquivos em `reports/`:

* `relatorio_frota_<data>.html` — página autocontida (sem dependências
  externas) para enviar por e-mail ou anexar ao turno: KPIs, saúde por ativo,
  ocorrências ativas, OS em aberto e saúde das automações;
* `relatorio_frota_<data>.json` — os mesmos números, para integração.

É a "passagem de turno" automatizada: o supervisor recebe o resumo sem abrir o
painel.
"""

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.config import settings
from digitaltwin.models import BotResult

_STATUS = {
    "OPERACAO_NORMAL": ("Operação Normal", "#1a7f37"),
    "ALERTA": ("Alerta", "#9a6700"),
    "CRITICO_MANUTENCAO": ("Crítico / Manutenção", "#cf222e"),
}


def _cell(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y %H:%M")
    return html.escape(str(value))


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> str:
    if not rows:
        return "<p class='empty'>Nada a reportar.</p>"
    head = "".join(f"<th>{html.escape(label)}</th>" for _, label in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, _ in columns) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def collect(repo: Any, hours: int = 24) -> dict[str, Any]:
    """Reúne os dados do relatório (separado da renderização, para testar)."""
    return {
        "gerado_em": datetime.now(timezone.utc),
        "janela_horas": hours,
        "kpis": repo.kpis(hours=hours),
        "saude": repo.health_panel(),
        "alertas_ativos": repo.open_alerts(),
        "os_ativas": repo.work_orders(status=["ABERTA", "EM_ANDAMENTO"]),
        "automacoes": repo.execution_summary(hours=hours),
        "coleta": repo.ingestion_summary(hours=hours),
    }


def render_html(data: dict[str, Any]) -> str:
    kpis = data["kpis"]
    counts = {key: 0 for key in _STATUS}
    for row in data["saude"]:
        counts[row["health_status"]] = counts.get(row["health_status"], 0) + 1

    cards = "".join(
        f"<div class='card'><span>{label}</span><strong style='color:{color}'>"
        f"{counts.get(key, 0)}</strong></div>"
        for key, (label, color) in _STATUS.items()
    )
    kpi_items = [
        ("Ocorrências na janela", kpis.get("alertas")),
        ("Críticas", kpis.get("criticos")),
        ("MTTA (min)", kpis.get("mtta_min")),
        ("MTTR do alerta (min)", kpis.get("mttr_alerta_min")),
        ("OS abertas na janela", kpis.get("os_abertas_periodo")),
        ("OS atrasadas agora", kpis.get("os_atrasadas")),
        ("SLA cumprido (%)", kpis.get("sla_pct")),
        ("Notificações entregues", kpis.get("notif_enviadas")),
    ]
    kpi_html = "".join(
        f"<div class='kpi'><span>{label}</span><strong>{_cell(value)}</strong></div>"
        for label, value in kpi_items
    )
    for row in data["saude"]:
        row["estado"] = _STATUS.get(row["health_status"], (row["health_status"], ""))[0]

    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Relatório da frota — {data['gerado_em']:%d/%m/%Y}</title>
<style>
 body{{font-family:system-ui,Segoe UI,Roboto,sans-serif;margin:32px;color:#1f2328;max-width:1100px}}
 h1{{margin:0 0 4px}} h2{{margin-top:32px;border-bottom:1px solid #d0d7de;padding-bottom:4px}}
 .muted{{color:#656d76}} .row{{display:flex;gap:12px;flex-wrap:wrap}}
 .card,.kpi{{border:1px solid #d0d7de;border-radius:8px;padding:12px 16px;min-width:150px}}
 .card span,.kpi span{{display:block;font-size:13px;color:#656d76}}
 .card strong{{font-size:28px}} .kpi strong{{font-size:20px}}
 table{{border-collapse:collapse;width:100%;font-size:13px}}
 th,td{{border-bottom:1px solid #d0d7de;padding:6px 8px;text-align:left;vertical-align:top}}
 th{{background:#f6f8fa}} .empty{{color:#656d76;font-style:italic}}
</style></head><body>
<h1>Relatório da frota de motores</h1>
<p class="muted">Gerado automaticamente em {data['gerado_em']:%d/%m/%Y %H:%M} UTC ·
janela de {data['janela_horas']} h · Digital Twin de motores industriais</p>
<h2>Saúde dos ativos</h2><div class="row">{cards}</div>
<h2>Indicadores</h2><div class="row">{kpi_html}</div>
<h2>Ativos</h2>
{_table(data['saude'], [('tag', 'TAG'), ('name', 'Ativo'), ('plant_name', 'Planta'),
                        ('area_name', 'Área'), ('estado', 'Estado'),
                        ('health_reason', 'Motivo'), ('open_work_orders', 'OS ativas'),
                        ('last_reading_at', 'Última leitura')])}
<h2>Ocorrências ativas</h2>
{_table(data['alertas_ativos'], [('asset_tag', 'TAG'), ('severity', 'Severidade'),
                                 ('rule_code', 'Regra'), ('message', 'Detecção'),
                                 ('status', 'Status'), ('acknowledged_by', 'Reconhecido por'),
                                 ('work_order', 'OS')])}
<h2>Ordens de serviço em aberto</h2>
{_table(data['os_ativas'], [('code', 'OS'), ('asset_tag', 'TAG'), ('priority', 'Prioridade'),
                            ('status', 'Status'), ('title', 'Título'), ('due_at', 'Prazo'),
                            ('overdue', 'Atrasada'), ('assigned_to', 'Responsável')])}
<h2>Automações (RPA) na janela</h2>
{_table(data['automacoes'], [('bot_name', 'Bot'), ('execucoes', 'Execuções'),
                             ('sucesso', 'Sucesso'), ('parcial', 'Parcial'), ('falha', 'Falha'),
                             ('registros_ok', 'Registros OK'),
                             ('duracao_media_ms', 'Duração média (ms)')])}
<h2>Coleta por fonte</h2>
{_table(data['coleta'], [('fonte', 'Fonte'), ('leituras', 'Leituras'),
                         ('qualidade_media', 'Qualidade média'), ('com_flags', 'Com flags'),
                         ('ultima_recepcao', 'Última recepção')])}
</body></html>"""


class ReportBot(AutomationBot):
    """RPA que gera o relatório diário da frota em HTML e JSON."""

    name = "report_bot"

    def __init__(self, repo: Any = None, folder: Path | None = None, hours: int = 24) -> None:
        super().__init__(repo)
        self.folder = Path(folder or settings.reports_folder)
        self.hours = hours

    def execute(self, run_id: UUID, log: Any) -> BotResult:
        data = collect(self.repo, self.hours)
        self.folder.mkdir(parents=True, exist_ok=True)
        stamp = data["gerado_em"].strftime("%Y-%m-%d")
        html_path = self.folder / f"relatorio_frota_{stamp}.html"
        json_path = self.folder / f"relatorio_frota_{stamp}.json"
        html_path.write_text(render_html(data), encoding="utf-8")
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str),
                             encoding="utf-8")
        log.info(f"Relatório gerado: {html_path}")
        return BotResult(records_in=1, records_ok=1,
                         metadata={"html": str(html_path), "json": str(json_path)})
