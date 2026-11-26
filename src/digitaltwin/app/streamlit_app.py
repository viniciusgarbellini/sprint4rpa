"""Interface operacional única do Digital Twin (versão final — Sprint 4).

Até a Sprint 3 existiam duas interfaces separadas: o "Monitor Operacional" da
Sprint 2 (login, navegação planta → área → ativo, busca por TAG) e o "Centro de
Inteligência Operacional" da Sprint 3 (saúde, alertas, contexto externo). A
versão final junta as duas e acrescenta o que faltava para a equipe AGIR:

* **reconhecer** ocorrências (com nota, auditado);
* acompanhar e executar **ordens de serviço** (iniciar, concluir, cancelar);
* **indicadores** (MTTA, MTTR, SLA, notificações) e o relatório da frota;
* (admin) disparar RPAs, enviar placa do motor e **injetar falhas** no
  simulador para demonstração.

A tela continua sem decidir nada sozinha: detecção, status e abertura de OS são
das RPAs. As ações humanas ficam registradas em `access_logs`.

Executar:  streamlit run src/digitaltwin/app/streamlit_app.py
"""

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from digitaltwin.app.auth import authenticate, can
from digitaltwin.models import AccessEvent
from digitaltwin.repository import Repository

st.set_page_config(page_title="Digital Twin — Motores Industriais", layout="wide",
                   page_icon="⚙️")
repo = Repository()

STATUS_LABEL = {
    "OPERACAO_NORMAL": "🟢 Operação Normal",
    "ALERTA": "🟡 Alerta",
    "CRITICO_MANUTENCAO": "🔴 Crítico / Manutenção",
}
SEVERITY_ICON = {"CRITICO": "🔴", "ALERTA": "🟡", "INFO": "🔵"}
WO_ICON = {"ABERTA": "📬", "EM_ANDAMENTO": "🔧", "CONCLUIDA": "✅", "CANCELADA": "🚫"}
METRIC_LIMITS = {
    "temperature_c": ("Temperatura (°C)", "temp_alarm_c", "temp_trip_c"),
    "vibration_mm_s": ("Vibração (mm/s)", "vibration_alert_mm_s", "vibration_critical_mm_s"),
    "current_a": ("Corrente (A)", None, None),
    "voltage_v": ("Tensão (V)", None, None),
    "rpm": ("Rotação (rpm)", None, None),
    "power_kw": ("Potência (kW)", None, None),
}
PAGES = ["🏭 Visão geral", "🔎 Ativo", "🚨 Ocorrências", "🛠️ Ordens de serviço",
         "📈 Indicadores", "🌐 Contexto externo", "🔍 Auditoria"]


@st.cache_resource
def _bootstrap() -> bool:
    from digitaltwin.db import apply_migrations

    apply_migrations()
    return True


try:
    _bootstrap()
except Exception as exc:  # banco ainda subindo
    st.warning(f"Banco indisponível no momento ({exc}). Recarregue em instantes.")


# --------------------------------------------------------------------- apoio
def _fmt(value, suffix: str = "", digits: int = 1) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return str(value)


def _df(rows: list[dict], **rename) -> None:
    if not rows:
        st.info("Nada a exibir.")
        return
    st.dataframe(pd.DataFrame(rows).rename(columns=rename), hide_index=True,
                 use_container_width=True)


def _user() -> dict:
    return st.session_state["auth"]


def audit(action: str, target: str | None = None, once: bool = True) -> None:
    """Registra a ação do usuário em access_logs (sem repetir a mesma consulta)."""
    auth = st.session_state.get("auth")
    if not auth:
        return
    key = f"_audited::{action}::{target}"
    if once and st.session_state.get(key):
        return
    try:
        repo.log_access(AccessEvent(username=auth["username"], role=auth["role"],
                                    action=action, target=target))
        st.session_state[key] = True
    except Exception:
        pass  # auditoria nunca quebra a navegação


