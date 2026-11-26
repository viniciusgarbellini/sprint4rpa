"""Motor de regras — cruza a leitura do sensor com o contexto técnico externo.

Este é o ponto onde os dois pilares se encontram: os **limites** vieram do web
scraping (catálogo do fabricante, IEC 60085, IEC 60034-30) e os **valores**
vieram dos sensores (`readings_clean`, Sprint 1). A regra é a função que
transforma esse cruzamento em uma ocorrência operacional.

Cada regra emite um `rule_code` que é **exatamente** o código do guia de
troubleshooting coletado do portal. É essa chave que permite ao recomendador
anexar as ações iniciais de manutenção sem nenhum `if` hard-coded.

| `rule_code`            | Origem do limite                        | Severidade |
|------------------------|-----------------------------------------|------------|
| `SOBREAQUECIMENTO`     | catálogo (alarme/trip) + IEC 60085      | ALERTA / CRITICO |
| `VIBRACAO_EXCESSIVA`   | catálogo (zonas ISO 10816-3)            | ALERTA / CRITICO |
| `CORRENTE_ELEVADA`     | placa (Sprint 2) × fator de serviço     | ALERTA / CRITICO |
| `TENSAO_FORA_DE_FAIXA` | catálogo (tolerância IEC 60034-1)       | ALERTA |
| `COMPORTAMENTO_ANOMALO`| modelo ML + baseline do próprio ativo   | ALERTA |
| `BAIXO_RENDIMENTO`     | curva IEC 60034-30 (IE3)                | INFO |

Regra sem limite de referência **não dispara**: é preferível não alertar a
alertar contra um valor inventado. A ausência fica registrada no contexto do
ciclo e visível na interface como "contexto externo incompleto".
"""

from typing import Any

from digitaltwin.logger import get_logger
from digitaltwin.models import (
    Alert,
    AlertSource,
    AnomalyVerdict,
    HealthDecision,
    HealthStatus,
    SensorReading,
    Severity,
)

log = get_logger("rules")


