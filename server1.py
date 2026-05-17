from __future__ import annotations

import logging
import os
import re
import sys
from pathlib import Path
from typing import TypedDict

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except Exception:
        pass

from dotenv import load_dotenv

load_dotenv()

import httpx
from a2a.client import A2ACardResolver
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from agent_base import (
    AGENT_CARD_PATH,
    a2a_call,
    emit_text,
    emit_text_and_file,
    make_card,
    request_metadata,
    serve,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("Orchestrator")

PORT = 9001
INVOICES_DIR = Path(__file__).parent / "invoices"
INVOICES_DIR.mkdir(exist_ok=True)
DEFAULT_CUSTOMER = "Valued customer"

SUB_AGENTS = {
    "flight": "http://localhost:9002",
    "hotel": "http://localhost:9003",
    "car": "http://localhost:9004",
}

INVOICE_AGENT_URL = "http://localhost:9005"

_BOOKING_MARKER = re.compile(r"\b[FHC]B-[0-9A-Fa-f]{6,}\b")


def make_llm() -> ChatOpenAI:
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Please set it in the .env file."
        )
    return ChatOpenAI(model="gpt-4o-mini", temperature=0)


async def call_sub_agent(
    name: str, base_url: str, message: str,
    history: list[dict] | None = None,
) -> str:
    log.info("Delegating to '%s' (%s): %s", name, base_url, message)
    try:
        meta = {"history": history} if history else None
        text, _files = await a2a_call(base_url, message, meta)
        log.info("Reply from '%s': %s", name,
                 text.replace("\n", " | ")[:200])
        return text or "(empty answer)"
    except httpx.ConnectError:
        return (
            f"The {name} service is currently unreachable. Please make sure "
            f"it is running ({base_url})."
        )
    except Exception as exc:
        log.exception("Error calling '%s'", name)
        return f"An error occurred while calling the {name} service: {exc}"


async def call_invoice_agent(
    customer: str, joined_results: str
) -> tuple[str | None, bytes | None, str | None]:
    payload = (
        f"Customer: {customer}\n\n"
        f"Create the total invoice as PDF from the following bindingly "
        f"booked services:\n\n{joined_results}"
    )
    log.info("Delegating to invoice agent (%s) for customer '%s'",
             INVOICE_AGENT_URL, customer)
    try:
        text, files = await a2a_call(INVOICE_AGENT_URL, payload)
        if files:
            fname, data, _mt = files[0]
            return text, data, fname
        return text or "(no invoice received)", None, None
    except httpx.ConnectError:
        return ("The invoice service is unreachable "
                f"({INVOICE_AGENT_URL}).", None, None)
    except Exception as exc:
        log.exception("Error calling the invoice agent")
        return f"Error calling the invoice agent: {exc}", None, None


class RoutePlan(BaseModel):
    is_travel_related: bool = Field(
        description="True only if it is about flight/hotel/car/vacation."
    )
    is_capability_question: bool = Field(
        default=False,
        description="True if the user asks a meta/capability question "
        "(e.g. 'what can you do?', 'what can I ask you?', 'who are you?', "
        "'help', 'how does this work?') instead of a concrete travel "
        "request. Takes precedence over is_travel_related.",
    )
    rejection_reason: str = Field(
        default="",
        description="Polite refusal in English, if neither travel-related "
        "nor a capability question.",
    )
    booking_confirmed: bool = Field(
        default=False,
        description="ONLY True if the CURRENT customer message is an "
        "explicit, binding booking confirmation (e.g. 'I book this "
        "bindingly', 'yes, book it bindingly', 'place the binding order "
        "now'). A mere request, a wish, or 'book me...' without explicit "
        "bindingness is NOT a confirmation -> False.",
    )
    customer_name: str = Field(
        default=DEFAULT_CUSTOMER,
        description="Customer name from the request, otherwise "
        "'Valued customer'.",
    )
    flight_instruction: str = Field(
        default="",
        description="Concrete instruction for the flight agent incl. places "
        "and date (YYYY-MM-DD). Leave empty if no flight wanted.",
    )
    hotel_instruction: str = Field(
        default="",
        description="Concrete instruction for the hotel agent incl. place, "
        "check-in/check-out (YYYY-MM-DD). Leave empty if no hotel wanted.",
    )
    car_instruction: str = Field(
        default="",
        description="Concrete instruction for the car agent incl. place, "
        "pickup/return date (YYYY-MM-DD). Leave empty if no car wanted.",
    )


