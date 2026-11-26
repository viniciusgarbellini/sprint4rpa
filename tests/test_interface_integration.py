"""Integração da interface: login + todas as páginas, para cada papel.

Precisa de banco populado (seed). Roda no job `integracao` do CI, que define
`DT_INTEGRATION=1`; localmente é pulado por padrão.
"""

import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.getenv("DT_INTEGRATION") != "1",
                                reason="requer PostgreSQL populado (DT_INTEGRATION=1)")

APP = str(Path(__file__).resolve().parents[1] / "src" / "digitaltwin" / "app" /
          "streamlit_app.py")
PAGES = ["🏭 Visão geral", "🔎 Ativo", "🚨 Ocorrências", "🛠️ Ordens de serviço",
         "📈 Indicadores", "🌐 Contexto externo", "🔍 Auditoria"]


@pytest.mark.parametrize("user, password", [("operador", "operador123"),
                                            ("tecnico", "tecnico123"),
                                            ("admin", "admin123")])
def test_todas_as_paginas_abrem_sem_erro(user, password):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(APP, default_timeout=60).run()
    app.text_input[0].input(user)
    app.text_input[1].input(password)
    app.button[0].click().run()
    assert not app.exception
    for page in PAGES:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception, (page, app.exception)
        assert not [e.value for e in app.error], page


def test_senha_errada_nao_entra():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(APP, default_timeout=60).run()
    app.text_input[0].input("operador")
    app.text_input[1].input("errada")
    app.button[0].click().run()
    assert any("inválidos" in e.value for e in app.error)
