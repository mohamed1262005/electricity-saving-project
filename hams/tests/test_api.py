"""
Tests for the whole project, no hardware needed.
Run them with:   pytest -v
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import services
from app.config import Settings
from app.database import Base
from app.main import manager
from app.schemas import ReadingIn

GOOD = {"time": "02:05:03", "current": 2.0, "voltage": 228}


def post(client, **fields):
    return client.post("/readings", json=fields)


# ------------------------------------------------------------ basics
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ------------------------------------------------- complete reading
def test_complete_reading_is_accepted_and_stored(client):
    r = client.post("/readings", json=GOOD)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "complete"
    assert body["missing_fields"] == []
    assert body["warnings"] == []
    assert (body["time"], body["current"], body["voltage"]) == ("02:05:03", 2.0, 228.0)

    stored = client.get(f"/readings/{body['id']}").json()  # database check
    assert stored["status"] == "complete"
    assert stored["voltage"] == 228.0


# ----------------------------------------------- incomplete reading
def test_incomplete_reading_is_accepted_stored_and_warned(client):
    r = post(client, time="02:05:03", voltage=228)  # current is missing
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "incomplete"
    assert body["missing_fields"] == ["current"]
    assert "current" in body["warnings"][0]
    assert body["current"] is None
    assert client.get(f"/readings/{body['id']}").json()["status"] == "incomplete"


def test_null_counts_as_missing_and_several_fields_can_be_missing(client):
    body = post(client, time="02:05:03", current=None).json()
    assert body["status"] == "incomplete"
    assert body["missing_fields"] == ["current", "voltage"]


def test_empty_object_is_incomplete_not_rejected(client):
    r = client.post("/readings", json={})
    assert r.status_code == 201
    assert r.json()["missing_fields"] == ["time", "current", "voltage"]


def test_body_that_is_not_a_json_object_is_422(client):
    assert client.post("/readings", json=[1, 2, 3]).status_code == 422
    assert client.post("/readings", content="not json",
                       headers={"content-type": "application/json"}).status_code == 422


# ------------------------------------------------ invalid readings
def test_voltage_out_of_range_is_flagged_kept_and_not_modified(client):
    r = post(client, time="02:05:03", current=2.0, voltage=999)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "invalid"
    assert "outside the allowed range" in body["warnings"][0]
    assert body["voltage"] == 999.0  # NOT changed, NOT clamped
    assert client.get(f"/readings/{body['id']}").json()["voltage"] == 999.0  # NOT deleted


def test_wrong_types_and_bad_time_format_are_flagged(client):
    assert post(client, time="02:05:03", current=2.0, voltage="abc").json()["status"] == "invalid"
    assert post(client, time="25:61:99", current=2.0, voltage=228).json()["status"] == "invalid"
    assert post(client, time=12345, current=2.0, voltage=228).json()["status"] == "invalid"


def test_invalid_beats_incomplete_when_both_apply(client):
    body = post(client, time="02:05:03", voltage=999).json()  # current missing AND voltage bad
    assert body["status"] == "invalid"
    assert body["missing_fields"] == ["current"]
    assert len(body["warnings"]) == 2


# ------------------------------------------------ chronological check
def test_older_timestamp_is_flagged(client):
    assert post(client, time="02:05:04", current=2, voltage=228).json()["status"] == "complete"
    body = post(client, time="02:05:03", current=2, voltage=228).json()
    assert body["status"] == "invalid"
    assert "older" in body["warnings"][0]


def test_same_timestamp_is_flagged_because_it_must_be_NEWER(client):
    post(client, time="02:05:04", current=2, voltage=228)
    body = post(client, time="02:05:04", current=2, voltage=228).json()
    assert body["status"] == "invalid"
    assert "same" in body["warnings"][0]


def test_flagged_reading_is_not_used_as_the_reference(client):
    post(client, time="02:05:04", current=2, voltage=228)        # good -> reference
    post(client, time="02:00:00", current=2, voltage=228)        # old  -> flagged
    # 02:03:00 is newer than the flagged 02:00:00 but older than the last GOOD 02:05:04
    assert post(client, time="02:03:00", current=2, voltage=228).json()["status"] == "invalid"
    assert post(client, time="02:05:05", current=2, voltage=228).json()["status"] == "complete"


def test_bad_voltage_does_not_break_the_time_reference(client):
    post(client, time="02:05:04", current=2, voltage=228)
    post(client, time="02:05:05", current=2, voltage=999)        # invalid voltage, but its TIME is fine
    assert post(client, time="02:05:06", current=2, voltage=228).json()["status"] == "complete"
    assert post(client, time="02:05:05", current=2, voltage=228).json()["status"] == "invalid"


def test_reading_without_time_is_not_compared(client):
    post(client, time="02:05:04", current=2, voltage=228)
    body = post(client, current=2, voltage=228).json()           # no time at all
    assert body["status"] == "incomplete"


def test_midnight_rollover_is_not_flagged(client):
    post(client, time="23:59:59", current=2, voltage=228)
    assert post(client, time="00:00:01", current=2, voltage=228).json()["status"] == "complete"


def test_voltage_limits_are_configurable():
    cfg = Settings(voltage_min=100, voltage_max=110)
    assert services.evaluate_reading({"time": "01:00:00", "current": 1, "voltage": 105}, None, cfg).status == "complete"
    assert services.evaluate_reading({"time": "01:00:00", "current": 1, "voltage": 228}, None, cfg).status == "invalid"


# ------------------------------------------------------ GET endpoints
def test_list_filter_pagination_and_404(client):
    post(client, time="02:00:01", current=2, voltage=228)
    post(client, time="02:00:02", voltage=228)
    post(client, time="02:00:03", current=2, voltage=999)

    everything = client.get("/readings").json()
    assert [x["time"] for x in everything] == ["02:00:03", "02:00:02", "02:00:01"]  # newest first
    assert len(client.get("/readings?status=incomplete").json()) == 1
    assert len(client.get("/readings?limit=2").json()) == 2
    assert len(client.get("/readings?limit=2&offset=2").json()) == 1
    assert client.get("/readings?status=nonsense").status_code == 422
    assert client.get("/readings/9999").status_code == 404


# ---------------------------------------------- database persistence
def test_data_and_time_reference_survive_a_restart(tmp_path):
    url = f"sqlite:///{(tmp_path / 'persist.db').as_posix()}"

    def open_db():
        engine = create_engine(url)
        Base.metadata.create_all(engine)
        return engine, sessionmaker(bind=engine)()

    engine1, db1 = open_db()
    services.process_reading(db1, ReadingIn(**GOOD))
    db1.close()
    engine1.dispose()  # "server stopped"

    engine2, db2 = open_db()  # "server started again"
    from app.models import Reading
    assert db2.query(Reading).count() == 1
    old = services.process_reading(db2, ReadingIn(time="02:05:02", current=2, voltage=228))
    assert old.status == "invalid"  # the previous time was remembered
    db2.close()
    engine2.dispose()


# -------------------------------------------------------- WebSocket
def test_websocket_receives_complete_incomplete_and_invalid(client):
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "welcome"

        client.post("/readings", json=GOOD)
        msg = ws.receive_json()
        assert msg["type"] == "reading"
        assert msg["data"]["status"] == "complete"
        assert msg["data"]["voltage"] == 228.0

        post(client, time="02:05:04", voltage=228)                  # incomplete
        msg = ws.receive_json()
        assert msg["data"]["status"] == "incomplete"
        assert msg["data"]["missing_fields"] == ["current"]
        assert msg["data"]["warnings"]

        post(client, time="02:05:05", current=2, voltage=999)       # invalid
        assert ws.receive_json()["data"]["status"] == "invalid"


def test_every_connected_client_receives_the_reading(client):
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        a.receive_json(); b.receive_json()  # welcome messages
        assert manager.count == 2
        client.post("/readings", json=GOOD)
        assert a.receive_json()["data"]["id"] == b.receive_json()["data"]["id"]


def test_server_keeps_working_when_a_client_disconnects(client):
    with client.websocket_connect("/ws") as stays:
        stays.receive_json()
        with client.websocket_connect("/ws") as leaves:
            leaves.receive_json()
            assert manager.count == 2
        assert manager.count == 1  # the leaving client was removed

        r = client.post("/readings", json=GOOD)  # server still fine
        assert r.status_code == 201
        assert stays.receive_json()["data"]["status"] == "complete"  # the other client still gets data
    assert manager.count == 0
    assert client.post("/readings", json={**GOOD, "time": "02:05:04"}).status_code == 201  # nobody listening: still fine


def test_dead_connection_is_removed_on_broadcast(client):
    class DeadSocket:
        async def send_json(self, _):
            raise RuntimeError("connection lost")

    manager.active.append(DeadSocket())
    assert client.post("/readings", json=GOOD).status_code == 201
    assert manager.count == 0
