"""
ws_listener.py - a tiny live client: "the colleague after you" in the video.
It opens a WebSocket to the server and prints every reading the moment it
arrives. Use it to watch the live broadcast.

    python ws_listener.py
    python ws_listener.py --url ws://127.0.0.1:8000/ws
"""
import argparse
import asyncio
import json

import websockets


async def listen(url: str) -> None:
    while True:  # reconnect automatically if the server restarts
        try:
            async with websockets.connect(url) as ws:
                print(f"Connected to {url}. Waiting for readings (Ctrl+C to stop)...")
                async for message in ws:
                    event = json.loads(message)
                    if event["type"] == "reading":
                        r = event["data"]
                        line = f"[{r['status'].upper():10}] id={r['id']} time={r['time']} current={r['current']} voltage={r['voltage']}"
                        if r["warnings"]:
                            line += f"\n             WARNING: {'; '.join(r['warnings'])}"
                        if r["status"] == "invalid":
                            line += f"\n             as sent: {r['raw_payload']}"
                        print(line)
                    else:
                        print(f"({event['type']}) {event.get('message', '')}")
        except (OSError, websockets.exceptions.WebSocketException):
            print("Server not reachable or connection lost. Retrying in 2 s...")
            await asyncio.sleep(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws")
    args = parser.parse_args()
    try:
        asyncio.run(listen(args.url))
    except KeyboardInterrupt:
        print("\nStopped.")
