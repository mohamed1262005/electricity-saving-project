"""
websocket_manager.py - keeps the list of connected clients and sends
messages to all of them (step 4 of the video: "send live").

A WebSocket is a connection that stays open, like a phone call: the server
can push a message whenever it wants, the client does not have to ask again.
"""
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self.active: list[WebSocket] = []

    @property
    def count(self) -> int:
        return len(self.active)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active:  # safe to call twice
            self.active.remove(websocket)

    async def broadcast(self, message: dict) -> None:
        """Send `message` (as JSON) to every connected client."""
        dead: list[WebSocket] = []
        for websocket in list(self.active):  # a copy: the list may change
            try:
                await websocket.send_json(message)
            except Exception:
                # The client vanished without saying goodbye (closed laptop,
                # lost wifi...). Remember it and remove it. The server and
                # the other clients must not be affected.
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(websocket)


manager = ConnectionManager()
