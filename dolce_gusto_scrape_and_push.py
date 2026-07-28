#!/Users/iMac/.dolce_gusto_venv/bin/python3
"""Dolce Gusto — Scrape + auto-login intégré via Playwright + CapSolver.

Le site dolce-gusto.fr utilise Imperva + Akamai Bot Manager. Seul un vrai
navigateur Chrome peut passer. Ce script :
  1. Tente un scrape avec le profil persistant (session existante)
  2. Si session expirée → re-login inline via CapSolver (pas de script externe)
  3. Re-scrape après login réussi
  4. Push les données à HA via webhook

Usage :
  ./dolce_gusto_scrape_and_push.py          # Scrape + push
  ./dolce_gusto_scrape_and_push.py --dry    # Scrape sans push (debug)

Env vars :
  HA_URL, HA_TOKEN              (requis sauf --dry)
  DG_EMAIL, DG_PASSWORD         (requis pour re-login, ou Keychain)
  DG_CAPSOLVER_KEY              (requis pour re-login, ou Keychain)
  DG_USE_KEYCHAIN=1             (fallback Keychain macOS)
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from typing import Any

HA_URL_DEF = ""  # Set via HA_URL env var (in LaunchAgent plist)
BASE_URL = "https://www.dolce-gusto.fr"
LOGIN_URL = f"{BASE_URL}/customer/account/login/"
SITEKEY = "6LeLpHAoAAAAAJPhOpL_JvPOQLuIKhyaKcNfk7Nf"
PAGE_ACTION = "login"
USER_DATA_DIR = "/Users/iMac/.dolce_gusto_playwright_profile"
LOCKOUT_FILE = "/tmp/dg_lockout"
LOCKOUT_COOLDOWN = 4 * 3600  # 4h avant de retenter après un ACCOUNT LOCKED

IMPERVA_COOKIES = {
    "_abck", "bm_mi", "bm_s", "bm_so", "bm_ss", "bm_sc", "bm_sz",
    "bm_lso", "bm_sv", "ak_bmsc", "AWSALB", "AWSALBCORS",
}


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} [scrape] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Lockout management — prevent hammering when account is locked
# ---------------------------------------------------------------------------

def is_locked_out() -> bool:
    try:
        with open(LOCKOUT_FILE) as f:
            ts = float(f.read().strip())
        elapsed = time.time() - ts
        if elapsed < LOCKOUT_COOLDOWN:
            remaining = int((LOCKOUT_COOLDOWN - elapsed) / 60)
            log(f"LOCKOUT active — account locked {int(elapsed/60)}min ago, "
                f"retry in {remaining}min")
            return True
        os.remove(LOCKOUT_FILE)
    except (FileNotFoundError, ValueError):
        pass
    return False


def set_lockout() -> None:
    with open(LOCKOUT_FILE, "w") as f:
        f.write(str(time.time()))
    log(f"LOCKOUT set — no login attempts for {LOCKOUT_COOLDOWN // 3600}h")


def clear_lockout() -> None:
    try:
        os.remove(LOCKOUT_FILE)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------------------
# CapSolver — reCAPTCHA v3 Enterprise token
# ---------------------------------------------------------------------------

def cap_post(url: str, data: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        raise urllib.error.HTTPError(e.url, e.code, f"{e.reason} — {body}", e.headers, None) from None


def check_capsolver_balance(client_key: str) -> float:
    try:
        r = cap_post("https://api.capsolver.com/getBalance", {"clientKey": client_key})
        return float(r.get("balance", 0))
    except Exception:
        return -1.0


def solve_recaptcha(client_key: str) -> str:
    balance = check_capsolver_balance(client_key)
    if balance == 0.0:
        raise RuntimeError("CapSolver balance is 0 — recharge required at capsolver.com")
    if balance < 0:
        log("capsolver: balance check failed (continuing anyway)")
    else:
        log(f"capsolver: balance=${balance:.4f}")
    log("capsolver: createTask")
    task = cap_post("https://api.capsolver.com/createTask", {
        "clientKey": client_key,
        "task": {
            "type": "ReCaptchaV3EnterpriseTaskProxyLess",
            "websiteURL": LOGIN_URL,
            "websiteKey": SITEKEY,
            "pageAction": PAGE_ACTION,
            "minScore": 0.7,
        },
    })
    if task.get("errorId"):
        raise RuntimeError(f"CapSolver createTask error: {task}")
    task_id = task["taskId"]

    for attempt in range(40):
        time.sleep(3)
        r = cap_post("https://api.capsolver.com/getTaskResult",
                     {"clientKey": client_key, "taskId": task_id})
        if r.get("status") == "ready":
            token = r["solution"]["gRecaptchaResponse"]
            log(f"capsolver: token obtained (len={len(token)}) in {(attempt+1)*3}s")
            return token
        if r.get("status") == "failed":
            raise RuntimeError(f"CapSolver failed: {r}")
    raise RuntimeError("CapSolver timeout")


# ---------------------------------------------------------------------------
# Keychain macOS
# ---------------------------------------------------------------------------

def keychain_get(service: str, account: str) -> str:
    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return ""


def get_credentials() -> tuple[str, str, str]:
    email = os.environ.get("DG_EMAIL", "")
    password = os.environ.get("DG_PASSWORD", "")
    cs_key = os.environ.get("DG_CAPSOLVER_KEY", "")

    if os.environ.get("DG_USE_KEYCHAIN") == "1" or not email or not password:
        if not email:
            email = keychain_get("dolce-gusto", "email")
        if not password:
            password = keychain_get("dolce-gusto", "password")
        if not cs_key:
            cs_key = keychain_get("dolce-gusto", "capsolver_key")

    return email, password, cs_key


# ---------------------------------------------------------------------------
# Playwright — helpers
# ---------------------------------------------------------------------------

def get_playwright():
    try:
        from patchright.async_api import async_playwright
        return async_playwright
    except ImportError:
        from playwright.async_api import async_playwright
        return async_playwright


async def human_delay(a: float = 0.8, b: float = 2.0) -> None:
    await asyncio.sleep(random.uniform(a, b))


# ---------------------------------------------------------------------------
# Login inline — Playwright + CapSolver
# ---------------------------------------------------------------------------

class AccountLocked(Exception):
    pass


async def do_login(ctx, page, email: str, password: str, cs_token: str) -> bool:
    """Login sur la page courante ou en naviguant vers LOGIN_URL.
    Retourne True si ok. Lève AccountLocked si le compte est verrouillé."""
    log("login: warmup homepage")
    try:
        await page.goto(f"{BASE_URL}/", wait_until="load", timeout=60_000)
    except Exception as e:
        log(f"login: warmup failed: {e}")
        return False
    await human_delay(5.0, 8.0)

    # Accept cookies
    for sel in ["#onetrust-accept-btn-handler",
                "button:has-text('Tout accepter')",
                "button:has-text('Accepter')"]:
        try:
            await page.click(sel, timeout=3_000)
            break
        except Exception:
            pass
    await human_delay(1.0, 2.0)
    await page.mouse.wheel(0, 400)
    await human_delay(0.6, 1.4)

    log("login: goto login page")
    try:
        await page.goto(LOGIN_URL, wait_until="load", timeout=60_000)
    except Exception as e:
        log(f"login: navigation failed: {e}")
        return False
    await human_delay(3.0, 5.0)

    # Cookie banner
    for sel in ["#onetrust-accept-btn-handler", "button:has-text('Accepter')"]:
        try:
            await page.click(sel, timeout=2_000)
            break
        except Exception:
            continue

    html = await page.content()
    if "temporairement bloqué" in html.lower():
        log("login: account locked (detected on login page)")
        raise AccountLocked()

    # Override grecaptcha.execute
    await page.evaluate(
        """(token) => {
            if (window.grecaptcha && window.grecaptcha.execute) {
                window.grecaptcha.execute = (k, o) => Promise.resolve(token);
                if (window.grecaptcha.enterprise)
                    window.grecaptcha.enterprise.execute = (k, o) => Promise.resolve(token);
            } else {
                window.grecaptcha = {
                    ready: (cb) => { if (cb) cb(); },
                    execute: (k, o) => Promise.resolve(token),
                    render: () => 0, reset: () => {},
                    getResponse: () => token,
                    enterprise: {
                        ready: (cb) => { if (cb) cb(); },
                        execute: (k, o) => Promise.resolve(token),
                        render: () => 0, reset: () => {},
                        getResponse: () => token,
                    }
                };
            }
        }""", cs_token
    )
    log("login: grecaptcha stub injected")

    # Fill form
    try:
        await page.click("#email", timeout=10_000)
        await page.type("#email", email, delay=random.randint(50, 120))
        await human_delay(0.4, 0.9)
        await page.click("#pass", timeout=10_000)
        await page.type("#pass", password, delay=random.randint(50, 120))
        await human_delay(0.8, 1.6)
    except Exception as e:
        log(f"login: form fill failed: {e}")
        return False

    # Mouse humanisation
    try:
        btn = await page.query_selector("#login-form button[type=submit]")
        if btn:
            box = await btn.bounding_box()
            if box:
                await page.mouse.move(box["x"] + 10, box["y"] - 40, steps=8)
                await human_delay(0.2, 0.5)
                await page.mouse.move(box["x"] + box["width"] / 2,
                                      box["y"] + box["height"] / 2, steps=12)
                await human_delay(0.3, 0.6)
    except Exception:
        pass

    # Submit
    log("login: submit")
    await page.click("#login-form button[type=submit]")
    try:
        await page.wait_for_url(
            lambda u: "customer/account" in u and "login" not in u,
            timeout=35_000,
        )
        log(f"login: success at {page.url}")
        return True
    except Exception:
        pass

    await page.wait_for_timeout(3_000)
    html = await page.content()
    if "temporairement bloqué" in html.lower():
        log("login: ACCOUNT LOCKED after submit")
        raise AccountLocked()
    elif "identifiant" in html.lower() and "incorrect" in html.lower():
        log("login: bad credentials")
    else:
        log(f"login: did not redirect — url={page.url}")
    return False




# ---------------------------------------------------------------------------
# Scrape — collect data from authenticated session
# ---------------------------------------------------------------------------

async def scrape_data(ctx, page) -> dict[str, Any]:
    """Scrape toutes les données DG depuis une session authentifiée."""
    result: dict[str, Any] = {}

    # 1) Account dashboard
    log("navigate to account dashboard")
    try:
        await page.goto(f"{BASE_URL}/customer/account/index/",
                        wait_until="domcontentloaded", timeout=30_000)
    except Exception as e:
        log(f"navigation failed: {e}")
        return {"state": "error", "error": str(e)}

    await page.wait_for_timeout(2000)
    url = page.url

    if "customer/account/login" in url:
        return {"state": "expired"}

    html = await page.content()
    for pat in [r'Bonjour,?\s*([\w ]+)', r"Hello,\s*([\w ]+)",
                r'class="logged-in[^"]*">.*?(\w[\w ]+)</span>']:
        m = re.search(pat, html, re.I | re.DOTALL)
        if m:
            result["customer_name"] = m.group(1).strip()
            break

    # 2) Order history
    log("navigate to order history")
    try:
        await page.goto(f"{BASE_URL}/sales/order/history/",
                        wait_until="domcontentloaded", timeout=30_000)
        await page.wait_for_timeout(1500)
        if "login" not in page.url:
            order_html = await page.content()
            result["orders"] = parse_orders(order_html)
            log(f"orders: {len(result['orders'])}")
    except Exception as e:
        log(f"orders failed: {e}")
        result["orders"] = []

    if not result.get("orders"):
        result["orders"] = []

    # 3) Customer sections API
    log("fetch customer sections")
    try:
        ts = int(time.time())
        sections_data = await page.evaluate(f"""
            async () => {{
                const r = await fetch('/customer/section/load/?sections=machine_customer_section,premio-points&force_new_section_timestamp=true&_={ts}', {{
                    headers: {{'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}}
                }});
                if (!r.ok) return null;
                return await r.json();
            }}
        """)
        if sections_data:
            mc = sections_data.get("machine_customer_section") or {}
            if isinstance(mc, dict):
                machines = mc.get("machines") or mc.get("items") or []
                if isinstance(machines, list) and machines:
                    m = machines[0]
                    result["machine_info"] = {
                        "name": m.get("nickname") or m.get("name") or m.get("model_name", ""),
                        "model": m.get("model_name", ""),
                        "serial_number": m.get("serial_number", ""),
                        "wifi_status": m.get("wifi_status", ""),
                        "descaling_needed": bool(m.get("descaling_needed")),
                    }
            pp = sections_data.get("premio-points") or {}
            if isinstance(pp, dict):
                pts = pp.get("points") or pp.get("balance")
                if pts is not None:
                    result["loyalty_points"] = int(pts)
                    log(f"loyalty_points: {result['loyalty_points']}")
    except Exception as e:
        log(f"sections failed: {e}")

    # 4) GraphQL — machines + beverages
    log("fetch GraphQL data")
    try:
        cookies = await ctx.cookies(BASE_URL)
        token = next((c["value"] for c in cookies if c["name"] == "cai_magento_token"), None)

        if token:
            gql_machine = await page.evaluate(f"""
                async () => {{
                    const r = await fetch('/graphql', {{
                        method: 'POST',
                        headers: {{
                            'Content-Type': 'application/json',
                            'Authorization': 'Bearer {token}',
                            'X-Requested-With': 'XMLHttpRequest'
                        }},
                        body: JSON.stringify({{query: `query {{ customerMachines {{
                            id name serial_number generation color
                            main_fw_version connectivity_fw_version
                            next_descaling_date descaling_required
                            wifi current_status last_extraction_date last_activity_date
                            is_active is_deleted
                            model {{ name image_path type generation code }}
                        }} }}`}})
                    }});
                    if (!r.ok) return null;
                    return await r.json();
                }}
            """)

            if gql_machine:
                machines = (gql_machine.get("data") or {}).get("customerMachines") or []
                valid = [x for x in machines if not x.get("is_deleted")]
                valid.sort(key=lambda x: x.get("last_extraction_date") or "", reverse=True)
                if valid:
                    m = valid[0]
                    model = m.get("model") or {}
                    result["machine_info"] = {
                        "id": m.get("id"),
                        "name": m.get("name", ""),
                        "serial_number": m.get("serial_number", ""),
                        "generation": m.get("generation", ""),
                        "color": m.get("color", ""),
                        "firmware_main": m.get("main_fw_version", ""),
                        "firmware_connectivity": m.get("connectivity_fw_version", ""),
                        "next_descaling_date": m.get("next_descaling_date", ""),
                        "descaling_required": bool(m.get("descaling_required")),
                        "wifi": m.get("wifi"),
                        "current_status": m.get("current_status", ""),
                        "last_extraction_date": m.get("last_extraction_date", ""),
                        "last_activity_date": m.get("last_activity_date", ""),
                        "model_name": model.get("name", ""),
                        "model_image": model.get("image_path", ""),
                    }
                    machine_id = m.get("id")

                    if machine_id:
                        gql_bev = await page.evaluate(f"""
                            async () => {{
                                const r = await fetch('/graphql', {{
                                    method: 'POST',
                                    headers: {{
                                        'Content-Type': 'application/json',
                                        'Authorization': 'Bearer {token}',
                                        'X-Requested-With': 'XMLHttpRequest'
                                    }},
                                    body: JSON.stringify({{query: `{{ customerMachineBeverageHistory(machineId: {machine_id}, pageSize: 100, pageNo: 1) {{
                                        logs {{ id extraction_date beverage_name beverage_image overall_volume overall_temperature premio_points }}
                                    }} }}`}})
                                }});
                                if (!r.ok) return null;
                                return await r.json();
                            }}
                        """)
                        if gql_bev:
                            payload = (gql_bev.get("data") or {}).get("customerMachineBeverageHistory") or {}
                            logs = payload.get("logs") or []
                            history = [{"date": b.get("extraction_date", ""), "name": b.get("beverage_name", "")} for b in logs]
                            result["beverage_history"] = history[:20]
                            bev_counter = Counter(h["name"] for h in history if h["name"])
                            total = sum(bev_counter.values())
                            result["beverage_stats"] = {
                                "total": total,
                                "by_beverage": [{"name": n, "count": c, "percent": round(100 * c / total, 1)} for n, c in bev_counter.most_common(10)],
                            }
                            log(f"beverages: {total} total")

            if "loyalty_points" not in result and token:
                gql_pts = await page.evaluate(f"""
                    async () => {{
                        const r = await fetch('/graphql', {{
                            method: 'POST',
                            headers: {{
                                'Content-Type': 'application/json',
                                'Authorization': 'Bearer {token}',
                                'X-Requested-With': 'XMLHttpRequest'
                            }},
                            body: JSON.stringify({{query: `query {{ customer {{ points }} }}`}})
                        }});
                        if (!r.ok) return null;
                        return await r.json();
                    }}
                """)
                if gql_pts:
                    pts = ((gql_pts.get("data") or {}).get("customer") or {}).get("points")
                    if pts is not None:
                        result["loyalty_points"] = int(pts)
        else:
            log("no cai_magento_token found in cookies")
    except Exception as e:
        log(f"graphql error: {e}")

    has_data = bool(
        result.get("customer_name") or result.get("orders")
        or result.get("machine_info") or result.get("loyalty_points") is not None
    )
    result["state"] = "connected" if has_data else "degraded"
    return result


# ---------------------------------------------------------------------------
# Order parsing
# ---------------------------------------------------------------------------

def parse_orders(html: str) -> list[dict]:
    patterns = [
        (r'<span class="sr-only">Commande\s*:?\s*([\w\-]+)</span>(.*?)'
         r'(?=<span class="sr-only">Commande|$)', "fr"),
        (r'data-order-id="([\w\-]+)"[^>]*>(.*?)'
         r'(?=data-order-id=|</tbody>|$)', "data"),
        (r'/sales/order/view/order_id/(\d+)[^>]*>(.*?)(?=/sales/order/view/|$)', "url"),
    ]
    for pat, _ in patterns:
        matches = list(re.finditer(pat, html, re.DOTALL | re.I))
        if not matches:
            continue
        orders = []
        for block in matches:
            order_id = block.group(1).strip()
            body = block.group(2)
            m_date = re.search(r"(\d{2}/\d{2}/\d{4})", body)
            date = ""
            if m_date:
                d, mo, y = m_date.group(1).split("/")
                date = f"{y}-{mo}-{d}"
            m_total = re.search(r'([0-9]+[,\.][0-9]{2})\s*€', body)
            total = m_total.group(0) if m_total else ""
            orders.append({"id": order_id, "date": date, "total": total})
        return orders[:10]
    return []


# ---------------------------------------------------------------------------
# Push data to HA via webhook (no auth needed, no integration dependency)
# ---------------------------------------------------------------------------

def push_to_ha(ha_url: str, data: dict) -> int:
    body = json.dumps(data, default=str).encode()
    req = urllib.request.Request(
        f"{ha_url}/api/webhook/dolce_gusto_data_push",
        data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def amain() -> int:
    ha_url = os.environ.get("HA_URL", HA_URL_DEF).rstrip("/")
    dry_run = "--dry" in sys.argv

    if not ha_url and not dry_run:
        log("ERROR: HA_URL not set")
        return 2

    # Jitter 0-3min pour éviter un pattern trop régulier (détection bot)
    if "--dry" not in sys.argv and "--now" not in sys.argv:
        jitter = random.randint(0, 180)
        if jitter > 10:
            log(f"jitter: waiting {jitter}s")
            await asyncio.sleep(jitter)

    log("=== scrape start (playwright) ===")

    async_playwright = get_playwright()

    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            user_data_dir=USER_DATA_DIR,
            channel="chrome",
            headless=False,
            no_viewport=True,
            locale="fr-FR",
            timezone_id="Europe/Paris",
            args=["--window-position=-2000,0", "--window-size=1200,800"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        # Premier essai de scrape
        data = await scrape_data(ctx, page)
        state = data.get("state", "unknown")

        log(f"result: state={state}, customer={data.get('customer_name', '?')}, "
            f"points={data.get('loyalty_points', '?')}, "
            f"orders={len(data.get('orders', []))}, "
            f"machine={'machine_info' in data}")

        # Si session expirée → re-login inline (avec retry si browser crash)
        if state == "expired":
            if is_locked_out():
                log("skipping login — in lockout cooldown period")
                await ctx.close()
                return 6

            email, password, cs_key = get_credentials()
            if not email or not password or not cs_key:
                log("ERROR: credentials missing for re-login (check env vars or Keychain)")
                await ctx.close()
                return 5

            login_ok = False
            for attempt in range(2):
                if attempt > 0:
                    log(f"retry #{attempt}: relaunching browser context...")
                    try:
                        await ctx.close()
                    except Exception:
                        pass
                    ctx = await pw.chromium.launch_persistent_context(
                        user_data_dir=USER_DATA_DIR,
                        channel="chrome",
                        headless=False,
                        no_viewport=True,
                        locale="fr-FR",
                        timezone_id="Europe/Paris",
                        args=["--window-position=-2000,0", "--window-size=1200,800"],
                    )
                    page = ctx.pages[0] if ctx.pages else await ctx.new_page()

                log("session expired — starting inline re-login with CapSolver")
                try:
                    cs_token = solve_recaptcha(cs_key)
                except Exception as e:
                    log(f"capsolver failed: {type(e).__name__}: {e}")
                    await ctx.close()
                    return 3

                try:
                    login_ok = await do_login(ctx, page, email, password, cs_token)
                except AccountLocked:
                    set_lockout()
                    await ctx.close()
                    return 6
                except Exception as e:
                    log(f"login crashed: {type(e).__name__}: {e}")
                    login_ok = False

                if login_ok:
                    break

            if not login_ok:
                log("re-login failed after retries")
                await ctx.close()
                return 4

            clear_lockout()

            # Re-scrape après login réussi
            log("re-scraping after successful login...")
            data = await scrape_data(ctx, page)
            state = data.get("state", "unknown")
            log(f"after re-login: state={state}, customer={data.get('customer_name', '?')}")

        await ctx.close()

    if dry_run:
        log("DRY RUN — full data:")
        print(json.dumps(data, indent=2, default=str)[:5000])
        return 0

    if state in ("connected", "degraded"):
        code = push_to_ha(ha_url, data)
        log(f"push: webhook={code}")
    else:
        log(f"not pushing (state={state})")
        return 3

    log("=== scrape ok ===")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(amain()))