# --------------------------------------------------------------------- login
def login_screen() -> None:
    st.title("⚙️ Digital Twin — Motores Industriais")
    st.caption("Plataforma RPA consolidada · coleta → cadastro → inteligência → manutenção")
    with st.form("login"):
        username = st.text_input("Usuário")
        password = st.text_input("Senha", type="password")
        submitted = st.form_submit_button("Entrar")
    if submitted:
        role = authenticate(username, password)
        name = (username or "?").strip()
        try:
            repo.log_access(AccessEvent(username=name, role=role or "-",
                                        action="LOGIN" if role else "LOGIN_FAIL"))
        except Exception:
            pass
        if role:
            st.session_state["auth"] = {"username": name, "role": role}
            st.rerun()
        st.error("Usuário ou senha inválidos.")
    st.info("Demonstração: **operador / operador123** · **tecnico / tecnico123** · "
            "**admin / admin123**")


# --------------------------------------------------------------- navegação
def pick_asset() -> str | None:
    mode = st.sidebar.radio("Localizar ativo", ["🌳 Planta › Área", "🔎 TAG"],
                            horizontal=True)
    if mode == "🔎 TAG":
        query = st.sidebar.text_input("TAG (parcial)", value="").strip()
        if not query:
            return st.session_state.get("selected_tag")
        audit("SEARCH_TAG", query)
        results = repo.search_by_tag(query)
        if not results:
            st.sidebar.warning("Nenhuma TAG encontrada.")
            return None
        return st.sidebar.selectbox("Resultados", [r["tag"] for r in results])

    plants = repo.list_plants()
    if not plants:
        st.sidebar.warning("Nenhuma planta cadastrada. Rode o seed/RPAs.")
        return None
    plant = st.sidebar.selectbox("Planta", plants,
                                 format_func=lambda p: f"{p['name']} ({p['code']})")
    areas = repo.list_areas(plant["id"])
    if not areas:
        st.sidebar.info("Planta sem áreas.")
        return None
    area = st.sidebar.selectbox("Área", areas, format_func=lambda a: a["name"])
    assets = repo.assets_in_area(area["id"])
    if not assets:
        st.sidebar.info("Área sem ativos.")
        return None
    asset = st.sidebar.selectbox(
        "Ativo", assets,
        format_func=lambda a: f"{STATUS_LABEL.get(a.get('health_status'), '⚪')[:1]} "
                              f"{a['tag']} — {a['name']}")
    return asset["tag"]


# ------------------------------------------------------------- visão geral
def page_overview() -> None:
    st.title("🏭 Visão geral da frota")
    panel = repo.health_panel()
    counts = {key: sum(1 for r in panel if r["health_status"] == key) for key in STATUS_LABEL}
    kpis = repo.kpis(hours=24)
    cols = st.columns(6)
    cols[0].metric("Ativos monitorados", len(panel))
    cols[1].metric("🟢 Normal", counts["OPERACAO_NORMAL"])
    cols[2].metric("🟡 Alerta", counts["ALERTA"])
    cols[3].metric("🔴 Crítico", counts["CRITICO_MANUTENCAO"])
    cols[4].metric("OS ativas", kpis.get("os_ativas") or 0,
                   delta=f"{kpis.get('os_atrasadas') or 0} atrasada(s)", delta_color="inverse")
    cols[5].metric("Ocorrências (24 h)", kpis.get("alertas") or 0)

    if not panel:
        st.info("Nenhum ativo cadastrado. Rode `python -m digitaltwin.main seed`.")
        return
    frame = pd.DataFrame(panel)
    frame["Estado"] = frame["health_status"].map(STATUS_LABEL).fillna("⚪ —")
    st.dataframe(
        frame[["tag", "name", "plant_name", "area_name", "Estado", "open_critical",
               "open_alerta", "open_work_orders", "last_reading_at", "health_reason"]]
        .rename(columns={"tag": "TAG", "name": "Ativo", "plant_name": "Planta",
                         "area_name": "Área", "open_critical": "Críticos",
                         "open_alerta": "Alertas", "open_work_orders": "OS ativas",
                         "last_reading_at": "Última leitura", "health_reason": "Motivo"}),
        hide_index=True, use_container_width=True)

    st.subheader("Ocorrências ativas")
    render_alert_list(repo.open_alerts(), key_prefix="ov")


