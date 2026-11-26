"""Repositório da Camada 1 — cadastro (SCD tipo 2) e leituras bronze/silver.

Origem: Sprint 1. Decisões mantidas:
* UPSERT idempotente em `assets` com histórico SCD tipo 2 em `assets_history`;
* `INSERT ... ON CONFLICT DO NOTHING` em `readings_raw` (idempotência por
  `(source, source_id)`) e em `readings_clean` (por `raw_id`).
"""

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from digitaltwin.db import get_connection
from digitaltwin.models import Asset, AssetReadingClean, AssetReadingRaw
from digitaltwin.repository._base import rows_as_dicts

_COMPARED_FIELDS = (
    "name", "manufacturer", "model", "rated_power_kw", "rated_voltage_v",
    "rated_current_a", "rated_rpm", "location", "installation_date", "status",
)


def _normalize(value: Any) -> Any:
    """Uniformiza Decimal/date/float para comparar cadastro atual × recebido."""
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (int, float)) or type(value).__name__ == "Decimal":
        return round(float(value), 4)
    return value


class IngestionRepository:
    """Cadastro mestre e leituras (camadas bronze e silver)."""

    # ------------------------------------------------------------- cadastro
    def upsert_asset(self, asset: Asset, changed_by: str, reason: str = "") -> int:
        """UPSERT do cadastro + versão SCD tipo 2 quando há mudança real.

        Na versão consolidada o `upsert` NÃO apaga a localização estruturada
        (plant_id/area_id, da RPA de associação) nem o status de saúde (da RPA
        de ocorrências): cada automação é dona dos seus campos.
        """
        snapshot = asset.model_dump(mode="json")
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, " + ", ".join(_COMPARED_FIELDS) + " FROM assets WHERE tag = %s",
                (asset.tag,),
            )
            existing = cur.fetchone()

            if existing is None:
                cur.execute(
                    """
                    INSERT INTO assets (
                        tag, name, manufacturer, model,
                        rated_power_kw, rated_voltage_v, rated_current_a, rated_rpm,
                        location, installation_date, status
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    RETURNING id
                    """,
                    (asset.tag, asset.name, asset.manufacturer, asset.model,
                     asset.rated_power_kw, asset.rated_voltage_v,
                     asset.rated_current_a, asset.rated_rpm, asset.location,
                     asset.installation_date, asset.status),
                )
                asset_id = cur.fetchone()[0]
                self._insert_history(cur, asset_id, asset.tag, snapshot, changed_by,
                                     reason or "INSERT")
                conn.commit()
                return asset_id

            asset_id = existing[0]
            current = {f: _normalize(v) for f, v in zip(_COMPARED_FIELDS, existing[1:])}
            incoming = {f: _normalize(getattr(asset, f)) for f in _COMPARED_FIELDS}

            if current != incoming:
                cur.execute(
                    """
                    UPDATE assets SET
                        name = %s, manufacturer = %s, model = %s,
                        rated_power_kw = %s, rated_voltage_v = %s,
                        rated_current_a = %s, rated_rpm = %s,
                        location = %s, installation_date = %s, status = %s
                    WHERE id = %s
                    """,
                    (asset.name, asset.manufacturer, asset.model,
                     asset.rated_power_kw, asset.rated_voltage_v,
                     asset.rated_current_a, asset.rated_rpm, asset.location,
                     asset.installation_date, asset.status, asset_id),
                )
                self._insert_history(cur, asset_id, asset.tag, snapshot, changed_by,
                                     reason or "UPDATE")
            conn.commit()
            return asset_id

    @staticmethod
    def _insert_history(cur: psycopg.Cursor, asset_id: int, tag: str,
                        snapshot: dict[str, Any], changed_by: str, reason: str) -> None:
        """Fecha a versão vigente (valid_to = NOW) e abre a nova."""
        cur.execute(
            "UPDATE assets_history SET valid_to = NOW() "
            "WHERE asset_id = %s AND valid_to IS NULL",
            (asset_id,),
        )
        cur.execute(
            "INSERT INTO assets_history (asset_id, tag, snapshot, changed_by, change_reason) "
            "VALUES (%s, %s, %s, %s, %s)",
            (asset_id, tag, Jsonb(snapshot), changed_by, reason),
        )

    def get_asset_id_by_tag(self, tag: str) -> int | None:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM assets WHERE tag = %s", (tag,))
            row = cur.fetchone()
            return row[0] if row else None

    def asset_registry_history(self, tag: str, limit: int = 20) -> list[dict[str, Any]]:
        """Versões do cadastro (SCD tipo 2) — o que mudou, quando e por quem."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT valid_from, valid_to, changed_by, change_reason, snapshot "
                "FROM assets_history WHERE tag = %s ORDER BY valid_from DESC LIMIT %s",
                (tag, limit),
            )
            return rows_as_dicts(cur)

    # ------------------------------------------------------------- leituras
    def insert_raw(self, reading: AssetReadingRaw) -> int | None:
        """INSERT idempotente em readings_raw. Retorna o id (None se duplicado)."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO readings_raw
                    (asset_tag, source, source_id, payload, received_at, run_id)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (source, source_id) DO NOTHING
                RETURNING id
                """,
                (reading.asset_tag, reading.source, reading.source_id,
                 Jsonb(reading.payload), reading.received_at, str(reading.run_id)),
            )
            row = cur.fetchone()
            conn.commit()
            return row[0] if row else None

    def insert_clean(self, reading: AssetReadingClean) -> int | None:
        """INSERT idempotente em readings_clean (UNIQUE por raw_id)."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO readings_clean (
                    raw_id, asset_id, asset_tag, measured_at,
                    temperature_c, vibration_mm_s, current_a, voltage_v,
                    rpm, power_kw, quality_score, flags
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (raw_id) DO NOTHING
                RETURNING id
                """,
                (reading.raw_id, reading.asset_id, reading.asset_tag,
                 reading.measured_at, reading.temperature_c, reading.vibration_mm_s,
                 reading.current_a, reading.voltage_v, reading.rpm, reading.power_kw,
                 reading.quality_score, Jsonb(reading.flags)),
            )
            row = cur.fetchone()
            conn.commit()
            return row[0] if row else None

    def ingestion_summary(self, hours: int = 24) -> list[dict[str, Any]]:
        """Leituras recebidas por fonte na janela, com a qualidade média."""
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.source                         AS fonte,
                       COUNT(*)                         AS leituras,
                       ROUND(AVG(c.quality_score), 3)   AS qualidade_media,
                       COUNT(*) FILTER (WHERE c.flags <> '{}'::jsonb) AS com_flags,
                       MAX(r.received_at)               AS ultima_recepcao
                FROM readings_raw r
                JOIN readings_clean c ON c.raw_id = r.id
                WHERE r.received_at >= NOW() - (%s || ' hours')::interval
                GROUP BY r.source
                ORDER BY r.source
                """,
                (str(hours),),
            )
            return rows_as_dicts(cur)
