"""Apoio inicial à decisão — da ocorrência detectada para a ação de manutenção.

O enunciado pede sugerir ações iniciais "com base no **cruzamento** entre os
dados dos sensores e o contexto técnico obtido". É literalmente o que acontece
aqui:

    leitura do sensor ─┐
                       ├─► motor de regras ─► rule_code ─┐
    limites (scraping)─┘                                 ├─► troubleshooting_guide
                                                         │      (scraping)
                                                         ▼
                                            causas prováveis + ações iniciais

O `rule_code` emitido pelo motor de regras é a mesma chave do guia coletado do
portal do fabricante. Nenhuma recomendação está escrita no código: **toda ação
sugerida vem do dado externo**. Trocar o guia no portal muda a recomendação sem
tocar em uma linha de Python — que é o objetivo de separar regra de conteúdo.

Quando o código não existe no guia (fonte ainda não coletada), o recomendador
devolve uma orientação genérica de verificação em campo, deixando explícito que
o contexto externo está faltando — em vez de devolver vazio silenciosamente.
"""

from typing import Any

from digitaltwin.models import Alert, Severity

# Prazo padrão por severidade, usado quando o guia não define um alvo.
_DEFAULT_DEADLINE_H = {
    Severity.CRITICO: 8,
    Severity.ALERTA: 24,
    Severity.INFO: 720,
}


def _as_list(value: Any) -> list[str]:
    """O JSONB volta como lista; tolera string única por robustez."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def build_recommendation(alert: Alert, guide: dict[str, Any] | None) -> str:
    """Monta o texto de apoio à decisão anexado à ocorrência."""
    deadline = _DEFAULT_DEADLINE_H[alert.severity]

    if guide is None:
        return (
            "Contexto técnico externo indisponível para este código "
            f"({alert.rule_code}). Ação inicial: inspeção em campo do ativo "
            f"{alert.asset_tag} e verificação da leitura do sensor. "
            f"Prazo sugerido: {deadline} h. "
            "Execute a RPA de scraping para restabelecer o guia do fabricante."
        )

    causes = _as_list(guide.get("probable_causes"))
    actions = _as_list(guide.get("recommended_actions"))
    priority = guide.get("priority") or alert.severity.value
    target = guide.get("target_hours") or deadline

    partes = [f"Sintoma: {guide.get('symptom', alert.rule_code)}."]
    if causes:
        partes.append("Causas prováveis: " + "; ".join(causes) + ".")
    if actions:
        numeradas = " ".join(
            f"{index}) {action}." for index, action in enumerate(actions, start=1)
        )
        partes.append("Ações iniciais: " + numeradas)
    partes.append(f"Prioridade {priority}; prazo alvo {target} h.")
    return " ".join(partes)


def enrich(alert: Alert, guide: dict[str, Any] | None) -> Alert:
    """Devolve o alerta com a recomendação e a proveniência do guia anexadas."""
    alert.recommendation = build_recommendation(alert, guide)
    alert.context = {
        **alert.context,
        "guia_encontrado": guide is not None,
        "guia_prioridade": (guide or {}).get("priority"),
        "guia_prazo_h": (guide or {}).get("target_hours"),
        "guia_fonte": (guide or {}).get("source_url"),
    }
    return alert
