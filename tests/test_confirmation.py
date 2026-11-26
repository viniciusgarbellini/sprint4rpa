"""Confirmação de ocorrências (histerese) — Sprint 4."""

from datetime import datetime, timedelta, timezone

from digitaltwin.events.rules import confirm
from digitaltwin.models import Alert, AlertSource, Severity

T0 = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)


def _alert(code: str, severity: Severity = Severity.ALERTA,
           source: AlertSource = AlertSource.RULE, minute: int = 0) -> Alert:
    return Alert(asset_tag="MTR-001", rule_code=code, severity=severity, source=source,
                 message=f"{code} detectado", detected_at=T0 + timedelta(minutes=minute))


def test_pico_isolado_nao_abre_alerta():
    evaluations = [[], [_alert("VIBRACAO_EXCESSIVA", minute=1)], []]
    assert confirm(evaluations, set(), hits=2) == []


def test_dois_de_tres_abre_com_contagem_de_confirmacoes():
    evaluations = [[_alert("SOBREAQUECIMENTO", minute=0)], [],
                   [_alert("SOBREAQUECIMENTO", minute=2)]]
    result = confirm(evaluations, set(), hits=2)
    assert [a.rule_code for a in result] == ["SOBREAQUECIMENTO"]
    assert result[0].confirmations == 2
    assert result[0].detected_at == T0 + timedelta(minutes=2)   # ocorrência mais recente


def test_critico_de_regra_abre_na_hora_sem_confirmacao():
    evaluations = [[], [], [_alert("SOBREAQUECIMENTO", Severity.CRITICO, minute=2)]]
    result = confirm(evaluations, set(), hits=2)
    assert result and result[0].severity is Severity.CRITICO
    assert result[0].confirmations == 1


def test_critico_vindo_do_modelo_nao_pula_a_confirmacao():
    # Só limite de regra justifica abrir sem confirmação; o modelo precisa confirmar.
    evaluations = [[], [], [_alert("COMPORTAMENTO_ANOMALO", Severity.CRITICO,
                                   AlertSource.ML, minute=2)]]
    assert confirm(evaluations, set(), hits=2) == []


def test_histerese_mantem_alerta_ativo_enquanto_aparece_na_janela():
    evaluations = [[_alert("CORRENTE_ELEVADA", minute=0)], [], []]
    result = confirm(evaluations, {"CORRENTE_ELEVADA"}, hits=2)
    assert [a.rule_code for a in result] == ["CORRENTE_ELEVADA"]


def test_fecha_quando_some_de_todas_as_leituras():
    assert confirm([[], [], []], {"CORRENTE_ELEVADA"}, hits=2) == []


def test_janela_curta_reduz_a_exigencia():
    # Com uma única leitura disponível, 1 ocorrência basta (não trava o início).
    result = confirm([[_alert("TENSAO_FORA_DE_FAIXA")]], set(), hits=2)
    assert [a.rule_code for a in result] == ["TENSAO_FORA_DE_FAIXA"]


def test_ordena_por_severidade():
    evaluations = [
        [_alert("TENSAO_FORA_DE_FAIXA"), _alert("SOBREAQUECIMENTO", Severity.CRITICO)],
        [_alert("TENSAO_FORA_DE_FAIXA"), _alert("SOBREAQUECIMENTO", Severity.CRITICO)],
    ]
    result = confirm(evaluations, set(), hits=2)
    assert [a.severity for a in result] == [Severity.CRITICO, Severity.ALERTA]


def test_sem_avaliacoes():
    assert confirm([], {"X"}, hits=2) == []
