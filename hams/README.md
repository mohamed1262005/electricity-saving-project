# Live Data Server (FastAPI)

A server that **receives** a reading from a device every second, **checks** it,
**stores** it in a database and **sends it live** to connected clients.
Until the real device exists, `device_simulator.py` plays the device.

## 1. What the video asks for

The video describes one server doing four steps, and a small test program that
stands in for the device until the real one is ready:

| Step | Video says | In this project |
|------|-----------|-----------------|
| 1. Receive | Every second the device sends one line: **time** (`02:05:03`), **current** (`2.0`), **voltage** (`228`), over WiFi. | `POST /readings` |
| 2. Check | Are the 3 numbers present? Is the time newer than the one before? Is the voltage reasonable? If there is a problem: **flag** the reading, **do not delete it and do not change it**. | `app/services.py` |
| 3. Store | Every reading is saved in a simple database. (Not used for sending.) | SQLite, `app/models.py` |
| 4. Send live | The server pushes every reading immediately to "the colleague after you" over an open connection ("like an open phone call"), no files. | WebSocket `/ws` |

Also: the server runs all the time, is written in Python, and the test program
is replaced later by the real device **without changing the server**.

### Assumptions and open questions (the video does not say)

1. **Voltage range.** "Reasonable" has no numbers. **Temporary assumption: 180-260 V**
   (`VOLTAGE_MIN` / `VOLTAGE_MAX` in `app/config.py`). Please replace with real values.
2. **Current** has no range in the video, so it is only checked for being a number.
3. **"Time newer than the one before"** is compared with the **most recent stored reading
   whose own time passed this check**. A flagged reading is never used as the reference,
   otherwise one wrong timestamp would make every following good reading look wrong.
   "Newer" is **strict**: the same time twice is flagged. The reference is read from the
   database, so it survives a restart.
4. **Midnight (my addition, not in the video).** The device sends only a time of day, so
   `00:00:01` after `23:59:59` would look old. If a time is 12 h or more earlier than the
   reference it is treated as a new day. Set `MIDNIGHT_ROLLOVER_GAP_SECONDS=0` to disable.
5. **Flagged readings are also broadcast** (with their status and warnings). The video says
   every reading goes to the next stage; I assumed the receiver wants to see problems too.
   Tell me if flagged readings should not be broadcast.
6. **Time format** is `HH:MM:SS` (24 h) like the example. No date.
7. The video does not name HTTP; you asked for it, so the device uses HTTP POST + JSON.
8. "No files" in the video refers to how data is handed to the next stage (live connection,
   not files). The *database* is a SQLite file, as you requested.

### Where the video differs from the original prompt

The prompt says invalid readings must be **rejected**. The video says a reading with a problem
must be **flagged, not deleted, not modified**. As instructed, the video wins:

* `complete`: stored and broadcast.
* `incomplete` (field missing/null): stored and broadcast, with `missing_fields` and a warning.
* `invalid` (bad time format, time not newer, voltage out of range, value not a number):
  **stored and broadcast too**, with status `invalid` and a clear warning. Nothing is
  deleted or changed (e.g. voltage `400` stays `400`).
* HTTP: all of these return **201**. Look at the `status` field. Only a body that is not a
  JSON object at all returns **422**, because there is no reading to keep.
* Both missing and invalid at once -> status `invalid`, and both problems are listed.

## 2. Architecture

```
  device_simulator.py            app/main.py (FastAPI)                      clients
  (later: real device)     +---------------------------------+
         |   HTTP POST     | 1 RECEIVE   POST /readings      |   WebSocket   ws_listener.py
         +---------------->| 2 CHECK     services.py         |-------------> (browser, app,
          JSON every sec   | 3 STORE     SQLite (readings.db)|   /ws          "the colleague
                           | 4 SEND      websocket_manager   |                 after you")
                           +---------------------------------+
                                  GET /readings, /readings/{id}, /health
```