class BookingState(TypedDict, total=False):
    user_message: str
    plan: list[str]
    flight_task: str
    hotel_task: str
    car_task: str
    flight_result: str
    hotel_result: str
    car_result: str
    customer_name: str
    invoice_path: str
    invoice_filename: str
    invoice_note: str
    final_response: str
    is_travel_related: bool
    is_capability_question: bool
    rejection_reason: str
    booking_confirmed: bool
    history: list[dict]


def render_history(hist: list[dict] | None, limit: int = 10) -> str:
    if not hist:
        return ""
    lines = []
    for h in hist[-limit:]:
        role = "Customer" if h.get("role") == "user" else "Assistant"
        content = str(h.get("content", "")).strip().replace("\n", " ")
        if content:
            lines.append(f"{role}: {content[:500]}")
    return "\n".join(lines)


_AGENT_CARD_CACHE: dict[str, str] = {}


async def _load_agent_cards() -> None:
    if _AGENT_CARD_CACHE:
        return
    summ, friendly = [], []
    async with httpx.AsyncClient(timeout=10.0) as hc:
        for key, url in SUB_AGENTS.items():
            try:
                resolver = A2ACardResolver(
                    hc, url, agent_card_path=AGENT_CARD_PATH
                )
                card = await resolver.get_agent_card()
                skills = "; ".join(
                    f"{s.name} ({', '.join(s.tags)})"
                    for s in card.skills
                )
                summ.append(f"- '{key}': {card.name} - {card.description} "
                            f"Skills: {skills}")
                ex = []
                for s in card.skills:
                    ex += list(s.examples)
                ex_txt = ("  Examples: "
                          + "; ".join(f'"{e}"' for e in ex[:3])) if ex else ""
                friendly.append(
                    f"- {card.name}: {card.description}{ex_txt}"
                )
            except Exception:
                summ.append(f"- '{key}': (card unreachable) {url}")
    _AGENT_CARD_CACHE["summary"] = "\n".join(summ)
    _AGENT_CARD_CACHE["capability"] = "\n".join(friendly)


async def agent_card_summary() -> str:
    await _load_agent_cards()
    return _AGENT_CARD_CACHE.get("summary", "")


async def capability_text() -> str:
    await _load_agent_cards()
    own_skills = "\n".join(
        f"- {s['name']}: {s['description']}" for s in ORCH_SKILLS
    )
    examples = []
    for s in ORCH_SKILLS:
        examples += list(s.get("examples", []))
    ex_txt = "; ".join(f'"{e}"' for e in examples[:4])
    agents = _AGENT_CARD_CACHE.get("capability", "")
    return (
        f"I am {ORCH_NAME}. {ORCH_DESCRIPTION}\n\n"
        f"My capabilities:\n{own_skills}\n\n"
        f"For this I coordinate these specialists:\n{agents}\n\n"
        f"Examples you can say: {ex_txt}"
    )


