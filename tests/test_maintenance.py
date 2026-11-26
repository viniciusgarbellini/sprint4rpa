"""Camada 4 — política de OS, notificações e entrega multicanal (Sprint 4)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from digitaltwin.maintenance import notifier, policy
from digitaltwin.models import Severity

DETECTED = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)


def _alert_row(**overrides):
    row = dict(alert_id=7, asset_id=1, asset_tag="MTR-001", rule_code="SOBREAQUECIMENTO",
               severity="CRITICO", message="Temperatura 104 °C atingiu o trip (95 °C).",
               recommendation="Reduzir carga; limpar aletas.", detected_at=DETECTED,
               metric="temperature_c", value=104.0, limit_value=95.0,
               guide_priority="ALTA", guide_hours=8, symptom="Temperatura acima do alarme")
    row.update(overrides)
    return row


# ------------------------------------------------------------------ política
@pytest.mark.parametrize("severity, guide, expected", [
    ("CRITICO", "MEDIA", "ALTA"),     # crítico é sempre ALTA
    ("ALERTA", "MEDIA", "MEDIA"),
    ("ALERTA", "baixa", "BAIXA"),
    ("ALERTA", None, "MEDIA"),
    ("ALERTA", "URGENTE", "MEDIA"),   # valor desconhecido no guia → padrão
])
def test_prioridade(severity, guide, expected):
    assert policy.work_order_priority(severity, guide) == expected


def test_prazo_vem_do_guia_e_cai_para_o_padrao():
    assert policy.work_order_due(DETECTED, "ALTA", 24) == DETECTED + timedelta(hours=24)
    assert policy.work_order_due(DETECTED, "MEDIA", None) == DETECTED + timedelta(hours=48)
    naive = DETECTED.replace(tzinfo=None)
    assert policy.work_order_due(naive, "ALTA", None).tzinfo is not None


def test_ordem_de_servico_a_partir_do_alerta_critico():
    draft = policy.build_work_order(_alert_row())
    assert draft.priority == "ALTA"
    assert draft.due_at == DETECTED + timedelta(hours=8)
    assert draft.title.startswith("MTR-001")
    assert "alerta #7" in draft.description
    assert draft.context["escalated"] is False


def test_ordem_de_servico_escalonada_marca_origem():
    draft = policy.build_work_order(_alert_row(severity="ALERTA", guide_priority="MEDIA",
                                               guide_hours=48))
    assert draft.priority == "MEDIA"
    assert "escalonado" in draft.description
    assert draft.context["escalated"] is True


def test_notificacoes_tem_chave_de_deduplicacao_estavel():
    alert = {"id": 7, "asset_tag": "MTR-001", "rule_code": "SOBREAQUECIMENTO",
             "message": "m", "recommendation": "r", "detected_at": DETECTED}
    assert policy.notify_critical_alert(alert).dedupe_key == "alert:7"
    change = {"id": 3, "asset_tag": "MTR-001", "previous_status": "OPERACAO_NORMAL",
              "new_status": "CRITICO_MANUTENCAO", "reason": "x", "changed_at": DETECTED}
    note = policy.notify_health_change(change)
    assert note.dedupe_key == "health:3" and note.severity is Severity.CRITICO
    assert "Operação Normal → Crítico / Manutenção" in note.title
    draft = policy.build_work_order(_alert_row())
    assert policy.notify_work_order_opened("OS-000001", draft).dedupe_key == "wo:OS-000001:aberta"
    order = {"code": "OS-000001", "asset_tag": "MTR-001", "title": "t",
             "due_at": DETECTED, "status": "ABERTA"}
    assert policy.notify_work_order_overdue(order).dedupe_key == "wo:OS-000001:vencida"


# ------------------------------------------------------------------ entrega
class _Ok:
    name = "ok"

    def __init__(self):
        self.sent = []

    def send(self, notification):
        self.sent.append(notification)


class _Broken:
    name = "broken"

    def send(self, notification):
        raise ConnectionError("sem rede")


NOTE = {"event_type": "OS_ABERTA", "severity": "CRITICO", "asset_tag": "MTR-001",
        "title": "OS-000001 aberta", "body": "corpo", "dedupe_key": "wo:OS-000001:aberta"}


def test_todos_os_canais_ok_sent():
    status, channels, error = notifier.dispatch(NOTE, [_Ok()])
    assert (status, channels, error) == ("SENT", {"ok": "ok"}, None)


def test_canal_falhando_partial():
    status, channels, error = notifier.dispatch(NOTE, [_Ok(), _Broken()])
    assert status == "PARTIAL" and channels["broken"] == "erro" and "sem rede" in error


def test_nenhum_canal_ok_failed():
    status, _, _ = notifier.dispatch(NOTE, [_Broken()])
    assert status == "FAILED"


def test_outbox_grava_jsonl(tmp_path):
    channel = notifier.OutboxChannel(tmp_path)
    channel.send(NOTE)
    channel.send(NOTE)
    lines = (tmp_path / "notifications.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["title"] == "OS-000001 aberta"


def test_webhook_envia_texto_compativel_com_slack_teams(monkeypatch):
    captured = {}

    class _Response:
        def raise_for_status(self):
            return None

    def fake_post(url, json, timeout):
        captured.update(url=url, json=json, timeout=timeout)
        return _Response()

    monkeypatch.setattr(notifier.requests, "post", fake_post)
    notifier.WebhookChannel("https://hooks.example/abc", timeout=3).send(NOTE)
    assert captured["url"] == "https://hooks.example/abc"
    assert "OS-000001 aberta" in captured["json"]["text"]
    assert captured["json"]["notification"]["severity"] == "CRITICO"
