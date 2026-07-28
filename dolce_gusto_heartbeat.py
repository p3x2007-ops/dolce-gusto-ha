#!/Users/iMac/.dolce_gusto_venv/bin/python3
"""Dolce Gusto — Heartbeat v4 (webhook architecture).

Vérifie la fraîcheur des données DG dans HA via input_datetime.dg_last_update.
Si les données sont périmées (>6h), lance un scrape forcé.

Flux :
  1. Vérifie input_datetime.dg_last_update via API HA
  2. Si périmé >6h → lance le scraper avec --now
  3. Si le scrape échoue → notification mobile via HA

Env vars :
  HA_URL, HA_TOKEN  (requis)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HA_URL_DEF = ""  # Set via HA_URL env var (in LaunchAgent plist)
SCRAPER_SCRIPT = Path.home() / "dolce-gusto-ha" / "dolce_gusto_scrape_and_push.py"
STALE_THRESHOLD = 6 * 3600  # 6h — données considérées périmées
SCRAPE_COOLDOWN = 3600  # 1h minimum entre deux scrapes forcés
LAST_SCRAPE_FILE = Path("/tmp/dolce-gusto-last-forced-scrape")


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} [heartbeat] {msg}", flush=True)


def ha_get(ha_url: str, ha_token: str, path: str) -> tuple[int, dict | None]:
    url = f"{ha_url.rstrip('/')}{path}"
    req = urllib.request.Request(
        url, method="GET",
        headers={"Authorization": f"Bearer {ha_token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:
        log(f"ha_get error: {type(e).__name__}: {e}")
        return 0, None


def ha_post(ha_url: str, ha_token: str, path: str, data: dict | None = None) -> int:
    url = f"{ha_url.rstrip('/')}{path}"
    body = json.dumps(data or {}).encode()
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Authorization": f"Bearer {ha_token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def notify_ha(ha_url: str, ha_token: str, message: str, title: str = "Dolce Gusto") -> None:
    ha_post(ha_url, ha_token, "/api/services/notify/persistent_notification", {
        "message": message, "title": title,
    })


def attempt_scrape() -> bool:
    if not SCRAPER_SCRIPT.exists():
        log(f"scraper not found: {SCRAPER_SCRIPT}")
        return False
    log("launching forced scrape...")
    try:
        result = subprocess.run(
            [sys.executable, str(SCRAPER_SCRIPT), "--now"],
            timeout=300,
            capture_output=True, text=True,
            env={**os.environ},
        )
        log(f"scrape exit code: {result.returncode}")
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        log("scrape timeout (300s)")
    except Exception as e:
        log(f"scrape exception: {type(e).__name__}: {e}")
    return False


def main() -> int:
    ha_url = os.environ.get("HA_URL", HA_URL_DEF).rstrip("/")
    ha_token = os.environ.get("HA_TOKEN", "")
    if not ha_token:
        log("ERROR: HA_TOKEN not set")
        return 2

    log("check input_datetime.dg_last_update")
    code, data = ha_get(ha_url, ha_token, "/api/states/input_datetime.dg_last_update")
    if code != 200 or not data:
        log(f"cannot read entity state (HTTP {code})")
        return 1

    state = data.get("state", "unknown")
    last_updated = data.get("last_updated", "")
    log(f"state={state}")

    if state in ("unknown", "unavailable", ""):
        log("no data yet — triggering initial scrape")
    else:
        from datetime import datetime, timezone
        try:
            updated_dt = datetime.fromisoformat(last_updated.replace("Z", "+00:00"))
            age_s = (datetime.now(timezone.utc) - updated_dt).total_seconds()
            log(f"data age: {int(age_s/60)}min")
            if age_s < STALE_THRESHOLD:
                log("data fresh — nothing to do")
                return 0
        except (ValueError, TypeError) as e:
            log(f"cannot parse last_updated: {e}")

    now = time.time()
    last_scrape = 0.0
    try:
        last_scrape = float(LAST_SCRAPE_FILE.read_text().strip())
    except (OSError, ValueError):
        pass

    if now - last_scrape < SCRAPE_COOLDOWN:
        log(f"cooldown active (last scrape {int(now - last_scrape)}s ago)")
        return 0

    LAST_SCRAPE_FILE.write_text(str(now))
    if attempt_scrape():
        log("forced scrape successful")
        return 0
    else:
        log("forced scrape failed — notifying")
        notify_ha(ha_url, ha_token,
                  "Scrape automatique Dolce Gusto echoue. "
                  "Verifiez les logs /tmp/dolce-gusto-playwright.out.log",
                  "Dolce Gusto - Scrape echoue")
        return 3


if __name__ == "__main__":
    sys.exit(main())
