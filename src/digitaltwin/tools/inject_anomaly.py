"""Injeta (e reverte) um desvio direto na camada silver — modo sem simulador.

Herdado da Sprint 3 para demonstrar o ciclo quando os simuladores não estão no
ar (ex.: avaliação local). Com a stack completa, prefira `main fault`, que
injeta a falha no equipamento simulado e percorre o pipeline inteiro.

Ajuste da Sprint 4: com a confirmação de ocorrências (histerese), uma leitura
isolada só abre alerta se romper limite CRÍTICO; por isso a ferramenta grava
`CONFIRM_WINDOW` leituras seguidas do perfil pedido — como um desvio que
persiste de verdade. Nada é escrito em `alerts`, `assets.health_status` ou
`work_orders`: quem detecta e decide continua sendo a automação.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from psycopg.types.json import Jsonb

from digitaltwin.config import settings
from digitaltwin.db import get_connection
from digitaltwin.logger import get_logger

log = get_logger("inject_anomaly")

DEFAULT_TAG = "MTR-001"

PROFILES = {
    "critico": dict(temperatura=105.0, vibracao=8.6, fator_corrente=1.35,
                    fator_tensao=1.00, fator_rotacao=0.94, fator_potencia=1.05),
    "alerta": dict(temperatura=86.0, vibracao=5.2, fator_corrente=1.05,
                   fator_tensao=1.00, fator_rotacao=0.98, fator_potencia=0.95),
    "normal": dict(temperatura=59.0, vibracao=2.3, fator_corrente=0.78,
                   fator_tensao=1.00, fator_rotacao=1.00, fator_potencia=0.70),
}


def write_readings(tag: str, profile: str, count: int | None = None) -> list[datetime]:
    """Grava `count` leituras consecutivas do perfil (1 s de intervalo)."""
    spec = PROFILES[profile]
    total = count or max(1, settings.confirm_window)
    base = datetime.now(timezone.utc) - timedelta(seconds=total)
    stamps: list[datetime] = []

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, rated_current_a, rated_voltage_v, rated_rpm, "
                        "rated_power_kw FROM assets WHERE tag = %s", (tag,))
            row = cur.fetchone()
        if row is None:
            raise ValueError(f"Ativo {tag!r} não existe. Rode 'python -m digitaltwin.main seed'.")
        asset_id, current, voltage, rpm, power = (row[0], *(float(v or 0) for v in row[1:]))

        for index in range(total):
            measured_at = base + timedelta(seconds=index + 1)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO readings_raw (asset_tag, source, source_id, payload, "
                    "received_at, run_id) VALUES (%s,'manual',%s,%s,%s,%s) RETURNING id",
                    (tag, f"inject:{tag}:{measured_at.isoformat()}",
                     Jsonb({"tag": tag, "perfil": profile, "origem": "inject_anomaly"}),
                     measured_at, str(uuid4())),
                )
                raw_id = cur.fetchone()[0]
                cur.execute(
                    "INSERT INTO readings_clean (raw_id, asset_id, asset_tag, measured_at, "
                    "temperature_c, vibration_mm_s, current_a, voltage_v, rpm, power_kw, "
                    "quality_score, flags) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (raw_id, asset_id, tag, measured_at, spec["temperatura"],
                     spec["vibracao"], current * spec["fator_corrente"],
                     voltage * spec["fator_tensao"], int(rpm * spec["fator_rotacao"]),
                     power * spec["fator_potencia"], 0.99,
                     Jsonb({"perfil_injetado": profile})),
                )
            stamps.append(measured_at)
        conn.commit()
    log.info(f"{total} leitura(s) '{profile}' gravada(s) para {tag}.")
    return stamps


def inject(tag: str | None = None, profile: str = "critico") -> None:
    from digitaltwin.events.bot import EventBot
    from digitaltwin.maintenance.bot import MaintenanceBot
    from digitaltwin.repository import Repository

    target = (tag or DEFAULT_TAG).upper()
    if profile not in PROFILES:
        raise ValueError(f"Perfil inválido: {profile!r}. Use: {list(PROFILES)}")
    write_readings(target, profile)
    log.info(f"Eventos: {EventBot().run()}")
    log.info(f"Manutenção: {MaintenanceBot().run()}")

    repo = Repository()
    log.info(f"Status atual de {target}: {repo.current_health(target)}")
    for alert in repo.open_alerts(target):
        log.info(f"  [{alert['severity']}] {alert['rule_code']}: {alert['message']} "
                 f"(OS: {alert.get('work_order') or '—'})")


def normalize(tag: str | None = None) -> None:
    inject(tag, profile="normal")