* **HTTP / REST API**: the client asks, the server answers, then it is over. Used for the
  device -> server delivery and for reading stored data.
* **WebSocket**: one connection that stays open; the server can push data any time. Used for live data.
* **Pydantic**: turns incoming JSON into Python objects and describes the JSON in `/docs`.
* **SQLite**: a database inside one file (`readings.db`), no installation needed.
* **SQLAlchemy**: lets us talk to the database with Python objects instead of SQL text.

## 3. Files

```
live_data_server/
├── app/
│   ├── main.py              endpoints, the 4 steps wired together
│   ├── schemas.py           JSON in/out formats (Pydantic)
│   ├── models.py            the database table
│   ├── database.py          SQLite connection + sessions
│   ├── services.py          the checks (business rules) + saving
│   ├── websocket_manager.py list of connected clients + broadcast
│   └── config.py            settings (voltage limits, DB location)
├── device_simulator.py      fake device (HTTP client)
├── ws_listener.py           small live client that prints broadcasts
├── tests/  conftest.py, test_api.py
├── requirements.txt, pytest.ini, README.md
```

## 4. Install (Windows + VS Code)

Needs **Python 3.10+** (check with `py --version`; install from python.org and tick
"Add python.exe to PATH").

1. Unzip the project, then in VS Code: **File > Open Folder...** > `live_data_server`.
2. Open a terminal: **Terminal > New Terminal** (PowerShell).
3. Create and activate a virtual environment:
   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
   (cmd.exe: `.venv\Scripts\activate.bat`.) You should see `(.venv)` at the start of the line.
4. Install the packages:
   ```powershell
   python -m pip install -r requirements.txt
   ```
5. VS Code: `Ctrl+Shift+P` > **Python: Select Interpreter** > choose the one inside `.venv`.

## 5. Run

Use **three terminals** (the `+` button in the VS Code terminal panel). In each one,
activate the venv first (step 3 above).

**Terminal 1: the server**
```powershell
python -m uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs. `readings.db` is created on first start.

**Terminal 2: a live client** (optional but fun)
```powershell
python ws_listener.py
```

**Terminal 3: the device simulator**
```powershell
python device_simulator.py
```

Simulator options:

| Option | Meaning | Default |
|--------|---------|---------|
| `--interval 0.5` | seconds between readings | `1.0` |
| `--count 30` | stop after 30 readings (0 = forever) | `0` |
| `--incomplete-rate 0.3` | chance of removing fields | `0.10` |
| `--invalid-rate 0.2` | chance of an invalid reading | `0.05` |
| `--start-time 02:05:03` | first device time | now |
| `--seed 1` | repeatable random run | random |
| `--url http://...` | server address | `http://127.0.0.1:8000/readings` |

Only good readings: `python device_simulator.py --incomplete-rate 0 --invalid-rate 0`

## 6. Try it in Swagger UI (`/docs`)

1. Open http://127.0.0.1:8000/docs, click **POST /readings** > **Try it out**.
2. Paste a body and click **Execute**. The server answer appears below.

Complete (201, `status: "complete"`):
```json
{"time": "02:05:03", "current": 2.0, "voltage": 228}
```
Incomplete (201, `status: "incomplete"`, `missing_fields: ["current"]`):
```json
{"time": "02:05:04", "voltage": 228}
```
Invalid voltage (201, `status: "invalid"`, warning "voltage 400 is outside the allowed range 180.0-260.0"):
```json
{"time": "02:05:05", "current": 2.0, "voltage": 400}
```
Old timestamp (send this after the three above; `status: "invalid"`, warning "time 02:05:01 is older than the previous good reading"):
```json
{"time": "02:05:01", "current": 2.0, "voltage": 228}
```
Not a JSON object, e.g. `[1, 2]` -> **422**.

Then try **GET /readings** (add `status` = `invalid` to filter, `limit`/`offset` to page),
**GET /readings/{id}** (404 if it does not exist) and **GET /health**.