async def analyze_request(state: BookingState) -> dict:
    cards = await agent_card_summary()
    _hist_text = render_history(state.get("history"))
    llm = make_llm().with_structured_output(RoutePlan)
    prompt = (
        "You are the orchestrator of a vacation booking system. The "
        "following specialized sub-agents are available:\n"
        f"{cards}\n\n"
        "You are a pure router/aggregator and have NO own knowledge about "
        "which destinations, flights, hotels or rental cars are actually "
        "available - that knowledge lives solely in the sub-agents. "
        "Therefore make NO assumptions about availability, departure "
        "airports or catalogs.\n"
        "Analyze the following customer request. Decide only whether it is "
        "travel-related (flight/hotel/car/vacation). If yes, formulate for "
        "EACH needed agent a concrete instruction in a full sentence, "
        "passing the places, dates and number of persons mentioned by the "
        "customer as literally as possible. Use the date format "
        "YYYY-MM-DD; if the customer gives no year, take the next plausible "
        "year. Do not invent missing data. Leave the instruction empty if "
        "the respective service is not wanted.\n"
        "META/CAPABILITY: If the user asks what you can do, what they may "
        "ask, who you are, how this works, or asks for help (e.g. 'hi, what "
        "can I ask you?', 'what can you do?', 'help'), set "
        "is_capability_question=true (precedence over everything else). Do "
        "NOT formulate a refusal then.\n"
        "If the request is NEITHER travel-related NOR a capability "
        "question, set is_travel_related=false and formulate a polite "
        "refusal in English explaining that you only help with vacation "
        "bookings (flights, hotels, rental cars).\n"
        "INTENT: Set booking_confirmed to True only if the CURRENT message "
        "is an explicit binding booking confirmation (e.g. 'I book this "
        "bindingly'). If it refers to an offer mentioned earlier in the "
        "conversation, take its destination, dates, number of persons and "
        "name from the history into the instructions.\n"
        "Take the prior conversation into account: for follow-up requests "
        "(e.g. 'and a hotel too', 'rather on the 16th') fill missing data "
        "like destination, date, number of persons or name from the "
        "history so the instructions are complete.\n\n"
        f"{('Prior conversation:\n' + _hist_text + chr(10) + chr(10)) if _hist_text else ''}"
        f"Current customer request: {state['user_message']}"
    )
    plan_obj: RoutePlan = await llm.ainvoke(prompt)
    plan: list[str] = []
    if plan_obj.flight_instruction.strip():
        plan.append("flight")
    if plan_obj.hotel_instruction.strip():
        plan.append("hotel")
    if plan_obj.car_instruction.strip():
        plan.append("car")
    if plan_obj.is_travel_related and not plan:
        plan_obj.is_travel_related = False
        plan_obj.rejection_reason = (
            "I'm happy to help with your vacation booking! Please tell me "
            "your destination, the travel dates and whether you need a "
            "flight, hotel and/or rental car."
        )
    name = (plan_obj.customer_name or "").strip() or DEFAULT_CUSTOMER
    log.info("Routing: travel=%s plan=%s name=%s confirmed=%s",
             plan_obj.is_travel_related, plan, name,
             plan_obj.booking_confirmed)

    intent_txt = (
        " This is a BINDING booking - please book bindingly."
        if plan_obj.booking_confirmed else
        " This is a non-binding search/offer request - do NOT book "
        "bindingly, only create a non-binding offer."
    )

    def _with_name(instruction: str) -> str:
        instruction = instruction.strip()
        if not instruction:
            return instruction
        if name != DEFAULT_CUSTOMER:
            instruction = f"{instruction} Name: {name}."
        return f"{instruction}{intent_txt}"

    return {
        "is_travel_related": plan_obj.is_travel_related,
        "is_capability_question": plan_obj.is_capability_question,
        "rejection_reason": plan_obj.rejection_reason,
        "customer_name": name,
        "plan": plan,
        "flight_task": _with_name(plan_obj.flight_instruction),
        "hotel_task": _with_name(plan_obj.hotel_instruction),
        "car_task": _with_name(plan_obj.car_instruction),
        "booking_confirmed": plan_obj.booking_confirmed,
    }


def route_after_analyze(state: BookingState) -> str:
    if state.get("is_capability_question"):
        return "capability_node"
    if not state.get("is_travel_related"):
        return "reject_node"
    return "book_flight"


async def capability_node(state: BookingState) -> dict:
    return {"final_response": await capability_text()}


def reject_node(state: BookingState) -> dict:
    return {
        "final_response": state.get("rejection_reason")
        or "Sorry, this question is outside my scope. I can help you with "
        "vacation bookings (flights, hotels, rental cars)!"
    }