# -------------------------------------------------------------- ocorrências
def render_alert_list(alerts: list[dict], key_prefix: str) -> None:
    if not alerts:
        st.success("Nenhuma ocorrência ativa.")
        return
    user = _user()
    for alert in alerts:
        icon = SEVERITY_ICON.get(alert["severity"], "⚪")
        ack = (f" · ✔️ reconhecido por **{alert['acknowledged_by']}**"
               if alert.get("acknowledged_by") else "")
        with st.container(border=True):
            st.markdown(f"{icon} **{alert['asset_tag']} · {alert['rule_code']}** — "
                        f"{alert['message']}")
            st.caption(f"detectado {alert['detected_at']:%d/%m %H:%M:%S} · origem "
                       f"{alert['source']} · confirmações {alert.get('confirmations') or '—'}"
                       f" · OS {alert.get('work_order') or '—'}{ack}")
            if alert.get("recommendation"):
                st.info(f"**Ação inicial sugerida:** {alert['recommendation']}")
            if alert["status"] == "OPEN" and can(user["role"], "ack_alert"):
                with st.form(f"{key_prefix}-ack-{alert['id']}", border=False):
                    note = st.text_input("Nota (opcional)", key=f"{key_prefix}-n-{alert['id']}")
                    if st.form_submit_button("✔️ Reconhecer ocorrência"):
                        if repo.acknowledge_alert(alert["id"], user["username"], note or None):
                            audit("ACK_ALERT", str(alert["id"]), once=False)
                            st.rerun()


def page_alerts() -> None:
    st.title("🚨 Ocorrências")
    st.caption("Abertas pela RPA de ocorrências com confirmação (2 de 3 leituras, ou na hora "
               "se romper limite crítico). Fecham sozinhas quando a condição some.")
    render_alert_list(repo.open_alerts(), key_prefix="al")
    with st.expander("🕓 Histórico de ocorrências"):
        _df(repo.alert_history(limit=200))


# ---------------------------------------------------------- ordens de serviço
def page_work_orders() -> None:
    st.title("🛠️ Ordens de serviço")
    st.caption("Abertas pela RPA de manutenção: CRÍTICO na hora; ALERTA persistente após o "
               "escalonamento. Prioridade e prazo vêm do guia de troubleshooting coletado.")
    user = _user()
    status = st.multiselect("Status", ["ABERTA", "EM_ANDAMENTO", "CONCLUIDA", "CANCELADA"],
                            default=["ABERTA", "EM_ANDAMENTO"])
    orders = repo.work_orders(status=status or None)
    if not orders:
        st.success("Nenhuma ordem de serviço neste filtro.")
    for order in orders:
        late = " · ⏰ **ATRASADA**" if order.get("overdue") else ""
        cleared = (" · 🟢 condição normalizou — verificar em campo e encerrar"
                   if order.get("condition_cleared_at") and order["status"] in
                   ("ABERTA", "EM_ANDAMENTO") else "")
        with st.container(border=True):
            st.markdown(f"{WO_ICON.get(order['status'], '')} **{order['code']}** · "
                        f"prioridade **{order['priority']}** · {order['title']}")
            st.caption(f"{order['status']} · aberta {order['opened_at']:%d/%m %H:%M} · prazo "
                       f"{order['due_at']:%d/%m %H:%M} · responsável "
                       f"{order.get('assigned_to') or '—'}{late}{cleared}")
            with st.expander("Detalhes"):
                st.text(order.get("description") or "—")
                if order.get("resolution_notes"):
                    st.markdown(f"**Encerramento:** {order['resolution_notes']} "
                                f"({order.get('closed_by')})")
            if order["status"] in ("ABERTA", "EM_ANDAMENTO") and can(user["role"], "work_order"):
                c1, c2, c3 = st.columns([1, 2, 1])
                if order["status"] == "ABERTA" and c1.button("🔧 Iniciar",
                                                             key=f"start-{order['code']}"):
                    repo.start_work_order(order["code"], user["username"])
                    audit("WO_START", order["code"], once=False)
                    st.rerun()
                notes = c2.text_input("Notas de encerramento", key=f"notes-{order['code']}")
                if c3.button("✅ Concluir", key=f"done-{order['code']}", disabled=not notes):
                    repo.complete_work_order(order["code"], user["username"], notes)
                    audit("WO_COMPLETE", order["code"], once=False)
                    st.rerun()


