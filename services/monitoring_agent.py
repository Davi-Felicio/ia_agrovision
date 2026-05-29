from dataclasses import dataclass
from collections import Counter
from services import config

MAX_HISTORY_MESSAGES = 8


@dataclass(frozen=True)
class AgentProfile:
    name: str
    role: str
    goal: str


AGENT_PROFILE = AgentProfile(
    name="Agente AgroVision",
    role="triagem operacional de eventos",
    goal="Analisar detecções recentes, explicar riscos e sugerir a próxima ação.",
)


def _system_prompt() -> str:
    return (
        f"Você é o {AGENT_PROFILE.name}, um agente de {AGENT_PROFILE.role}. "
        f"Objetivo: {AGENT_PROFILE.goal} "
        "Trate os dados como monitoramento operacional autorizado de ambiente real. "
        "Responda em português do Brasil, de forma direta e útil. "
        "Use os eventos fornecidos como fonte principal. "
        "Não invente dados que não aparecem no contexto. "
        "Não tente identificar pessoas individualmente; fale apenas sobre eventos, riscos e próximas ações. "
        "Quando fizer sentido, organize a resposta em: Leitura, Risco e Recomendação."
    )


def build_event_context(events: list) -> str:
    if not events:
        return "Contexto operacional: nenhum evento registrado ainda."

    labels = [e["label"] for e in events]
    dist = Counter(labels)
    avg_conf = sum(e["confidence"] for e in events) / len(events)
    recent = events[0]

    lines = [
        "Contexto operacional para o agente:",
        f"- Eventos considerados: {len(events)}",
        f"- Evento mais recente: {recent['label']} em {recent['event_time']} (confiança: {recent['confidence']:.2f})",
        f"- Distribuição recente: {', '.join(f'{k}: {v}' for k, v in dist.items())}",
        f"- Confiança média: {avg_conf:.2f}",
        "",
        "Eventos recentes:",
    ]
    for e in events[:10]:
        lines.append(f"  - {e['event_time']} | {e['label']} | conf: {e['confidence']:.2f}")

    return "\n".join(lines)


def normalize_history(history: list) -> list:
    valid = [m for m in history if m.get("role") in ("user", "assistant") and m.get("content")]
    return valid[-MAX_HISTORY_MESSAGES:]


def build_agent_messages(question: str, history: list, events: list, weather_ctx: str = "") -> list:
    messages = [
        {"role": "system", "content": _system_prompt()},
        {"role": "system", "content": build_event_context(events)},
    ]
    if weather_ctx:
        messages.append({"role": "system", "content": weather_ctx})
    messages.extend(normalize_history(history))
    messages.append({"role": "user", "content": question})
    return messages


def get_status(events: list) -> dict:
    return {
        "name": AGENT_PROFILE.name,
        "role": AGENT_PROFILE.role,
        "goal": AGENT_PROFILE.goal,
        "model": config.OLLAMA_MODEL,
        "events_in_context": len(events),
        "context_preview": build_event_context(events)[:500],
    }
