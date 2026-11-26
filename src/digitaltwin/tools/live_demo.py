"""Demonstração ao vivo do ciclo completo, com linha do tempo registrada.

Injeta uma falha progressiva no simulador de sensores e executa, em ciclos,
as RPAs de coleta → ocorrências → manutenção — exatamente o que o orquestrador
faz em produção, só que com cadência acelerada. A cada ciclo registra o que o
sistema decidiu (status do ativo, alertas, OS, notificações). Depois encerra a
falha e acompanha a normalização.

Uso:
    python -m digitaltwin.tools.live_demo MTR-001 sobreaquecimento [ciclos] [intervalo_s]

Gera `evidencias/<pasta>/linha_do_tempo_<tag>_<modo>.md` (evidência para a
documentação da Sprint 4).
"""

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from digitaltwin.events.bot import EventBot
from digitaltwin.ingestion.sensor_bot import SensorBot
from digitaltwin.maintenance.bot import MaintenanceBot
from digitaltwin.repository import Repository
from digitaltwin.tools.faults import clear_fault, inject_fault

_ROOT = Path(__file__).resolve().parents[3]


def _snapshot(repo: Repository, tag: str) -> dict:
    latest = repo.latest_reading(tag)
    alerts = repo.open_alerts(tag)
    orders = repo.work_orders(status=["ABERTA", "EM_ANDAMENTO"], tag=tag)
    return {
        "status": repo.current_health(tag),
        "temp": latest.temperature_c if latest else None,
        "vib": latest.vibration_mm_s if latest else None,
        "corr": latest.current_a if latest else None,
        "tensao": latest.voltage_v if latest else None,
        "rpm": latest.rpm if latest else None,
        "alertas": ", ".join(f"{a['severity']}:{a['rule_code']}" for a in alerts) or "—",
        "os": ", ".join(f"{o['code']}({o['priority']})" for o in orders) or "—",
    }


def run(tag: str, mode: str, cycles: int = 10, interval: float = 4.0,
        recovery_cycles: int = 5, out_dir: Path | None = None,
        operator: bool = True) -> Path:
    repo = Repository()
    sensor, events, maintenance = SensorBot(repo=repo), EventBot(repo), MaintenanceBot(repo)
    rows: list[str] = []
    t0 = time.perf_counter()

    actions: list[str] = []

    def operator_actions() -> None:
        """Simula a equipe: operador reconhece o alerta; técnico assume a OS."""
        if not operator:
            return
        for alert in repo.open_alerts(tag):
            if alert["status"] == "OPEN" and repo.acknowledge_alert(
                    alert["id"], "operador", "Ciente — equipe de manutenção acionada."):
                actions.append(f"operador reconheceu o alerta #{alert['id']} "
                               f"({alert['rule_code']})")
        for order in repo.work_orders(status=["ABERTA"], tag=tag):
            if repo.start_work_order(order["code"], "tecnico"):
                actions.append(f"tecnico iniciou a {order['code']}")

    def cycle(phase: str, index: int) -> None:
        time.sleep(interval)
        sensor.run()
        events.run()
        maint = maintenance.run()
        operator_actions()
        snap = _snapshot(repo, tag)
        fmt = lambda v, d=1: "—" if v is None else f"{float(v):.{d}f}"  # noqa: E731
        rows.append(
            f"| {phase} {index} | {time.perf_counter() - t0:5.0f} s | {snap['status']} | "
            f"{fmt(snap['temp'])} | {fmt(snap['vib'], 2)} | {fmt(snap['corr'])} | "
            f"{fmt(snap['tensao'], 0)} | {snap['rpm'] or '—'} | {snap['alertas']} | "
            f"{snap['os']} | {sum(maint.get('notificacoes_entregues', {}).values())} |"
        )
        print(rows[-1], flush=True)

    started = datetime.now(timezone.utc)
    description = inject_fault(tag, mode)["descricao"]
    for i in range(1, cycles + 1):
        cycle("falha", i)
    clear_fault(tag)
    for i in range(1, recovery_cycles + 1):
        cycle("normal", i)
    if operator:
        for order in repo.work_orders(status=["ABERTA", "EM_ANDAMENTO"], tag=tag):
            note = (f"Causa tratada ({mode}); leituras normalizadas e confirmadas em campo.")
            if repo.complete_work_order(order["code"], "tecnico", note):
                actions.append(f"tecnico concluiu a {order['code']}: {note}")
    actions_md = "\n".join(f"- {item}" for item in actions) or "- (sem ações manuais)"

    notifications = [n for n in repo.recent_notifications(100)
                     if n["asset_tag"] == tag and n["created_at"] >= started]
    target = out_dir or (_ROOT / "evidencias" / f"run_{started:%Y-%m-%d}")
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"linha_do_tempo_{tag}_{mode}.md"
    notif_lines = "\n".join(
        f"| {n['created_at']:%H:%M:%S} | {n['event_type']} | {n['severity']} | "
        f"{n['title']} | {n['status']} |" for n in reversed(notifications)
    ) or "| — | — | — | — | — |"
    path.write_text(
        f"""# Linha do tempo — falha `{mode}` em {tag}

Execução real em {started:%d/%m/%Y %H:%M} UTC, gerada por
`python -m digitaltwin.tools.live_demo {tag} {mode} {cycles} {interval:g}`.

**Falha injetada no simulador de sensores:** {description}.
Nenhuma escrita direta em `alerts`, `assets` ou `work_orders`: o dado percorre
sensor → `sensor_bot` → normalização SI → `readings_clean` → `event_bot`
(regras + baseline + Isolation Forest + confirmação) → `maintenance_bot` (OS +
notificações). Cadência acelerada: um ciclo a cada {interval:g} s.

| Ciclo | Tempo | Status do ativo | Temp (°C) | Vib (mm/s) | Corrente (A) | Tensão (V) | RPM | Alertas ativos | OS ativas | Notif. entregues |
|---|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(rows)}

## Ações da equipe (via repositório, como a interface faz)

{actions_md}

## Notificações geradas neste cenário

| Hora (UTC) | Evento | Severidade | Título | Entrega |
|---|---|---|---|---|
{notif_lines}
""",
        encoding="utf-8",
    )
    print(f"\nLinha do tempo gravada em {path}")
    return path


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2:
        print(__doc__)
        sys.exit(1)
    run(args[0].upper(), args[1], int(args[2]) if len(args) > 2 else 10,
        float(args[3]) if len(args) > 3 else 4.0)
