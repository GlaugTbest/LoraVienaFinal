"""
Main application server.
FastAPI + SQLite + SSE + serial ingestion.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import secrets
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

import serial
import serial.tools.list_ports
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import settings
from .database import Database

BASE_DIR = Path(__file__).resolve().parent
db = Database()
security = HTTPBasic()
sse_subscribers: list[asyncio.Queue[str]] = []


class SerialManager:
    def __init__(self, database: Database):
        self._db = database
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._status_lock = threading.Lock()
        self._status = {"connected": False, "port": None, "error": "Inicializando"}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="serial-reader", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def status(self) -> dict:
        with self._status_lock:
            return dict(self._status)

    def _set_status(self, connected: bool, port: Optional[str], error: Optional[str]) -> None:
        with self._status_lock:
            self._status = {"connected": connected, "port": port, "error": error}

    def _find_port(self) -> Optional[str]:
        if settings.SERIAL_PORT:
            return settings.SERIAL_PORT

        ports = list(serial.tools.list_ports.comports())
        if not ports:
            return None

        for port in ports:
            description = (port.description or "").lower()
            if any(token in description for token in ("pico", "cdc", "usb serial", "uart")):
                return port.device
        return ports[0].device

    def _run(self) -> None:
        baud = settings.SERIAL_BAUD
        retry_delay = max(1.0, settings.SERIAL_SCAN_INTERVAL)

        while not self._stop_event.is_set():
            port = self._find_port()
            if not port:
                self._set_status(False, None, "Dispositivo serial nao encontrado")
                self._stop_event.wait(retry_delay)
                continue

            try:
                with serial.Serial(port, baud, timeout=1) as connection:
                    self._set_status(True, port, None)
                    self._consume(connection)
            except serial.SerialException as exc:
                self._set_status(False, port, str(exc))
                self._stop_event.wait(retry_delay)

    def _consume(self, connection: serial.Serial) -> None:
        while not self._stop_event.is_set():
            try:
                raw = connection.readline().decode("utf-8", errors="ignore").strip()
            except serial.SerialException as exc:
                self._set_status(False, getattr(connection, "port", None), str(exc))
                return

            if not raw or not raw.startswith("{"):
                continue

            try:
                payload = json.loads(raw)
                temp = float(payload["temp"])
                ph = float(payload.get("ph", 0))
                rssi = int(payload.get("rssi", 0))
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                continue

            alerts = self._db.check_alerts(temp, ph)
            record = self._db.insert_reading(temp, ph, rssi)
            record["alerts"] = alerts
            broadcast(record)


serial_manager = SerialManager(db)


def build_runtime_payload() -> dict:
    return {
        "serial": serial_manager.status(),
        "db_readings": db.count_readings(),
        "uptime": db.get_uptime(),
    }


def build_bootstrap_payload() -> dict:
    return {
        "latest": db.get_latest() or {},
        "stats": db.get_stats(hours=24),
        "status": build_runtime_payload(),
        "alert_config": db.get_alert_config(),
    }


def broadcast(data: dict) -> None:
    message = json.dumps(data)
    for queue in list(sse_subscribers):
        try:
            queue.put_nowait(message)
        except Exception:
            continue


def verify_user(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    username_ok = secrets.compare_digest(credentials.username.encode(), settings.DASH_USER.encode())
    password_ok = secrets.compare_digest(credentials.password.encode(), settings.DASH_PASSWORD.encode())
    if not (username_ok and password_ok):
        raise HTTPException(
            status_code=401,
            detail="Credenciais invalidas",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


@asynccontextmanager
async def lifespan(_: FastAPI):
    serial_manager.start()
    yield
    serial_manager.stop()


app = FastAPI(title="LoRaDash", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/healthz")
async def healthz():
    return {"ok": True, "timestamp": datetime.now().isoformat(timespec="seconds")}


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, user: str = Depends(verify_user)):
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "user": user,
            "bootstrap_json": json.dumps(build_bootstrap_payload()),
        },
    )


@app.get("/api/bootstrap")
async def bootstrap(user: str = Depends(verify_user)):
    return build_bootstrap_payload()


@app.get("/api/status")
async def status(user: str = Depends(verify_user)):
    return build_runtime_payload()


@app.get("/api/history")
async def history(limit: int = 200, hours: Optional[int] = None, user: str = Depends(verify_user)):
    return {"data": db.get_readings(limit=limit, hours=hours)}


@app.get("/api/latest")
async def latest(user: str = Depends(verify_user)):
    return db.get_latest() or {}


@app.get("/api/stats")
async def stats(hours: int = 24, user: str = Depends(verify_user)):
    return db.get_stats(hours=hours)


@app.get("/api/alerts/config")
async def get_alert_config(user: str = Depends(verify_user)):
    return db.get_alert_config()


@app.post("/api/alerts/config")
async def set_alert_config(request: Request, user: str = Depends(verify_user)):
    body = await request.json()
    db.save_alert_config(
        temp_min=body.get("temp_min"),
        temp_max=body.get("temp_max"),
        ph_min=body.get("ph_min"),
        ph_max=body.get("ph_max"),
        enabled=body.get("enabled", True),
    )
    return {"ok": True}


@app.get("/api/alerts/history")
async def alert_history(limit: int = 50, user: str = Depends(verify_user)):
    return {"data": db.get_alert_history(limit)}


@app.delete("/api/alerts/history")
async def clear_alert_history(user: str = Depends(verify_user)):
    db.clear_alert_history()
    return {"ok": True}


@app.get("/api/export/csv")
async def export_csv(hours: Optional[int] = None, user: str = Depends(verify_user)):
    rows = db.get_readings(limit=100000, hours=hours)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "timestamp", "temperatura_c", "ph", "rssi_dbm"])
    for row in rows:
        writer.writerow([row["id"], row["timestamp"], row["temp"], row["ph"], row["rssi"]])
    output.seek(0)
    filename = f"leituras_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/stream")
async def sse_stream(request: Request, user: str = Depends(verify_user)):
    queue: asyncio.Queue[str] = asyncio.Queue()
    sse_subscribers.append(queue)

    async def generator():
        try:
            latest_row = db.get_latest()
            if latest_row:
                yield f"data: {json.dumps(latest_row)}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"data: {message}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            if queue in sse_subscribers:
                sse_subscribers.remove(queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Connection": "keep-alive",
            "Content-Encoding": "identity",
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/parametros")
async def list_parametros(ativos: bool = False, user: str = Depends(verify_user)):
    return {"data": db.get_parametros(apenas_ativos=ativos)}


@app.post("/api/parametros")
async def create_parametro(request: Request, user: str = Depends(verify_user)):
    body = await request.json()
    nome = (body.get("nome") or "").strip()
    if not nome:
        raise HTTPException(400, "Nome obrigatorio")
    return db.create_parametro(
        nome=nome,
        unidade=body.get("unidade", ""),
        descricao=body.get("descricao", ""),
    )


@app.put("/api/parametros/{pid}")
async def update_parametro(pid: int, request: Request, user: str = Depends(verify_user)):
    body = await request.json()
    nome = (body.get("nome") or "").strip()
    if not nome:
        raise HTTPException(400, "Nome obrigatorio")
    return db.update_parametro(
        pid=pid,
        nome=nome,
        unidade=body.get("unidade", ""),
        descricao=body.get("descricao", ""),
        ativo=body.get("ativo", True),
    )


@app.delete("/api/parametros/{pid}")
async def delete_parametro(pid: int, user: str = Depends(verify_user)):
    db.delete_parametro(pid)
    return {"ok": True}


@app.get("/api/registros")
async def list_registros(
    limit: int = 100,
    hours: Optional[int] = None,
    user: str = Depends(verify_user),
):
    return {"data": db.get_registros(limit=limit, hours=hours)}


@app.get("/api/registros/export/csv")
async def export_registros_csv(hours: Optional[int] = None, user: str = Depends(verify_user)):
    rows = db.export_registros_csv(hours=hours)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerows(rows)
    output.seek(0)
    filename = f"registros_manuais_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/registros")
async def create_registro(request: Request, user: str = Depends(verify_user)):
    body = await request.json()
    valores = body.get("valores", [])
    if not valores:
        raise HTTPException(400, "Informe pelo menos um valor")
    return db.create_registro(
        responsavel=body.get("responsavel", ""),
        observacao=body.get("observacao", ""),
        valores=valores,
    )


@app.delete("/api/registros/{rid}")
async def delete_registro(rid: int, user: str = Depends(verify_user)):
    db.delete_registro(rid)
    return {"ok": True}