Command-line equivalent (Windows 10+ has `curl.exe`):
```powershell
curl.exe -X POST http://127.0.0.1:8000/readings -H "Content-Type: application/json" -d "{\"time\":\"02:05:03\",\"current\":2.0,\"voltage\":228}"
```

## 7. Test the WebSocket and the database

* **WebSocket**: Swagger cannot test WebSockets. Run `python ws_listener.py`, then send readings
  from Swagger or the simulator and watch them appear instantly. Or in a browser console (F12):
  ```js
  const ws = new WebSocket("ws://127.0.0.1:8000/ws");
  ws.onmessage = e => console.log(JSON.parse(e.data));
  ```
* **Disconnect behaviour**: stop `ws_listener.py` with Ctrl+C while the simulator runs. The server
  keeps working and the simulator keeps getting `201`. Start the listener again and it resumes.
  `GET /health` shows `websocket_clients`.
* **Database**: stop the server (Ctrl+C), start it again and open **GET /readings**: everything is
  still there, and an older timestamp is still flagged. You can also open `readings.db` with the VS Code
  extension *SQLite Viewer* or *DB Browser for SQLite*.

## 8. Automatic tests

```powershell
python -m pytest -v
```
22 tests cover: complete / incomplete / invalid readings, old and equal timestamps, flagged readings
not becoming the time reference, midnight, configurable voltage range, stored data, persistence
across a restart, WebSocket broadcast (complete, incomplete, invalid), several clients, a client
disconnecting, and a dead connection being removed. They use a temporary in-memory database and
never touch `readings.db`. (A harmless `httpx` deprecation warning may appear.)

## 9. Replacing the simulator with the real device

The server does not know about the simulator. The real device only has to send the same JSON to
`POST /readings` once per second:
```json
{"time": "02:05:03", "current": 2.0, "voltage": 228}
```
For a device on the same WiFi, start the server with `python -m uvicorn app.main:app --host 0.0.0.0`,
point the device to `http://<your-PC-IP>:8000/readings` (find the IP with `ipconfig`) and allow
Python through Windows Firewall when asked.

## 10. Settings

Environment variables (or edit `app/config.py`): `VOLTAGE_MIN`, `VOLTAGE_MAX`,
`MIDNIGHT_ROLLOVER_GAP_SECONDS`, `DATABASE_URL`. Example in PowerShell:
```powershell
$env:VOLTAGE_MAX = "250"; python -m uvicorn app.main:app --reload
```

## 11. Troubleshooting

| Problem | Fix |
|---------|-----|
| `.venv\Scripts\Activate.ps1 cannot be loaded because running scripts is disabled` | Run once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or use `activate.bat` in cmd. |
| `'uvicorn' is not recognized` / `No module named uvicorn` | The venv is not active or packages are not installed. Activate it and run `python -m pip install -r requirements.txt`. Always start with `python -m uvicorn ...`. |
| `ModuleNotFoundError: No module named 'app'` | Run commands from the project root (the folder that contains `app/`), not from inside `app/`. |
| `Address already in use` / port 8000 busy | Close the other server, or use `--port 8001` (and `--url http://127.0.0.1:8001/readings`, `--url ws://127.0.0.1:8001/ws`). |
| Simulator prints `could not reach the server` | Start the server first and check the port/URL. |
| `WebSocket` returns 404 or "No supported WebSocket library" | `python -m pip install "uvicorn[standard]" websockets`. |
| `422 Unprocessable Entity` | The body is not a JSON object (e.g. a list or broken JSON). In Swagger, make sure the body is valid JSON with double quotes. |
| A good reading is flagged "older than the previous good reading" | You restarted the simulator with a start time earlier than the last stored reading. Use `--start-time` later than that, or delete `readings.db` while the server is stopped. |
| Start fresh | Stop the server, delete `readings.db`, start again. |
| `database is locked` | Close DB viewers that have `readings.db` open for editing. |
