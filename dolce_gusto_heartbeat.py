#!/Users/iMac/.dolce_gusto_venv/bin/python3
"""Dolce Gusto — Heartbeat intelligent v3 (Python).

Remplace l'AppleScript fragile. Vérifie l'état de l'intégration DG dans HA
et déclenche un re-login si la session est dégradée depuis trop longtemps.

Flux :
  1. Vérifie sensor.dolce_gusto_account_2 via API HA
  2. Si "degraded" depuis >30 min → tente dolce_gusto_playwright_login.py
  3. Si le re-login échoue → notification mobile via HA
  4. Si tout OK → état "ok" persisté

Env vars :
  HA_URL, HA_TOKEN  (requis)
  DG_EMAIL, DG_PASSWORD, DG_CAPSOLVER_KEY  (pour re-login auto)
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
STATE_FILE = Path("/tmp/dolce-gusto-heartbeat.state")
DEGRADED_SINCE_FILE = Path("/tmp/dolce-gusto-degraded-since")
RELOGIN_COOLDOWN = 3600  # 1h minimum entre deux tentatives de re-login
DEGRADED_THRESHOLD = 1800  # 30 min avant de tenter un re-login
LOGIN_SCRIPT = Path.home() / "dolce-gusto-ha" / "dolce_gusto_playwright_login.py"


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


def read_state() -> str:
    try:
        return STATE_FILE.read_text().strip()
    except OSError:
        return ""


def write_state(state: str) -> None:
    STATE_FILE.write_text(state)


def get_degraded_since() -> float:
    try:
        return float(DEGRADED_SINCE_FILE.read_text().strip())
    except (OSError, ValueError):
        return 0.0


def set_degraded_since(ts: float) -> None:
    DEGRADED_SINCE_FILE.write_text(str(ts))


def clear_degraded_since() -> None:
    try:
        DEGRADED_SINCE_FILE.unlink()
    except OSError:
        pass


def notify_ha(ha_url: str, ha_token: str, message: str, title: str = "Dolce Gusto") -> None:
    ha_post(ha_url, ha_token, "/api/services/notify/persistent_notification", {
        "message": message, "title": title,
    })


def attempt_relogin() -> bool:
    if not LOGIN_SCRIPT.exists():
        log(f"login script not found: {LOGIN_SCRIPT}")
        return False
    log("attempting re-login via playwright...")
    try:
        result = subprocess.run(
            [str(LOGIN_SCRIPT)],
            timeout=300,
            capture_output=True, text=True,
            env={**os.environ},
        )
        log(f"re-login exit code: {result.returncode}")
        if result.returncode == 0:
            return True
        log(f"re-login stderr: {result.stderr[-200:]}" if result.stderr else "no stderr")
    except subprocess.TimeoutExpired:
        log("re-login timeout (300s)")
    except Exception as e:
        log(f"re-login exception: {type(e).__name__}: {e}")
    return False


def main() -> int:
    ha_url = os.environ.get("HA_URL", HA_URL_DEF).rstrip("/")
    ha_token = os.environ.get("HA_TOKEN", "")
    if not ha_token:
        log("ERROR: HA_TOKEN not set")
        return 2

    log("check sensor.dolce_gusto_account_2")
    code, data = ha_get(ha_url, ha_token, "/api/states/sensor.dolce_gusto_account_2")
    if code != 200 or not data:
        log(f"cannot read entity state (HTTP {code})")
        return 1

    state = data.get("state", "unknown")
    log(f"state={state}")

    now = time.time()
    prev_state = read_state()

    if state in ("connected", "ok", "active"):
        write_state("ok")
        clear_degraded_since()
        if prev_state == "degraded":
            log("recovered from degraded state")
            notify_ha(ha_url, ha_token, "Session Dolce Gusto restauree avec succes.")
        return 0

    if state in ("degraded", "unknown", "unavailable"):
        degraded_since = get_degraded_since()
        if degraded_since == 0.0:
            set_degraded_since(now)
            log("first degraded detection, waiting...")
            write_state("degraded")
            return 0

        elapsed = now - degraded_since
        log(f"degraded since {int(elapsed)}s ago (threshold: {DEGRADED_THRESHOLD}s)")

        if elapsed < DEGRADED_THRESHOLD:
            write_state("degraded")
            return 0

        # Vérifier cooldown
        last_attempt_file = Path("/tmp/dolce-gusto-last-relogin")
        last_attempt = 0.0
        try:
            last_attempt = float(last_attempt_file.read_text().strip())
        except (OSError, ValueError):
            pass

        if now - last_attempt < RELOGIN_COOLDOWN:
            log(f"cooldown active (last attempt {int(now - last_attempt)}s ago)")
            return 0

        # Tenter re-login
        last_attempt_file.write_text(str(now))
        if attempt_relogin():
            log("re-login successful")
            write_state("recovering")
            clear_degraded_since()
            return 0
        else:
            log("re-login failed — notifying")
            notify_ha(ha_url, ha_token,
                      "Re-login automatique Dolce Gusto echoue. "
                      "Verifiez manuellement la session.",
                      "Dolce Gusto - Session expiree")
            write_state("failed")
            return 3

    log(f"unexpected state: {state}")
    write_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