# --------------------------------------------------------------------- ativo
def render_charts(tag: str, context: dict) -> None:
    hours = st.select_slider("Janela do histórico", [1, 6, 24, 72, 168], value=24,
                             format_func=lambda h: f"{h} h")
    history = repo.readings_history_raw(tag, hours=hours)
    if not history:
        st.info("Sem leituras nesta janela.")
        return
    frame = pd.DataFrame(history)
    frame["measured_at"] = pd.to_datetime(frame["measured_at"])
    fields = list(METRIC_LIMITS.items())
    for start in range(0, len(fields), 2):
        for slot, (metric, (label, alert_f, crit_f)) in zip(st.columns(2),
                                                           fields[start:start + 2]):
            with slot:
                fig = px.line(frame, x="measured_at", y=metric, title=label)
                for field, color, text in ((alert_f, "orange", "alerta"),
                                           (crit_f, "red", "crítico")):
                    value = context.get(field) if field else None
                    if value is not None:
                        fig.add_hline(y=float(value), line_dash="dash", line_color=color,
                                      annotation_text=f"limite {text}",
                                      annotation_position="top left")
                fig.update_layout(height=280, margin=dict(l=10, r=10, t=40, b=10))
                st.plotly_chart(fig, use_container_width=True)


def page_asset(tag: str | None) -> None:
    if not tag:
        st.info("Selecione um ativo na barra lateral (planta › área ou TAG).")
        return
    st.session_state["selected_tag"] = tag
    context = repo.asset_context(tag)
    if context is None:
        st.warning(f"Ativo {tag} não encontrado.")
        return
    audit("VIEW_ASSET", tag)
    status = context.get("health_status") or "OPERACAO_NORMAL"
    st.title(f"{STATUS_LABEL.get(status, '⚪')} · {tag}")
    st.caption(f"{context['name']} · 🏭 {context.get('plant_name') or '—'} › 🗂️ "
               f"{context.get('area_name') or '—'} · motivo: {context.get('health_reason') or '—'}")

    reading = repo.latest_reading(tag)
    if reading is None:
        st.info("Sem leituras registradas.")
    else:
        cols = st.columns(6)
        cols[0].metric("Tensão", _fmt(reading.voltage_v, " V", 0))
        cols[1].metric("Corrente", _fmt(reading.current_a, " A"))
        cols[2].metric("Temperatura", _fmt(reading.temperature_c, " °C"))
        cols[3].metric("Rotação", _fmt(reading.rpm, " rpm", 0))
        cols[4].metric("Vibração", _fmt(reading.vibration_mm_s, " mm/s", 2))
        cols[5].metric("Potência", _fmt(reading.power_kw, " kW"))
        st.caption(f"Última leitura: {reading.measured_at:%d/%m/%Y %H:%M:%S}")

    tab_live, tab_alerts, tab_ctx, tab_reg = st.tabs(
        ["📊 Séries temporais", "🚨 Ocorrências e OS", "🌐 Contexto técnico", "📋 Cadastro"])
    with tab_live:
        render_charts(tag, context)
    with tab_alerts:
        render_alert_list(repo.open_alerts(tag), key_prefix=f"as-{tag}")
        st.markdown("##### Ordens de serviço do ativo")
        _df(repo.work_orders(tag=tag, limit=20))
        st.markdown("##### Transições de status")
        _df(repo.health_history(tag, limit=30))
    with tab_ctx:
        if context.get("catalog_model") is None:
            st.warning("Nenhuma ficha de catálogo casou com o modelo deste ativo. "
                       "Rode a RPA de scraping.")
        else:
            c = st.columns(4)
            c[0].metric("Alarme de temperatura", _fmt(context.get("temp_alarm_c"), " °C"))
            c[1].metric("Desligamento", _fmt(context.get("temp_trip_c"), " °C"))
            c[2].metric("Vibração alerta / crítico",
                        f"{_fmt(context.get('vibration_alert_mm_s'), '', 1)} / "
                        f"{_fmt(context.get('vibration_critical_mm_s'), ' mm/s', 1)}")
            c[3].metric(f"Limite classe {context.get('insulation_class') or '—'} (IEC 60085)",
                        _fmt(context.get("insulation_limit_c"), " °C"))
            st.caption(f"Fontes: {context.get('catalog_source_url')} · "
                       f"{context.get('insulation_source_url')}")
        st.markdown("##### Baseline aprendido (operação normal)")
        _df(repo.baselines(tag))
    with tab_reg:
        asset = repo.asset_full(tag) or {}
        c = st.columns(4)
        c[0].write(f"**Fabricante:** {asset.get('manufacturer') or '—'}")
        c[1].write(f"**Modelo:** {asset.get('model') or '—'}")
        c[2].write(f"**Potência:** {_fmt(asset.get('rated_power_kw'), ' kW')}")
        c[3].write(f"**Corrente nominal:** {_fmt(asset.get('rated_current_a'), ' A')}")
        st.markdown("##### Proveniência da placa do motor")
        _df(repo.nameplate_history(tag))
        st.markdown("##### Versões do cadastro (SCD tipo 2)")
        _df(repo.asset_registry_history(tag))


