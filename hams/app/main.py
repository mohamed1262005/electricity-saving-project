"""
main.py - the FastAPI application: the four steps of the video in action.

  1. RECEIVE  POST /readings   (the device sends one reading per second)
  2. CHECK    services.evaluate_reading
  3. STORE    services.process_reading  -> SQLite
  4. SEND     manager.broadcast         -> every WebSocket client (/ws)
"""
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import services
from .database import get_db, init_db
from .models import Reading
from .schemas import ReadingIn, ReadingOut, Status
from .websocket_manager import manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # runs once when the server starts
    yield


app = FastAPI(
    title="Live Data Server",
    description="Receives readings (time, current, voltage), checks them, "
    "stores them and sends them live to connected clients.",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok", "websocket_clients": manager.count}


# `async def` on purpose: the readings arrive one at a time, so the
# "compare with the previous reading" logic can never run twice at once.
# (SQLite calls are fast; for one reading per second this is perfectly fine.)
@app.post("/readings", response_model=ReadingOut, status_code=201)
async def receive_reading(payload: ReadingIn, db: Session = Depends(get_db)):
    reading = services.process_reading(db, payload)  # steps 2 + 3
    result = ReadingOut.model_validate(reading)
    await manager.broadcast({"type": "reading", "data": result.model_dump(mode="json")})  # step 4
    return result


@app.get("/readings", response_model=list[ReadingOut])
def list_readings(
    limit: int = Query(50, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    status: Optional[Status] = Query(None, description="Only this status"),
    db: Session = Depends(get_db),
):
    """Stored readings, newest first."""
    query = select(Reading).order_by(Reading.id.desc()).offset(offset).limit(limit)
    if status:
        query = query.where(Reading.status == status)
    return db.scalars(query).all()


@app.get("/readings/{reading_id}", response_model=ReadingOut)
def get_reading(reading_id: int, db: Session = Depends(get_db)):
    reading = db.get(Reading, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail=f"Reading {reading_id} not found")
    return reading


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        await websocket.send_json(
            {"type": "welcome", "message": "Connected. Readings will arrive live."}
        )
        while True:
            # We do not expect messages from the client, but we must keep
            # listening: this is how we find out that the client left.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)