def _number(value: Any) -> float | None:
    """Converte com segurança valores vindos do banco (Decimal, str, None)."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# =============================================================================
# Regras individuais
# =============================================================================
def _rule_temperature(
    reading: SensorReading, context: dict[str, Any]
) -> Alert | None:
    """Temperatura contra os limites do fabricante e da classe de isolamento."""
    value = _number(reading.temperature_c)
    if value is None:
        return None

    alarm = _number(context.get("temp_alarm_c"))
    trip = _number(context.get("temp_trip_c"))
    insulation_limit = _number(context.get("insulation_limit_c"))
    insulation_class = context.get("insulation_class")

    # O limite da classe de isolamento (IEC 60085) é o teto absoluto; o trip do
    # fabricante é o limite prático. Vale o menor dos dois que estiver definido.
    hard_limits = [limit for limit in (trip, insulation_limit) if limit is not None]
    hard_limit = min(hard_limits) if hard_limits else None

    if hard_limit is not None and value >= hard_limit:
        origem = (
            "limite de desligamento do fabricante"
            if trip is not None and hard_limit == trip
            else f"limite da classe de isolamento {insulation_class} (IEC 60085)"
        )
        return Alert(
            asset_tag=reading.asset_tag,
            rule_code="SOBREAQUECIMENTO",
            severity=Severity.CRITICO,
            source=AlertSource.RULE,
            metric="temperature_c",
            value=value,
            limit_value=hard_limit,
            detected_at=reading.measured_at,
            message=(
                f"Temperatura {value:.1f} °C atingiu o {origem} "
                f"({hard_limit:.1f} °C)."
            ),
            context={
                "temp_alarm_c": alarm,
                "temp_trip_c": trip,
                "insulation_class": insulation_class,
                "insulation_limit_c": insulation_limit,
                "referencia": origem,
            },
        )

    if alarm is not None and value >= alarm:
        return Alert(
            asset_tag=reading.asset_tag,
            rule_code="SOBREAQUECIMENTO",
            severity=Severity.ALERTA,
            source=AlertSource.RULE,
            metric="temperature_c",
            value=value,
            limit_value=alarm,
            detected_at=reading.measured_at,
            message=(
                f"Temperatura {value:.1f} °C acima do limite de alarme do "
                f"fabricante ({alarm:.1f} °C)."
            ),
            context={
                "temp_alarm_c": alarm,
                "temp_trip_c": trip,
                "insulation_class": insulation_class,
                "insulation_limit_c": insulation_limit,
            },
        )
    return None


def _rule_vibration(reading: SensorReading, context: dict[str, Any]) -> Alert | None:
    """Vibração global contra as zonas admissíveis do catálogo (ISO 10816-3)."""
    value = _number(reading.vibration_mm_s)
    if value is None:
        return None

    alert_limit = _number(context.get("vibration_alert_mm_s"))
    critical_limit = _number(context.get("vibration_critical_mm_s"))
    criteria = context.get("vibration_criteria")

    if critical_limit is not None and value > critical_limit:
        return Alert(
            asset_tag=reading.asset_tag,
            rule_code="VIBRACAO_EXCESSIVA",
            severity=Severity.CRITICO,
            source=AlertSource.RULE,
            metric="vibration_mm_s",
            value=value,
            limit_value=critical_limit,
            detected_at=reading.measured_at,
            message=(
                f"Vibração {value:.2f} mm/s na zona de dano "
                f"(> {critical_limit:.2f} mm/s)."
            ),
            context={"criterio": criteria, "limite_alerta": alert_limit},
        )

    if alert_limit is not None and value > alert_limit:
        return Alert(
            asset_tag=reading.asset_tag,
            rule_code="VIBRACAO_EXCESSIVA",
            severity=Severity.ALERTA,
            source=AlertSource.RULE,
            metric="vibration_mm_s",
            value=value,
            limit_value=alert_limit,
            detected_at=reading.measured_at,
            message=(
                f"Vibração {value:.2f} mm/s fora da zona de operação irrestrita "
                f"(> {alert_limit:.2f} mm/s)."
            ),
            context={"criterio": criteria, "limite_critico": critical_limit},
        )
    return None


def _rule_current(reading: SensorReading, context: dict[str, Any]) -> Alert | None:
    """Corrente contra a nominal da placa multiplicada pelo fator de serviço."""
    value = _number(reading.current_a)
    rated = _number(context.get("rated_current_a"))
    if value is None or rated is None or rated <= 0:
        return None

    service_factor = _number(context.get("service_factor")) or 1.0
    alert_limit = rated * service_factor
    critical_limit = rated * (service_factor + 0.15)

    if value > critical_limit:
        return Alert(
            asset_tag=reading.asset_tag,
            rule_code="CORRENTE_ELEVADA",
            severity=Severity.CRITICO,
            source=AlertSource.RULE,
            metric="current_a",
            value=value,
            limit_value=critical_limit,
            detected_at=reading.measured_at,
            message=(
                f"Corrente {value:.1f} A muito acima da nominal "
                f"({rated:.1f} A × {service_factor:.2f} de fator de serviço)."
            ),
            context={"rated_current_a": rated, "service_factor": service_factor},
        )

    if value > alert_limit:
        return Alert(
            asset_tag=reading.asset_tag,
            rule_code="CORRENTE_ELEVADA",
            severity=Severity.ALERTA,
            source=AlertSource.RULE,
            metric="current_a",
            value=value,
            limit_value=alert_limit,
            detected_at=reading.measured_at,
            message=(
                f"Corrente {value:.1f} A acima do admissível "
                f"({alert_limit:.1f} A = {rated:.1f} A × {service_factor:.2f})."
            ),
            context={"rated_current_a": rated, "service_factor": service_factor},
        )
    return None


def _rule_voltage(reading: SensorReading, context: dict[str, Any]) -> Alert | None:
    """Tensão fora da faixa de tolerância declarada pelo fabricante."""
    value = _number(reading.voltage_v)
    rated = _number(context.get("rated_voltage_v"))
    tolerance = _number(context.get("voltage_tolerance_pct"))
    if value is None or rated is None or rated <= 0 or tolerance is None:
        return None

    lower = rated * (1 - tolerance / 100)
    upper = rated * (1 + tolerance / 100)
    if lower <= value <= upper:
        return None

    limit = lower if value < lower else upper
    sentido = "abaixo" if value < lower else "acima"
    return Alert(
        asset_tag=reading.asset_tag,
        rule_code="TENSAO_FORA_DE_FAIXA",
        severity=Severity.ALERTA,
        source=AlertSource.RULE,
        metric="voltage_v",
        value=value,
        limit_value=limit,
        detected_at=reading.measured_at,
        message=(
            f"Tensão {value:.0f} V {sentido} da faixa admissível "
            f"({lower:.0f}–{upper:.0f} V, ±{tolerance:.0f}%)."
        ),
        context={"rated_voltage_v": rated, "tolerancia_pct": tolerance,
                 "faixa": [round(lower, 1), round(upper, 1)]},
    )


def _rule_anomaly(
    reading: SensorReading, verdict: AnomalyVerdict
) -> Alert | None:
    """Desvio de comportamento reportado pelo modelo / baseline do ativo."""
    if not verdict.is_anomaly:
        return None

    worst = verdict.worst_metric
    zscore = verdict.deviations.get(worst) if worst else None
    origem = AlertSource.ML if verdict.ml_available else AlertSource.BASELINE

    detalhe = (
        f"maior desvio em {worst} (z={zscore:+.2f})"
        if worst is not None and zscore is not None
        else "desvio multivariado sem métrica dominante"
    )
    return Alert(
        asset_tag=reading.asset_tag,
        rule_code="COMPORTAMENTO_ANOMALO",
        severity=Severity.ALERTA,
        source=origem,
        metric=worst,
        value=reading.as_metrics().get(worst) if worst else None,
        anomaly_score=verdict.ml_score,
        detected_at=reading.measured_at,
        message=(
            f"Comportamento fora do padrão histórico do ativo — {detalhe}."
        ),
        context={
            "deviations": verdict.deviations,
            "ml_score": verdict.ml_score,
            "ml_available": verdict.ml_available,
            "detalhe": verdict.detail,
        },
    )


def _rule_efficiency(
    reading: SensorReading,
    context: dict[str, Any],
    efficiency_reference: dict[str, Any] | None,
) -> Alert | None:
    """Rendimento declarado abaixo do mínimo normativo IE3 (IEC 60034-30).

    É uma constatação de eficiência energética, não uma falha operacional:
    entra como INFO e por isso **não** leva o ativo a ALERTA/CRÍTICO.
    """
    declared = _number(context.get("efficiency_pct"))
    if declared is None or efficiency_reference is None:
        return None

    minimum = _number(efficiency_reference.get("efficiency_pct"))
    if minimum is None or declared >= minimum:
        return None

    return Alert(
        asset_tag=reading.asset_tag,
        rule_code="BAIXO_RENDIMENTO",
        severity=Severity.INFO,
        source=AlertSource.RULE,
        metric="efficiency_pct",
        value=declared,
        limit_value=minimum,
        detected_at=reading.measured_at,
        message=(
            f"Rendimento declarado {declared:.1f}% abaixo do mínimo IE3 de "
            f"{minimum:.1f}% para {context.get('rated_power_kw')} kW / "
            f"{context.get('poles')} polos "
            f"({efficiency_reference.get('frequency_hz')} Hz)."
        ),
        context={
            "classe_declarada": context.get("ie_class"),
            "referencia": efficiency_reference.get("standard"),
            "referencia_url": efficiency_reference.get("source_url"),
            "aproximado": efficiency_reference.get("approximated", False),
        },
    )


# =============================================================================
# Avaliação completa
# =============================================================================
def missing_context(context: dict[str, Any]) -> list[str]:
    """Limites externos ausentes — explica por que uma regra não foi avaliada."""
    required = {
        "temp_alarm_c": "limite de temperatura (catálogo)",
        "vibration_alert_mm_s": "limite de vibração (catálogo)",
        "voltage_tolerance_pct": "tolerância de tensão (catálogo)",
        "insulation_limit_c": "limite da classe de isolamento (IEC 60085)",
    }
    return [label for field, label in required.items() if context.get(field) is None]


def evaluate(
    reading: SensorReading,
    context: dict[str, Any],
    verdict: AnomalyVerdict,
    efficiency_reference: dict[str, Any] | None = None,
) -> list[Alert]:
    """Aplica todas as regras a uma leitura e devolve as ocorrências detectadas.

    Cada regra roda isolada: uma regra que falhe (dado inesperado vindo do
    banco) não impede a avaliação das demais.
    """
    checks = (
        ("temperatura", lambda: _rule_temperature(reading, context)),
        ("vibracao", lambda: _rule_vibration(reading, context)),
        ("corrente", lambda: _rule_current(reading, context)),
        ("tensao", lambda: _rule_voltage(reading, context)),
        ("anomalia", lambda: _rule_anomaly(reading, verdict)),
        ("rendimento", lambda: _rule_efficiency(reading, context, efficiency_reference)),
    )

    alerts: list[Alert] = []
    for name, check in checks:
        try:
            alert = check()
        except Exception as exc:
            log.warning(
                f"{reading.asset_tag}: regra '{name}' falhou "
                f"({type(exc).__name__}: {exc}) — demais regras seguem."
            )
            continue
        if alert is not None:
            alerts.append(alert)

    severity_order = {Severity.CRITICO: 0, Severity.ALERTA: 1, Severity.INFO: 2}
    return sorted(alerts, key=lambda a: severity_order[a.severity])


# =============================================================================
# Política de status de saúde do ativo
# =============================================================================
def decide_health(
    asset_tag: str,
    alerts: list[Alert],
    previous_status: HealthStatus | None = None,
) -> HealthDecision:
    """Traduz as ocorrências ativas no estado de saúde exibido na interface.

    Política (a mesma citada no enunciado):

    * qualquer ocorrência **CRITICO** → ``CRITICO_MANUTENCAO``;
    * senão, qualquer **ALERTA**      → ``ALERTA``;
    * senão                            → ``OPERACAO_NORMAL``.

    Ocorrências **INFO** (ex.: rendimento abaixo do mínimo normativo) são
    registradas no histórico mas NÃO degradam o status: são constatações de
    eficiência, não condição de falha.
    """
    criticos = [a for a in alerts if a.severity is Severity.CRITICO]
    alertas = [a for a in alerts if a.severity is Severity.ALERTA]

    if criticos:
        status = HealthStatus.CRITICO_MANUTENCAO
        reason = (
            f"{len(criticos)} ocorrência(s) crítica(s): "
            + "; ".join(sorted({a.rule_code for a in criticos}))
        )
    elif alertas:
        status = HealthStatus.ALERTA
        reason = (
            f"{len(alertas)} desvio(s) em alerta: "
            + "; ".join(sorted({a.rule_code for a in alertas}))
        )
    else:
        status = HealthStatus.OPERACAO_NORMAL
        reason = "Todas as métricas dentro dos limites técnicos e do baseline."

    return HealthDecision(
        asset_tag=asset_tag,
        status=status,
        previous_status=previous_status,
        reason=reason,
        alerts=alerts,
    )


# =============================================================================
# Confirmação de ocorrências — histerese (Sprint 4)
# =============================================================================
def confirm(
    evaluations: list[list[Alert]],
    already_active: set[str],
    hits: int,
) -> list[Alert]:
    """Decide quais ocorrências valem, olhando as últimas N leituras.

    Na Sprint 3 o ciclo avaliava só a leitura mais recente — aceitável com dados
    estáticos de demonstração, mas com coleta contínua isso faz o alerta
    "piscar": uma leitura ruidosa abre, a seguinte fecha, a outra abre de novo,
    e cada abertura viraria uma notificação e uma OS. A política agora é:

    * **abre** se a condição aparece em pelo menos `hits` das leituras da
      janela (ex.: 2 de 3) — um pico isolado não basta;
    * **abre na hora** se a leitura mais recente rompe um limite CRÍTICO de
      regra (desligamento do fabricante / zona de dano): segurança acima de
      ruído, sem esperar confirmação;
    * **continua aberta** enquanto aparecer em ao menos uma leitura da janela
      (histerese) e **fecha** só quando some de todas.

    `evaluations[i]` são os alertas da i-ésima leitura (ordem cronológica; a
    última é a mais recente). Devolve um alerta por regra, o da ocorrência mais
    recente, com `confirmations` preenchido.
    """
    if not evaluations:
        return []

    required = max(1, min(hits, len(evaluations)))
    latest_codes = {alert.rule_code: alert for alert in evaluations[-1]}

    occurrences: dict[str, list[Alert]] = {}
    for reading_alerts in evaluations:
        for alert in reading_alerts:
            occurrences.setdefault(alert.rule_code, []).append(alert)

    confirmed: list[Alert] = []
    for code, found in occurrences.items():
        most_recent = found[-1]
        immediate = (
            code in latest_codes
            and latest_codes[code].severity is Severity.CRITICO
            and latest_codes[code].source is AlertSource.RULE
        )
        if immediate or len(found) >= required or code in already_active:
            chosen = latest_codes.get(code, most_recent)
            confirmed.append(chosen.model_copy(update={"confirmations": len(found)}))

    severity_order = {Severity.CRITICO: 0, Severity.ALERTA: 1, Severity.INFO: 2}
    return sorted(confirmed, key=lambda a: severity_order[a.severity])