async def book_flight(state: BookingState) -> dict:
    if "flight" not in state.get("plan", []):
        return {}
    res = await call_sub_agent("flight booking", SUB_AGENTS["flight"],
                               state["flight_task"], state.get("history"))
    return {"flight_result": res}


async def book_hotel(state: BookingState) -> dict:
    if "hotel" not in state.get("plan", []):
        return {}
    res = await call_sub_agent("hotel booking", SUB_AGENTS["hotel"],
                               state["hotel_task"], state.get("history"))
    return {"hotel_result": res}


async def book_car(state: BookingState) -> dict:
    if "car" not in state.get("plan", []):
        return {}
    res = await call_sub_agent("car rental", SUB_AGENTS["car"],
                               state["car_task"], state.get("history"))
    return {"car_result": res}


async def generate_invoice(state: BookingState) -> dict:
    if not state.get("booking_confirmed"):
        log.info("No binding confirmation -> no invoice.")
        return {}
    results = []
    for key, label in (("flight_result", "Flight"),
                       ("hotel_result", "Hotel"),
                       ("car_result", "Car rental")):
        if state.get(key):
            results.append(f"=== {label} ===\n{state[key]}")
    if not results:
        return {}
    joined = "\n\n".join(results)
    if not (_BOOKING_MARKER.search(joined)
            or "BOOKING CONFIRMED" in joined.upper()):
        log.info("No real booking in the results -> no invoice.")
        return {}
    text, pdf_bytes, filename = await call_invoice_agent(
        state.get("customer_name", DEFAULT_CUSTOMER), joined
    )
    if not pdf_bytes or not filename:
        log.warning("Invoice agent returned no PDF: %s", text)
        return {"invoice_note": text or ""}
    path = INVOICES_DIR / filename
    try:
        path.write_bytes(pdf_bytes)
    except Exception:
        log.exception("Could not save PDF")
        return {}
    log.info("Invoice received from invoice agent: %s", filename)
    return {"invoice_path": str(path), "invoice_filename": filename}


def compose_response(state: BookingState) -> dict:
    if state.get("invoice_filename"):
        intro = "Here is the summary of your vacation booking:\n"
    else:
        intro = "Here is the answer to your request:\n"
    parts = [intro]
    if state.get("flight_result"):
        parts.append("FLIGHT\n" + state["flight_result"])
    if state.get("hotel_result"):
        parts.append("HOTEL\n" + state["hotel_result"])
    if state.get("car_result"):
        parts.append("CAR RENTAL\n" + state["car_result"])
    has_results = any(state.get(k) for k in
                      ("flight_result", "hotel_result", "car_result"))
    if state.get("invoice_filename"):
        parts.append(
            "The total invoice was created as PDF by the invoice agent: "
            f"{state['invoice_filename']} (attached / at "
            f"/invoices/{state['invoice_filename']})."
        )
    elif has_results and not state.get("booking_confirmed"):
        parts.append(
            "This is a non-binding offer. Write \"I book this bindingly\" "
            "to finalize the booking - then I create the invoice as PDF."
        )
    elif state.get("invoice_note"):
        parts.append(state["invoice_note"])
    if len(parts) == 1:
        parts.append("Unfortunately no booking could be made.")
    return {"final_response": "\n\n".join(parts)}


def build_graph():
    g = StateGraph(BookingState)
    g.add_node("analyze_request", analyze_request)
    g.add_node("reject_node", reject_node)
    g.add_node("capability_node", capability_node)
    g.add_node("book_flight", book_flight)
    g.add_node("book_hotel", book_hotel)
    g.add_node("book_car", book_car)
    g.add_node("generate_invoice", generate_invoice)
    g.add_node("compose_response", compose_response)

    g.add_edge(START, "analyze_request")
    g.add_conditional_edges(
        "analyze_request",
        route_after_analyze,
        {"reject_node": "reject_node",
         "capability_node": "capability_node",
         "book_flight": "book_flight"},
    )
    g.add_edge("reject_node", END)
    g.add_edge("capability_node", END)
    g.add_edge("book_flight", "book_hotel")
    g.add_edge("book_hotel", "book_car")
    g.add_edge("book_car", "generate_invoice")
    g.add_edge("generate_invoice", "compose_response")
    g.add_edge("compose_response", END)
    return g.compile()


