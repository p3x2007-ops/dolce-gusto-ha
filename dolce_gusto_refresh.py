#!/Users/iMac/.dolce_gusto_venv/bin/python3
"""
Dolce Gusto cookie refresher v3 — reads cookies from user's real Chrome on macOS.
No browser automation, no detection: it's the user's actual browser session.

DEPRECATED: Ce script est redondant avec dolce_gusto_playwright_login.py qui gère
le login automatique. Conservé pour compatibilité en cas d'échec du Playwright.

Run:
  python3 ~/dolce_gusto_refresh.py

Required env vars (set via launchd plist):
  HA_URL    e.g. https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa
  HA_TOKEN  long-lived access token

Dependencies:
  pip install --user browser-cookie3 requests
"""
import os
import sys
from datetime import datetime
from pathlib import Path

import requests
import browser_cookie3

DOMAIN = "dolce-gusto.fr"
LOG_FILE = Path.home() / ".dolce_gusto_refresh.log"
HA_URL_DEF = "https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa"

# Chrome profile that holds the dolce-gusto.fr session.
# Override via env var DG_COOKIE_FILE if needed.
DEFAULT_COOKIE_FILE = (
    Path.home() / "Library/Application Support/Google/Chrome/Profile 2/Cookies"
)


def log(msg: str) -> None:
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def get_cookies() -> list:
    cookie_file = os.environ.get("DG_COOKIE_FILE", "").strip() or str(DEFAULT_COOKIE_FILE)
    log(f"reading cookies from: {cookie_file}")
    cj = browser_cookie3.chrome(domain_name=DOMAIN, cookie_file=cookie_file)
    out = []
    for c in cj:
        if DOMAIN in (c.domain or ""):
            out.append({"name": c.name, "value": c.value, "domain": c.domain})
    return out


def cookies_to_header(cookies: list) -> str:
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies if c.get("name"))


def push_to_ha(header: str) -> None:
    ha_url = os.environ.get("HA_URL", HA_URL_DEF).rstrip("/")
    ha_token = os.environ.get("HA_TOKEN", "").strip()
    if not ha_token:
        log("ERROR: HA_TOKEN not set")
        sys.exit(3)

    r = requests.post(
        f"{ha_url}/api/services/python_script/save_dg_cookie",
        headers={"Authorization": f"Bearer {ha_token}", "Content-Type": "application/json"},
        json={"cookie": header},
        timeout=30,
    )
    if r.status_code >= 300:
        log(f"ERROR: HA push {r.status_code} -- {r.text[:300]}")
        sys.exit(4)
    log(f"pushed {len(header)} chars to HA OK")

    try:
        r2 = requests.post(
            f"{ha_url}/api/services/homeassistant/update_entity",
            headers={"Authorization": f"Bearer {ha_token}", "Content-Type": "application/json"},
            json={"entity_id": "sensor.dolce_gusto_account"},
            timeout=15,
        )
        log(f"scraper refresh trigger -> {r2.status_code}")
    except requests.RequestException as e:
        log(f"scraper refresh trigger failed (non-fatal): {type(e).__name__}: {e}")


def main() -> int:
    log("=== refresh start (DEPRECATED — prefer dolce_gusto_playwright_login.py) ===")
    try:
        cookies = get_cookies()
    except Exception as e:
        log(f"ERROR reading Chrome cookies: {e}")
        log("Hint: ensure Chrome is installed, you are logged in to dolce-gusto.fr,")
        log("and macOS Keychain has authorized this Python process.")
        return 1

    cai = next((c for c in cookies if c["name"] == "cai_magento_token"), None)
    abck = next((c for c in cookies if c["name"] == "_abck"), None)
    phpsess = next((c for c in cookies if c["name"] == "PHPSESSID"), None)
    log(
        f"cookies={len(cookies)} "
        f"cai_magento_token={'yes' if cai else 'NO'} "
        f"_abck={'yes' if abck else 'NO'} "
        f"PHPSESSID={'yes' if phpsess else 'NO'}"
    )

    if not cai:
        log("ERROR: cai_magento_token absent -- log in to dolce-gusto.fr in Chrome first.")
        return 2

    header = cookies_to_header(cookies)
    push_to_ha(header)
    log("=== refresh ok ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
