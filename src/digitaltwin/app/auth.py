"""Autenticação simples com papéis para a interface operacional.

Implementação enxuta e sem dependências extras: usuários com senha em hash
SHA-256 (salgado) e papéis com permissões explícitas. Origem: Sprint 2, que
tinha `operador` e `admin`. A Sprint 4 acrescenta o papel `manutencao` (técnico
que reconhece alertas e executa ordens de serviço) e a matriz `PERMISSIONS`.

Os usuários default existem para a demonstração. Em produção, sobrescreva via
a variável de ambiente AUTH_USERS ("usuario:role:sha256hex,...") e use um cofre
de segredos — nunca senha em código.

Credenciais de demonstração:
    operador / operador123   (papel: operador   — consulta e reconhece alertas)
    tecnico  / tecnico123    (papel: manutencao — + executa ordens de serviço)
    admin    / admin123      (papel: admin      — + dispara RPAs e envia placas)
"""

import hashlib

from digitaltwin.config import settings

# Salt de demonstração (fixo). Em produção: salt por usuário + cofre.
_SALT = "digitaltwin-rpa-cs"

# (papel, senha em texto) apenas para DERIVAR o hash default em tempo de import.
_DEFAULT_CREDENTIALS = {
    "operador": ("operador", "operador123"),
    "tecnico": ("manutencao", "tecnico123"),
    "admin": ("admin", "admin123"),
}

# Matriz de permissões por papel (Sprint 4). A interface consulta `can()` antes
# de exibir qualquer ação que altere estado.
PERMISSIONS: dict[str, set[str]] = {
    "operador": {"view", "ack_alert"},
    "manutencao": {"view", "ack_alert", "work_order"},
    "admin": {"view", "ack_alert", "work_order", "run_rpa", "upload_nameplate"},
}


def can(role: str | None, action: str) -> bool:
    """True se o papel tem a permissão pedida."""
    return action in PERMISSIONS.get(role or "", set())


def hash_password(password: str) -> str:
    return hashlib.sha256(f"{_SALT}:{password}".encode()).hexdigest()


def _load_users() -> dict[str, tuple[str, str]]:
    """Retorna {username: (role, password_hash)}.

    Usa AUTH_USERS se definido; senão, os usuários default da demonstração.
    """
    raw = settings.auth_users.strip()
    if raw:
        users: dict[str, tuple[str, str]] = {}
        for entry in raw.split(","):
            parts = entry.split(":")
            if len(parts) == 3:
                username, role, pwd_hash = (p.strip() for p in parts)
                users[username] = (role, pwd_hash)
        if users:
            return users
    return {
        username: (role, hash_password(pwd))
        for username, (role, pwd) in _DEFAULT_CREDENTIALS.items()
    }


def authenticate(username: str, password: str) -> str | None:
    """Valida credenciais. Retorna o papel se OK, senão None."""
    users = _load_users()
    record = users.get((username or "").strip())
    if record is None:
        return None
    role, expected_hash = record
    if hash_password(password) == expected_hash:
        return role
    return None
