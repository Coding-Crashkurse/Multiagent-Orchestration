from __future__ import annotations

import base64
import logging
import sys
import uuid
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except Exception:
        pass

from dotenv import load_dotenv

load_dotenv()

import httpx
import uvicorn
from a2a.client import A2ACardResolver, A2AClient
from a2a.types import (
    FilePart,
    Message,
    MessageSendParams,
    Part,
    Role,
    SendMessageRequest,
    SendMessageSuccessResponse,
    Task,
    TextPart,
)
from a2a.utils import get_message_text
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [Client] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("Client")

BASE_DIR = Path(__file__).parent
INVOICES_DIR = BASE_DIR / "invoices"
INVOICES_DIR.mkdir(exist_ok=True)
ORCHESTRATOR_URL = "http://localhost:9001"
AGENT_CARD_PATH = "/.well-known/agent-card.json"
MAX_HISTORY_TURNS = 10

app = FastAPI(title="Vacation Booking")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")),
          name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


class ChatIn(BaseModel):
    message: str
    history: list[dict] | None = None


def _clean_history(hist: list[dict] | None) -> list[dict]:
    if not hist:
        return []
    out: list[dict] = []
    for h in hist[-MAX_HISTORY_TURNS:]:
        role = str(h.get("role", "")).strip()
        content = str(h.get("content", "")).strip()
        if role in ("user", "assistant") and content:
            out.append({"role": role, "content": content})
    return out


def _parse_task(result: Message | Task) -> tuple[str, str | None]:
    if isinstance(result, Message):
        return get_message_text(result) or "(empty answer)", None

    texts: list[str] = []
    if result.status and result.status.message:
        texts.append(get_message_text(result.status.message))
    for msg in result.history or []:
        if msg.role == Role.agent:
            texts.append(get_message_text(msg))

    pdf_name: str | None = None
    for art in result.artifacts or []:
        for p in art.parts:
            root = p.root
            if isinstance(root, TextPart):
                texts.append(root.text)
            elif isinstance(root, FilePart):
                f = root.file
                fname = getattr(f, "name", None) or art.name or "invoice.pdf"
                data = getattr(f, "bytes", None)
                if data:
                    try:
                        (INVOICES_DIR / fname).write_bytes(
                            base64.b64decode(data)
                        )
                        pdf_name = fname
                    except Exception:
                        log.exception("Could not save PDF artifact")
    seen, ordered = set(), []
    for t in texts:
        t = (t or "").strip()
        if t and t not in seen:
            seen.add(t)
            ordered.append(t)
    return ("\n\n".join(ordered) or "(empty answer)"), pdf_name


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.post("/chat")
async def chat(body: ChatIn):
    msg = (body.message or "").strip()
    if not msg:
        return JSONResponse({"response": "Please enter a message.",
                             "pdf_url": None})
    hist = _clean_history(body.history)
    log.info("Request: %s (history: %d entries)", msg, len(hist))
    try:
        async with httpx.AsyncClient(timeout=180.0) as hc:
            resolver = A2ACardResolver(hc, ORCHESTRATOR_URL,
                                       agent_card_path=AGENT_CARD_PATH)
            card = await resolver.get_agent_card()
            client = A2AClient(hc, agent_card=card)
            req = SendMessageRequest(
                id=uuid.uuid4().hex,
                params=MessageSendParams(
                    message=Message(
                        role=Role.user,
                        parts=[Part(root=TextPart(text=msg))],
                        message_id=uuid.uuid4().hex,
                        kind="message",
                    ),
                    metadata={"history": hist} if hist else None,
                ),
            )
            resp = await client.send_message(req)
    except httpx.ConnectError:
        return JSONResponse({
            "response": "The orchestrator (Agent 1) is unreachable. Please "
            "start server1.py (and server2-5.py).",
            "pdf_url": None,
        })
    except Exception as exc:
        log.exception("Error in /chat")
        return JSONResponse({"response": f"Error: {exc}", "pdf_url": None})

    root = resp.root
    if not isinstance(root, SendMessageSuccessResponse):
        return JSONResponse({
            "response": f"Error from orchestrator: {root.error.message}",
            "pdf_url": None,
        })
    text, pdf_name = _parse_task(root.result)
    pdf_url = f"/invoices/{pdf_name}" if pdf_name else None
    log.info("Answer sent (PDF: %s)", pdf_name)
    return JSONResponse({"response": text, "pdf_url": pdf_url})


@app.get("/invoices/{filename}")
async def get_invoice(filename: str, dl: int = 0):
    safe = Path(filename).name
    fpath = INVOICES_DIR / safe
    if not fpath.exists() or fpath.suffix.lower() != ".pdf":
        return JSONResponse({"error": "Invoice not found"}, status_code=404)
    disposition = "attachment" if dl else "inline"
    return FileResponse(
        str(fpath),
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{safe}"'},
    )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
