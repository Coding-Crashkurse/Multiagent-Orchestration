from __future__ import annotations

import logging
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except Exception:
        pass

from dotenv import load_dotenv

load_dotenv()

import uvicorn
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.apps import A2AStarletteApplication
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentSkill,
)
from a2a.utils import new_agent_text_message
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

AGENT_CARD_PATH = "/.well-known/agent-card.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)


def make_llm() -> ChatOpenAI:
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Please set it in the .env file."
        )
    return ChatOpenAI(model="gpt-4o-mini", temperature=0)


class LangGraphAgentExecutor(AgentExecutor):
    def __init__(self, system_prompt: str, tools: list, agent_label: str):
        self.log = logging.getLogger(agent_label)
        self.agent = create_react_agent(make_llm(), tools, prompt=system_prompt)
        self.agent_label = agent_label

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_text = context.get_user_input()
        history = (context.metadata or {}).get("history") or []
        messages: list[dict] = []
        for h in history[-10:]:
            role = h.get("role")
            content = str(h.get("content", "")).strip()
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_text})
        self.log.info("Incoming request: %s (history: %d)",
                       user_text, len(messages) - 1)
        try:
            result = await self.agent.ainvoke({"messages": messages})
            answer = result["messages"][-1].content
            if isinstance(answer, list):
                answer = " ".join(
                    str(b.get("text", b)) if isinstance(b, dict) else str(b)
                    for b in answer
                )
            answer = str(answer).strip() or "(no answer)"
        except Exception as exc:
            self.log.exception("Agent error")
            answer = f"[{self.agent_label}] Internal error: {exc}"

        self.log.info("Answer: %s", answer.replace("\n", " | ")[:300])
        await event_queue.enqueue_event(
            new_agent_text_message(answer, context.context_id, context.task_id)
        )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await event_queue.enqueue_event(
            new_agent_text_message(
                "Cancellation is not supported by this agent.",
                context.context_id,
                context.task_id,
            )
        )


def build_agent_card(
    *, name: str, description: str, port: int, skill: AgentSkill
) -> AgentCard:
    return AgentCard(
        name=name,
        description=description,
        version="1.0.0",
        url=f"http://localhost:{port}",
        capabilities=AgentCapabilities(streaming=False, push_notifications=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[skill],
    )


def run_agent_server(
    *,
    name: str,
    description: str,
    port: int,
    skill: AgentSkill,
    system_prompt: str,
    tools: list,
) -> None:
    card = build_agent_card(
        name=name, description=description, port=port, skill=skill
    )
    executor = LangGraphAgentExecutor(system_prompt, tools, name)
    handler = DefaultRequestHandler(
        agent_executor=executor, task_store=InMemoryTaskStore()
    )
    app = A2AStarletteApplication(agent_card=card, http_handler=handler).build(
        agent_card_url=AGENT_CARD_PATH
    )
    logging.getLogger(name).info(
        "Starting '%s' on http://localhost:%s (card: %s)",
        name,
        port,
        AGENT_CARD_PATH,
    )
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")
