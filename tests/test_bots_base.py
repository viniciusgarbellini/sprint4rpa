"""Classe-base única das RPAs e o esqueleto de coleta (bronze → silver)."""

from datetime import datetime, timezone
from uuid import UUID

from digitaltwin.bots import AutomationBot
from digitaltwin.ingestion.base import IngestionBot
from digitaltwin.models import AssetReadingRaw, BotResult


class FakeRepo:
    def __init__(self, fail_log: bool = False):
        self.executions: list[dict] = []
        self.raw: dict[tuple[str, str], int] = {}
        self.clean: list = []
        self.fail_log = fail_log

    def log_execution(self, **kwargs):
        if self.fail_log:
            raise RuntimeError("banco fora")
        self.executions.append(kwargs)

    def insert_raw(self, reading: AssetReadingRaw):
        key = (reading.source, reading.source_id)
        if key in self.raw:
            return None
        self.raw[key] = len(self.raw) + 1
        return self.raw[key]

    def get_asset_id_by_tag(self, tag):
        return 1

    def insert_clean(self, reading):
        self.clean.append(reading)
        return len(self.clean)


class _Bot(AutomationBot):
    name = "teste_bot"

    def __init__(self, repo, result=None, error=None):
        super().__init__(repo)
        self.result, self.error = result, error

    def execute(self, run_id, log):
        if self.error:
            raise self.error
        return self.result


def test_execucao_bem_sucedida_e_auditada():
    repo = FakeRepo()
    out = _Bot(repo, BotResult(records_in=3, records_ok=3, metadata={"x": 1})).run()
    assert out["status"] == "SUCCESS" and out["x"] == 1
    assert repo.executions[0]["bot_name"] == "teste_bot"
    assert repo.executions[0]["records_ok"] == 3
    assert UUID(out["run_id"])


def test_falha_de_registro_vira_parcial():
    repo = FakeRepo()
    out = _Bot(repo, BotResult(records_in=3, records_ok=2, records_failed=1,
                               last_error="linha 3")).run()
    assert out["status"] == "PARTIAL"
    assert repo.executions[0]["error_message"] == "linha 3"


def test_excecao_fatal_vira_failed_e_ainda_assim_e_auditada():
    repo = FakeRepo()
    out = _Bot(repo, error=ValueError("quebrou")).run()
    assert out["status"] == "FAILED"
    assert "ValueError: quebrou" in repo.executions[0]["error_message"]


def test_auditoria_indisponivel_nao_derruba_o_bot():
    out = _Bot(FakeRepo(fail_log=True), BotResult(records_in=1, records_ok=1)).run()
    assert out["status"] == "SUCCESS"


class _Ingest(IngestionBot):
    name = "ingest_teste"
    source = "sensor_iot"

    def __init__(self, repo, records):
        super().__init__(repo)
        self.records = records

    def extract(self):
        yield from self.records

    def parse(self, record, run_id):
        if "asset_tag" not in record:
            raise ValueError("sem tag")
        return AssetReadingRaw(asset_tag=record["asset_tag"], source=self.source,
                               source_id=record["id"], payload=record,
                               received_at=datetime.now(timezone.utc), run_id=run_id)


def test_coleta_normaliza_para_si_e_conta_duplicados_e_invalidos():
    repo = FakeRepo()
    message = {"id": "m1", "asset_tag": "MTR-001", "timestamp": "2026-11-20T10:00:00Z",
               "temperature": 140.0, "temperature_unit": "°F",
               "voltage": 0.44, "voltage_unit": "kV",
               "vibration": 0.1, "vibration_unit": "in/s", "rpm": 3550}
    out = _Ingest(repo, [message, dict(message), {"id": "m2"}]).run()

    assert (out["ok"], out["skipped"], out["failed"]) == (1, 1, 1)
    assert out["status"] == "PARTIAL" and out["duplicados"] == 1
    clean = repo.clean[0]
    assert round(clean.temperature_c, 1) == 60.0       # 140 °F → 60 °C
    assert clean.voltage_v == 440.0                      # 0,44 kV → 440 V
    assert round(clean.vibration_mm_s, 2) == 2.54        # 0,1 in/s → 2,54 mm/s
    assert clean.quality_score == 1.0
