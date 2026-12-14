"""Heat pump watchdog: if the home controller has gone silent, hand the Ecodan back to its own
room thermostat at a safe setpoint (MELCloud), so the house never sits on a frozen flow target.

Run by GitHub Actions every 30 minutes. The controller (a Raspberry Pi) proves it is alive by
pushing to the `heartbeat` branch; GitHub's own push time is used, not the Pi's clock.
Exit code 1 = the fallback was applied just now (GitHub then emails the repo owner)."""

import asyncio
import json
import os
import sys
import time
import urllib.request
from datetime import datetime

MAX_SILENCE_MIN = float(os.environ.get("MAX_SILENCE_MIN", "60"))
FALLBACK_C = float(os.environ.get("FALLBACK_SETPOINT", "20"))
THERMOSTAT_MODE = os.environ.get("THERMOSTAT_MODE", "heat-thermostat")


def gh(path: str):
    req = urllib.request.Request(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}",
                                 headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def last_heartbeat() -> float | None:
    """Unix time of the newest push to the heartbeat branch (GitHub's server time)."""
    try:
        acts = gh("activity?ref=refs/heads/heartbeat&per_page=1")
        if acts:
            return datetime.fromisoformat(acts[0]["timestamp"].replace("Z", "+00:00")).timestamp()
    except Exception as err:  # fall back to the commit date
        print(f"activity API: {err}")
    try:
        c = gh("commits/heartbeat")
        return datetime.fromisoformat(c["commit"]["committer"]["date"].replace("Z", "+00:00")).timestamp()
    except Exception as err:
        print(f"no heartbeat branch yet: {err}")
        return None


async def fallback(dry_run: bool) -> bool:
    import aiohttp
    from pymelcloud import DEVICE_TYPE_ATW, get_devices, login

    async with aiohttp.ClientSession() as session:
        token = await login(os.environ["MELCLOUD_EMAIL"], os.environ["MELCLOUD_PASSWORD"], session=session)
        devices = (await get_devices(token, session=session)).get(DEVICE_TYPE_ATW) or []
        if not devices:
            print("::error::no air-to-water device in the MELCloud account")
            return False
        dev = devices[0]
        await dev.update()
        zone = dev.zones[0]
        print(f"{dev.name}: zone mode {zone.operation_mode}, setpoint {zone.target_temperature}, "
              f"room {zone.room_temperature}, flow target {getattr(zone, 'target_flow_temperature', None)}")
        if zone.operation_mode == THERMOSTAT_MODE:
            print("already on the room thermostat: nothing to do")
            return False
        if dry_run:
            print(f"[dry run] would set setpoint {FALLBACK_C} and mode {THERMOSTAT_MODE}")
            return False
        await zone.set_target_temperature(FALLBACK_C)
        await zone.set_operation_mode(THERMOSTAT_MODE)
        print(f"::warning::fallback applied: room thermostat at {FALLBACK_C} °C")
        return True


def main() -> int:
    dry = os.environ.get("DRY_RUN", "false").lower() == "true"
    hb = last_heartbeat()
    if hb is None:
        print("heartbeat not set up yet: not acting")
        return 0
    silent = (time.time() - hb) / 60
    print(f"last heartbeat {silent:.0f} min ago (limit {MAX_SILENCE_MIN:.0f} min)")
    if silent <= MAX_SILENCE_MIN and not os.environ.get("FORCE_CHECK"):
        return 0
    applied = asyncio.run(fallback(dry))
    if applied:
        print(f"::error::controller silent for {silent:.0f} min; heat pump handed back to its thermostat")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
