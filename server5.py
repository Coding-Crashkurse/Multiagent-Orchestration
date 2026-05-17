from __future__ import annotations

import base64
import logging
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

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
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentSkill,
    FilePart,
    FileWithBytes,
    Part,
)
from a2a.utils import new_agent_text_message
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("Invoice Agent")

PORT = 9005
AGENT_CARD_PATH = "/.well-known/agent-card.json"
INVOICES_DIR = Path(__file__).parent / "invoices"
INVOICES_DIR.mkdir(exist_ok=True)
DEFAULT_CUSTOMER = "Valued customer"


def make_llm() -> ChatOpenAI:
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Please set it in the .env file."
        )
    return ChatOpenAI(model="gpt-4o-mini", temperature=0)


class InvoiceItem(BaseModel):
    service: str = Field(description="Flight, Hotel or Car rental")
    description: str
    booking_number: str = Field(
        default="",
        description="The REAL booking number (e.g. FB-/HB-/CB-...). Only "
        "fill in if the service was actually bindingly booked. Do NOT "
        "include offers without a booking number.",
    )
    price_eur: float


class InvoiceData(BaseModel):
    customer: str = Field(
        default=DEFAULT_CUSTOMER,
        description="Customer name from the text ('Customer: ...').",
    )
    items: list[InvoiceItem] = Field(default_factory=list)


def build_pdf(customer: str, items: list[InvoiceItem]) -> tuple[Path, str]:
    filename = f"invoice_{uuid.uuid4().hex[:12]}.pdf"
    path = INVOICES_DIR / filename
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4, title="Travel Invoice")
    flow = [
        Paragraph("Travel Invoice", styles["Title"]),
        Spacer(1, 8 * mm),
        Paragraph(f"Customer: {customer}", styles["Normal"]),
        Paragraph(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                  styles["Normal"]),
        Paragraph(f"Invoice number: {filename.replace('.pdf', '').upper()}",
                  styles["Normal"]),
        Spacer(1, 8 * mm),
    ]
    data = [["Service", "Description", "Booking no.", "Price (EUR)"]]
    total = 0.0
    for it in items:
        total += it.price_eur
        data.append([
            it.service,
            Paragraph(it.description, styles["Normal"]),
            it.booking_number or "-",
            f"{it.price_eur:.2f}",
        ])
    data.append(["", "", "Total", f"{total:.2f}"])
    table = Table(data, colWidths=[28 * mm, 82 * mm, 30 * mm, 30 * mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e6f5c")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e8f5e9")),
        ("FONTNAME", (-2, -1), (-1, -1), "Helvetica-Bold"),
        ("ALIGN", (-1, 1), (-1, -1), "RIGHT"),
    ]))
    flow += [
        table,
        Spacer(1, 10 * mm),
        Paragraph("Thank you for your booking - have a good trip!",
                  styles["Italic"]),
    ]
    doc.build(flow)
    return path, filename


class InvoiceExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_text = context.get_user_input()
        log.info("Invoice request received (%d chars)", len(user_text))
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.submit()
        await updater.start_work()

        llm = make_llm().with_structured_output(InvoiceData)
        prompt = (
            "Extract from the following text the customer name and ONLY the "
            "services that were BINDINGLY BOOKED and carry a real booking "
            "number (e.g. FB-/HB-/CB-...) or the marker 'BOOKING "
            "CONFIRMED'. NEVER include: non-binding offers ('NON-BINDING "
            "OFFER', 'NOTHING was booked', 'Estimated total price'), "
            "flight/hotel suggestions, alternatives, 'no ... found', "
            "follow-up questions. Every item MUST have a booking_number. If "
            "there is no bindingly booked service, return an EMPTY list. "
            "'price_eur' = total price of the service in EUR.\n\n"
            f"{user_text}"
        )
        try:
            inv: InvoiceData = await llm.ainvoke(prompt)
        except Exception as exc:
            log.exception("Extraction failed")
            await updater.complete(new_agent_text_message(
                f"Invoice could not be created: {exc}",
                context.context_id, context.task_id))
            return

        booking_re = re.compile(r"[FHC]B-[0-9A-Fa-f]{6,}")
        valid = [it for it in inv.items
                 if it.booking_number
                 and booking_re.search(it.booking_number)]
        if not valid:
            log.info("No items with a real booking number -> no PDF.")
            await updater.complete(new_agent_text_message(
                "No bindingly booked services - no invoice created (only a "
                "non-binding offer).",
                context.context_id, context.task_id))
            return

        path, filename = build_pdf(inv.customer or DEFAULT_CUSTOMER, valid)
        total = sum(i.price_eur for i in valid)
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        log.info("Invoice created: %s (%d items, %.2f EUR)",
                 filename, len(valid), total)

        await updater.add_artifact(
            [Part(root=FilePart(file=FileWithBytes(
                bytes=b64, mime_type="application/pdf", name=filename)))],
            name=filename,
        )
        await updater.complete(new_agent_text_message(
            f"Invoice {filename} created ({len(valid)} items, "
            f"total {total:.2f} EUR).",
            context.context_id, context.task_id))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.failed(new_agent_text_message(
            "Cancellation not supported.",
            context.context_id, context.task_id))


AGENT_CARD = AgentCard(
    name="Invoice Agent",
    description=(
        "Specialized in invoices. Creates a total PDF invoice from "
        "bindingly booked travel services and returns it as a file."
    ),
    version="1.0.0",
    url=f"http://localhost:{PORT}",
    capabilities=AgentCapabilities(streaming=False, push_notifications=False),
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain", "application/pdf"],
    skills=[
        AgentSkill(
            id="invoice_generation",
            name="Invoice generation",
            description=(
                "Creates a total PDF invoice from booked flight, hotel and "
                "car rental services."
            ),
            tags=["invoice", "pdf", "billing", "receipt"],
            input_modes=["text/plain"],
            output_modes=["application/pdf", "text/plain"],
            examples=[
                "Create the total invoice for the booked trip",
                "Invoice as PDF for flight, hotel and rental car",
            ],
        )
    ],
)


def main() -> None:
    handler = DefaultRequestHandler(
        agent_executor=InvoiceExecutor(), task_store=InMemoryTaskStore()
    )
    app = A2AStarletteApplication(
        agent_card=AGENT_CARD, http_handler=handler
    ).build(agent_card_url=AGENT_CARD_PATH)
    log.info("Starting invoice agent on http://localhost:%s", PORT)
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