# -------------------------------------------------------------- indicadores
def page_kpis() -> None:
    st.title("📈 Indicadores operacionais")
    hours = st.select_slider("Janela", [24, 72, 168, 720], value=168,
                             format_func=lambda h: f"{h // 24} dia(s)")
    kpis = repo.kpis(hours=hours)
    c = st.columns(4)
    c[0].metric("Ocorrências", kpis.get("alertas") or 0,
                help="Alertas abertos na janela (todas as severidades)")
    c[1].metric("MTTA", _fmt(kpis.get("mtta_min"), " min"),
                help="Tempo médio até o operador reconhecer a ocorrência")
    c[2].metric("MTTR do alerta", _fmt(kpis.get("mttr_alerta_min"), " min"),
                help="Tempo médio até a condição normalizar")
    c[3].metric("SLA de OS cumprido", _fmt(kpis.get("sla_pct"), " %"))
    c = st.columns(4)
    c[0].metric("OS abertas na janela", kpis.get("os_abertas_periodo") or 0)
    c[1].metric("OS concluídas", kpis.get("os_concluidas") or 0)
    c[2].metric("OS atrasadas agora", kpis.get("os_atrasadas") or 0)
    c[3].metric("Notificações entregues", kpis.get("notif_enviadas") or 0,
                delta=f"{kpis.get('notif_falhas') or 0} falha(s)", delta_color="inverse")
    by_rule = repo.alerts_by_rule(hours=hours)
    if by_rule:
        fig = px.bar(pd.DataFrame(by_rule), x="rule_code", y="ocorrencias", color="severity",
                     color_discrete_map={"CRITICO": "#cf222e", "ALERTA": "#bf8700",
                                         "INFO": "#0969da"},
                     labels={"rule_code": "Regra", "ocorrencias": "Ocorrências"})
        st.plotly_chart(fig, use_container_width=True)
    st.subheader("Relatório da frota")
    reports = sorted(Path("reports").glob("relatorio_frota_*.html"), reverse=True)
    if reports:
        st.download_button(f"⬇️ Baixar {reports[0].name}", reports[0].read_bytes(),
                           file_name=reports[0].name, mime="text/html")
    else:
        st.caption("Gerado diariamente pela RPA de relatório (ou `main report`).")


# ------------------------------------------------------------ contexto externo
def page_external() -> None:
    st.title("🌐 Contexto técnico externo (web scraping)")
    _df(repo.scraping_freshness())
    tabs = st.tabs(["Catálogo do fabricante", "Classes térmicas (IEC 60085)",
                    "Curva de rendimento (IE3)", "Guia de troubleshooting"])
    with tabs[0]:
        _df(repo.catalog())
    with tabs[1]:
        _df(repo.thermal_classes())
    with tabs[2]:
        rows = repo.efficiency_curve()
        if rows:
            frame = pd.DataFrame(rows)
            frame["série"] = (frame["poles"].astype(str) + " polos / "
                              + frame["frequency_hz"].astype(str) + " Hz")
            st.plotly_chart(px.line(frame.sort_values("power_kw"), x="power_kw",
                                    y="efficiency_pct", color="série", markers=True,
                                    labels={"power_kw": "Potência (kW)",
                                            "efficiency_pct": "Rendimento (%)"}),
                            use_container_width=True)
    with tabs[3]:
        _df(repo.troubleshooting_all())


