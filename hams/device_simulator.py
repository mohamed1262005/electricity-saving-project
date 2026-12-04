"""
device_simulator.py - a fake device. It works on its own (it only needs the
`requests` package) and talks to the server through plain HTTP, exactly like
the real device will do later. To switch to the real device you change
nothing in the server: the device just sends the same JSON to POST /readings.

Examples:
    python device_simulator.py                          # 1 reading/second
    python device_simulator.py --interval 0.5           # faster
    python device_simulator.py --incomplete-rate 0 --invalid-rate 0   # only good readings
    python device_simulator.py --incomplete-rate 0.3 --invalid-rate 0.2 --count 30
    python device_simulator.py --start-time 02:05:03 --seed 1
"""
import argparse
import random
import time
from datetime import datetime, timedelta

import requests


def parse_args():
    p = argparse.ArgumentParser(description="Fake device that sends readings to the server.")
    p.add_argument("--url", default="http://127.0.0.1:8000/readings", help="server endpoint")
    p.add_argument("--interval", type=float, default=1.0, help="seconds between readings (video: 1)")
    p.add_argument("--count", type=int, default=0, help="stop after N readings (0 = run forever)")
    p.add_argument("--start-time", default=None, help='first device time "HH:MM:SS" (default: now)')
    p.add_argument("--time-step", type=int, default=1, help="device-clock seconds added per reading")
    p.add_argument("--incomplete-rate", type=float, default=0.10, help="chance (0-1) of dropping fields")
    p.add_argument("--invalid-rate", type=float, default=0.05, help="chance (0-1) of an invalid reading")
    p.add_argument("--seed", type=int, default=None, help="fixed random seed (repeatable runs)")
    return p.parse_args()


class FakeDevice:
    """Produces realistic readings: voltage near 228 V, current drifting around 2 A."""

    def __init__(self, start_time, time_step):
        self.clock = start_time
        self.time_step = time_step
        self.current = 2.0

    def next_reading(self):
        self.clock += timedelta(seconds=self.time_step)
        self.current = min(5.0, max(0.5, self.current + random.uniform(-0.15, 0.15)))
        return {
            "time": self.clock.strftime("%H:%M:%S"),
            "current": round(self.current, 2),
            "voltage": round(random.gauss(228, 1.5)),
        }


def make_incomplete(reading):
    """Remove 1 or 2 of the three fields."""
    broken = dict(reading)
    for name in random.sample(["time", "current", "voltage"], k=random.choice([1, 2])):
        # Sometimes the field is absent, sometimes it is sent as null.
        if random.random() < 0.5:
            del broken[name]
        else:
            broken[name] = None
    return broken, "INCOMPLETE (fields removed)"


def make_invalid(reading):
    broken = dict(reading)
    kind = random.choice(["voltage_high", "voltage_low", "old_time", "bad_time", "voltage_text"])
    if kind == "voltage_high":
        broken["voltage"] = 400
    elif kind == "voltage_low":
        broken["voltage"] = 12
    elif kind == "old_time":
        old = datetime.strptime(broken["time"], "%H:%M:%S") - timedelta(seconds=30)
        broken["time"] = old.strftime("%H:%M:%S")
    elif kind == "bad_time":
        broken["time"] = "25:61:99"
    else:
        broken["voltage"] = "abc"
    return broken, f"INVALID ({kind})"


def main():
    args = parse_args()
    if args.seed is not None:
        random.seed(args.seed)

    if args.start_time:
        start = datetime.strptime(args.start_time, "%H:%M:%S")
    else:
        start = datetime.now().replace(microsecond=0)
    # the clock starts one step before, so the first reading shows start_time
    device = FakeDevice(start - timedelta(seconds=args.time_step), args.time_step)

    print(f"Simulator started -> {args.url}  (interval {args.interval}s, Ctrl+C to stop)")
    sent = 0
    try:
        while args.count == 0 or sent < args.count:
            reading = device.next_reading()
            label = "complete"
            roll = random.random()
            if roll < args.invalid_rate:
                reading, label = make_invalid(reading)
            elif roll < args.invalid_rate + args.incomplete_rate:
                reading, label = make_incomplete(reading)

            sent += 1
            print(f"\n#{sent} sending [{label}]: {reading}")
            try:
                response = requests.post(args.url, json=reading, timeout=5)
                body = response.json()
                if response.ok:
                    print(f"   <- {response.status_code} status={body['status']} id={body['id']}", end="")
                    print(f" warnings={body['warnings']}" if body["warnings"] else "")
                else:
                    print(f"   <- {response.status_code} {body}")
            except requests.exceptions.RequestException as error:
                print(f"   <- could not reach the server ({error.__class__.__name__}). Is it running?")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print(f"\nStopped. {sent} readings sent.")


if __name__ == "__main__":
    main()
