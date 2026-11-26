"""Conexão com o PostgreSQL (psycopg 3) e controle de versão do schema.

Evolução da Sprint 4: até a Sprint 3, *todas* as migrations eram reexecutadas
a cada subida do container. Isso funcionava porque cada sprint tinha um único
arquivo idempotente — mas quebra assim que uma migration nova precisa redefinir
uma view criada por uma anterior (o `CREATE OR REPLACE VIEW` da antiga volta a
rodar e conflita com a nova forma).

Agora existe a tabela `schema_migrations`: cada arquivo é aplicado **uma vez**,
em ordem, dentro de uma transação, e fica registrado com o seu checksum. Se o
conteúdo de uma migration já aplicada mudar, o sistema avisa em vez de
reaplicar em silêncio.
"""

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from digitaltwin.config import settings
from digitaltwin.logger import get_logger

log = get_logger("db")

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = _PROJECT_ROOT / "db" / "migrations"


@retry(
    stop=stop_after_attempt(10),
    wait=wait_exponential(multiplier=1, min=1, max=15),
    retry=retry_if_exception_type(psycopg.OperationalError),
    reraise=True,
)
def _connect() -> psycopg.Connection:
    return psycopg.connect(settings.db_dsn)


@contextmanager
def get_connection() -> Iterator[psycopg.Connection]:
    """Context manager de conexão com auto-close."""
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


def _checksum(sql: str) -> str:
    return hashlib.sha256(sql.encode("utf-8")).hexdigest()[:16]


def apply_migrations() -> list[str]:
    """Aplica, em ordem, as migrations ainda não registradas. Retorna as novas."""
    if not MIGRATIONS_DIR.exists():
        log.warning(f"Diretório de migrations não encontrado: {MIGRATIONS_DIR}")
        return []

    applied_now: list[str] = []
    with get_connection() as conn:
        with conn.cursor() as cur:
            # Serializa subidas concorrentes (app e dashboard sobem juntos).
            cur.execute("SELECT pg_advisory_lock(424242)")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version     VARCHAR(100) PRIMARY KEY,
                    checksum    VARCHAR(16)  NOT NULL,
                    applied_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
                )
                """
            )
            conn.commit()
            cur.execute("SELECT version, checksum FROM schema_migrations")
            known = dict(cur.fetchall())

        try:
            for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
                sql = sql_file.read_text(encoding="utf-8")
                checksum = _checksum(sql)
                version = sql_file.name

                if version in known:
                    if known[version] != checksum:
                        log.warning(
                            f"Migration {version} foi alterada depois de aplicada "
                            "— crie uma migration nova em vez de editar a antiga."
                        )
                    continue

                try:
                    with conn.cursor() as cur:
                        cur.execute(sql)
                        cur.execute(
                            "INSERT INTO schema_migrations (version, checksum) "
                            "VALUES (%s, %s)",
                            (version, checksum),
                        )
                    conn.commit()
                    applied_now.append(version)
                    log.info(f"Migration aplicada: {version}")
                except Exception as exc:
                    conn.rollback()
                    log.error(f"Falha ao aplicar {version}: {type(exc).__name__}: {exc}")
                    raise
        finally:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(424242)")
            conn.commit()

    return applied_now