# ------------------------------------------------------------------ auditoria
def page_audit() -> None:
    st.title("🔍 Auditoria")
    st.subheader("Automações (24 h)")
    _df(repo.execution_summary(hours=24))
    st.subheader("Coleta por fonte (24 h)")
    _df(repo.ingestion_summary(hours=24))
    st.subheader("Notificações")
    _df(repo.recent_notifications(limit=50))
    st.subheader("Execuções recentes")
    _df(repo.recent_executions(limit=50))
    st.subheader("Acessos e ações na interface")
    _df(repo.recent_access_logs(limit=50))


# ------------------------------------------------------------------- admin
def admin_panel() -> None:
    user = _user()
    if not can(user["role"], "run_rpa"):
        return
    with st.sidebar.expander("⚙️ Automação (admin)"):
        from digitaltwin.orchestrator import build_bots, safe_run

        bot = st.selectbox("Executar RPA agora", ["events", "maintenance", "sensor", "api",
                                                  "scraping", "association", "nameplate",
                                                  "file", "manual", "report"])
        if st.button("▶ Executar"):
            with st.spinner(f"Executando {bot}…"):
                result = safe_run(build_bots()[bot])
            audit("RUN_RPA", bot, once=False)
            st.json(result or {})

        st.divider()
        st.caption("Demonstração: falha progressiva no simulador de sensores")
        from digitaltwin.tools.faults import clear_fault, inject_fault

        tag = st.selectbox("Ativo", [r["tag"] for r in repo.health_panel()] or ["MTR-001"])
        mode = st.selectbox("Falha", ["sobreaquecimento", "rolamento", "sobrecarga",
                                      "subtensao", "anomalia_sutil"])
        c1, c2 = st.columns(2)
        if c1.button("💥 Injetar"):
            try:
                st.success(inject_fault(tag, mode)["descricao"])
                audit("INJECT_FAULT", f"{tag}:{mode}", once=False)
            except Exception as exc:
                st.error(f"Simulador indisponível: {exc}")
        if c2.button("🩹 Encerrar"):
            try:
                clear_fault(tag)
                audit("CLEAR_FAULT", tag, once=False)
            except Exception as exc:
                st.error(f"Simulador indisponível: {exc}")

        if can(user["role"], "upload_nameplate"):
            st.divider()
            upload = st.file_uploader("Imagem da placa do motor", type=["png", "jpg", "jpeg"])
            if upload is not None and st.button("📤 Processar placa"):
                from digitaltwin.config import settings
                from digitaltwin.registry.nameplate_bot import NameplateBot

                folder = Path(settings.nameplate_drop_folder)
                folder.mkdir(parents=True, exist_ok=True)
                (folder / upload.name).write_bytes(upload.getbuffer())
                result = NameplateBot().run()
                audit("RUN_RPA", f"upload:{upload.name}", once=False)
                (st.success if result["ok"] else st.error)(str(result))


# --------------------------------------------------------------------- main
def main() -> None:
    if not st.session_state.get("auth"):
        login_screen()
        return
    user = _user()
    st.sidebar.title("⚙️ Digital Twin")
    st.sidebar.success(f"👤 {user['username']} ({user['role']})")
    if st.sidebar.button("Sair"):
        st.session_state.clear()
        st.rerun()
    if st.sidebar.checkbox("Auto-atualizar (15 s)", value=False):
        st.markdown('<meta http-equiv="refresh" content="15">', unsafe_allow_html=True)
    page = st.sidebar.radio("Navegação", PAGES)
    st.sidebar.divider()
    tag = pick_asset() if page == "🔎 Ativo" else None
    admin_panel()

    try:
        {
            "🏭 Visão geral": page_overview,
            "🔎 Ativo": lambda: page_asset(tag),
            "🚨 Ocorrências": page_alerts,
            "🛠️ Ordens de serviço": page_work_orders,
            "📈 Indicadores": page_kpis,
            "🌐 Contexto externo": page_external,
            "🔍 Auditoria": page_audit,
        }[page]()
    except Exception as exc:
        st.error(f"Não foi possível consultar o banco: {type(exc).__name__}: {exc}")


main()
