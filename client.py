from __future__ import annotations

import logging
import sys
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
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from agent_base import a2a_call

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [Client] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("Client")

BASE_DIR = Path(__file__).parent
INVOICES_DIR = BASE_DIR / "invoices"
INVOICES_DIR.mkdir(exist_ok=True)
ORCHESTRATOR_URL = "http://localhost:9001"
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
        text, files = await a2a_call(
            ORCHESTRATOR_URL, msg,
            {"history": hist} if hist else None,
            timeout=180.0,
        )
    except httpx.ConnectError:
        return JSONResponse({
            "response": "The orchestrator (Agent 1) is unreachable. Please "
            "start server1.py (and server2-5.py).",
            "pdf_url": None,
        })
    except Exception as exc:
        log.exception("Error in /chat")
        return JSONResponse({"response": f"Error: {exc}", "pdf_url": None})

    pdf_url = None
    for fname, data, _mt in files:
        try:
            safe = Path(fname).name
            (INVOICES_DIR / safe).write_bytes(data)
            pdf_url = f"/invoices/{safe}"
        except Exception:
            log.exception("Could not save PDF artifact")
    log.info("Answer sent (PDF: %s)", pdf_url)
    return JSONResponse({"response": text or "(empty answer)",
                         "pdf_url": pdf_url})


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