GRAPH = build_graph()


class OrchestratorExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_text = context.get_user_input()
        history = request_metadata(context).get("history") or []
        log.info("=== New orchestrator request: %s (history: %d) ===",
                 user_text, len(history))
        try:
            final_state = await GRAPH.ainvoke(
                {"user_message": user_text, "history": history}
            )
        except Exception as exc:
            log.exception("Orchestrator graph failed")
            await emit_text(event_queue, context,
                            f"Internal orchestrator error: {exc}")
            return

        response_text = final_state.get(
            "final_response", "(no answer produced)"
        )
        invoice_path = final_state.get("invoice_path")
        if invoice_path and Path(invoice_path).exists():
            pdf_bytes = Path(invoice_path).read_bytes()
            await emit_text_and_file(
                event_queue, context, response_text, pdf_bytes,
                final_state["invoice_filename"], "application/pdf",
            )
        else:
            await emit_text(event_queue, context, response_text)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await emit_text(event_queue, context, "Cancellation not supported.")


ORCH_NAME = "Vacation Orchestrator"
ORCH_DESCRIPTION = (
    "Coordinates vacation bookings: analyzes requests, delegates to "
    "specialized agents for flight, hotel and rental car, first creates a "
    "non-binding offer and only books on explicit binding confirmation - "
    "then the invoice agent generates the PDF invoice. Takes the "
    "conversation history into account for follow-up questions and provides "
    "information about its own capabilities."
)
ORCH_SKILLS = [
    {
        "id": "vacation_planning",
        "name": "Vacation planning & non-binding offer",
        "description": (
            "Plans complete trips (flight, hotel, rental car) and first "
            "delivers a NON-BINDING offer with prices - nothing is booked "
            "until you explicitly confirm."
        ),
        "tags": ["vacation", "travel", "offer", "trip", "planning"],
        "examples": [
            "I want to go to Mallorca from 15-22 August 2025, flight and "
            "hotel for Markus Mueller",
            "What does a trip to Rome with a rental car cost?",
            "Plan a trip to New York for 2 people",
        ],
    },
    {
        "id": "binding_booking_invoice",
        "name": "Binding booking & PDF invoice",
        "description": (
            "Performs the booking only on explicit binding confirmation and "
            "lets the invoice agent create the total PDF invoice."
        ),
        "tags": ["booking", "binding", "invoice", "pdf", "billing"],
        "examples": [
            "I book this bindingly",
            "Yes, book it bindingly and create the invoice",
        ],
    },
    {
        "id": "follow_up_dialog",
        "name": "Context-aware follow-up questions",
        "description": (
            "Understands follow-up requests based on the prior conversation "
            "(e.g. 'and a rental car too', 'rather on the 16th')."
        ),
        "tags": ["history", "context", "follow-up", "conversation"],
        "examples": [
            "and a rental car too",
            "rather from the 16th to the 23rd",
        ],
    },
    {
        "id": "assistant_help",
        "name": "Capability information",
        "description": (
            "Answers meta/capability questions about what the assistant can "
            "do and how it works."
        ),
        "tags": ["help", "capabilities", "info", "assistant"],
        "examples": [
            "What can you do?",
            "What can I ask you?",
            "How does this work?",
        ],
    },
]

AGENT_CARD = make_card(
    name=ORCH_NAME,
    description=ORCH_DESCRIPTION,
    port=PORT,
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain", "application/pdf"],
    skills=ORCH_SKILLS,
)


def main() -> None:
    serve(AGENT_CARD, OrchestratorExecutor(), PORT, "Orchestrator")


if __name__ == "__main__":
    main()
