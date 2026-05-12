#!/Users/iMac/.dolce_gusto_venv/bin/python3
"""Dolce Gusto — login autonome via Playwright + CapSolver token injection.

Stratégie : on laisse Playwright gérer Imperva (vrai Chrome = _abck valide),
et on remplace le reCAPTCHA v3 Enterprise par un token CapSolver (~0.9 score).
On override window.grecaptcha.execute pour qu'il retourne notre token, puis on
soumet le formulaire de login normalement.

Flux :
  1. Récupère un token reCAPTCHA v3 via CapSolver
  2. Playwright lance Chrome réel (channel="chrome") avec profil persistant
  3. Homepage warmup → Imperva génère un _abck valide
  4. Navigation login page → attend le chargement de grecaptcha
  5. Injecte un script qui override grecaptcha.execute pour retourner le token CS
  6. Remplit email + password, clic submit
  7. Magento loginPost accepte (captcha score élevé)
  8. Extrait les cookies, pousse à HA

Env vars :
  HA_URL, HA_TOKEN        HA connection (requis)
  DG_EMAIL, DG_PASSWORD   Credentials DG (requis)
  DG_CAPSOLVER_KEY        CapSolver API key (requis)
  DG_HEADFUL=1            Window visible (debug)
  DG_USER_DATA            Profile dir (défaut ~/.dolce_gusto_playwright_profile)

Log : /tmp/dolce-gusto-playwright.out.log via launchd plist.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import subprocess
import sys
import time
import urllib.request

LOGIN_URL         = "https://www.dolce-gusto.fr/customer/account/login/"
HOME_URL          = "https://www.dolce-gusto.fr/"
SITEKEY           = "6LeLpHAoAAAAAJPhOpL_JvPOQLuIKhyaKcNfk7Nf"
PAGE_ACTION       = "login"
HA_URL_DEF        = ""  # Set via HA_URL env var (in LaunchAgent plist)
USER_DATA_DIR_DEF = "/Users/iMac/.dolce_gusto_playwright_profile"

# Cookies Imperva/Akamai à ne PAS pousser à HA (ils expirent vite)
IMPERVA_COOKIES = {
    "_abck", "bm_mi", "bm_s", "bm_so", "bm_ss", "bm_sc", "bm_sz", "bm_lso", "bm_sv",
    "ak_bmsc", "AWSALB", "AWSALBCORS",
}


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}", flush=True)


def cap_post(url: str, data: dict) -> dict:
    """POST request to CapSolver API with error handling."""
    req = urllib.request.Request(
        url, data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except Exception as e:
        raise RuntimeError(f"CapSolver API request failed: {e}") from e


def solve_recaptcha(client_key: str) -> str:
    """Obtient un token reCAPTCHA v3 Enterprise via CapSolver. Retourne le token."""
    log("capsolver: createTask")
    task = cap_post("https://api.capsolver.com/createTask", {
        "clientKey": client_key,
        "task": {
            "type":        "ReCaptchaV3EnterpriseTaskProxyLess",
            "websiteURL":  LOGIN_URL,
            "websiteKey":  SITEKEY,
            "pageAction":  PAGE_ACTION,
            "minScore":    0.7,
        },
    })
    if task.get("errorId"):
        raise RuntimeError(f"CapSolver createTask error: {task}")
    task_id = task["taskId"]

    for attempt in range(40):
        time.sleep(3)
        r = cap_post("https://api.capsolver.com/getTaskResult",
                     {"clientKey": client_key, "taskId": task_id})
        status = r.get("status")
        if status == "ready":
            token = r["solution"]["gRecaptchaResponse"]
            log(f"capsolver: token obtained (len={len(token)}) in {(attempt+1)*3}s")
            return token
        if status == "failed":
            raise RuntimeError(f"CapSolver failed: {r}")
    raise RuntimeError("CapSolver timeout")


def ha_post(ha_url: str, ha_token: str, path: str, data: dict | None = None) -> tuple[int, str]:
    url = f"{ha_url.rstrip('/')}{path}"
    body = json.dumps(data or {}).encode()
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Authorization": f"Bearer {ha_token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", errors="replace")[:500]
    except urllib.error.HTTPError as e:
        return e.code, f"HTTP {e.code}: {e.reason}"
    except Exception as e:
        return 0, f"error: {type(e).__name__}: {e}"


async def human_delay(a: float = 0.8, b: float = 2.0) -> None:
    await asyncio.sleep(random.uniform(a, b))


async def login_with_capsolver(email: str, password: str, cs_token: str) -> tuple[list[dict], str]:
    """Retourne (cookies, status)."""
    # patchright > playwright pour échapper aux détections
    try:
        from patchright.async_api import async_playwright
    except ImportError:
        log("patchright non disponible, fallback playwright")
        from playwright.async_api import async_playwright  # type: ignore

    user_data_dir = os.environ.get("DG_USER_DATA", USER_DATA_DIR_DEF)

    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            channel="chrome",
            headless=False,
            no_viewport=True,
            locale="fr-FR",
            timezone_id="Europe/Paris",
            args=["--window-position=-2000,0", "--window-size=1200,800"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        log("goto home warmup")
        try:
            await page.goto(HOME_URL, wait_until="load", timeout=60_000)
        except Exception as e:
            log(f"warmup navigation failed: {e}")
            await ctx.close()
            return [], "failed"
        await human_delay(5.0, 8.0)

        # Accept cookies
        for sel in ["#onetrust-accept-btn-handler",
                    "button:has-text('Tout accepter')",
                    "button:has-text('Accepter')"]:
            try:
                await page.click(sel, timeout=3_000)
                log(f"cookies accepted ({sel})")
                break
            except Exception:
                pass
        await human_delay(1.0, 2.0)
        await page.mouse.wheel(0, 400)
        await human_delay(0.6, 1.4)

        log("goto login")
        try:
            await page.goto(LOGIN_URL, wait_until="load", timeout=60_000)
        except Exception as e:
            log(f"login page navigation failed: {e}")
            await ctx.close()
            return [], "failed"
        await human_delay(3.0, 5.0)

        # Cookie banner si présent
        for sel in ["#onetrust-accept-btn-handler", "button:has-text('Accepter')"]:
            try:
                await page.click(sel, timeout=2_000); break
            except Exception:
                continue

        # Check if already locked
        html = await page.content()
        if "temporairement bloqué" in html.lower():
            log("account locked (detected on page)")
            await ctx.close()
            return [], "locked"

        # Override grecaptcha.execute to return our CapSolver token
        stub_ok = await page.evaluate(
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
                return typeof window.grecaptcha === 'object' &&
                       typeof window.grecaptcha.execute === 'function';
            }""", cs_token
        )
        log(f"grecaptcha stub ready: {stub_ok}")

        # Fill form (typed character-by-character)
        log("fill form")
        try:
            await page.click("#email", timeout=10_000)
            await page.type("#email", email, delay=random.randint(50, 120))
            await human_delay(0.4, 0.9)
            await page.click("#pass", timeout=10_000)
            await page.type("#pass", password, delay=random.randint(50, 120))
            await human_delay(0.8, 1.6)
        except Exception as e:
            log(f"form fill failed: {e}")
            await ctx.close()
            return [], "failed"

        # Mouse trail to submit (humanisation)
        try:
            btn = await page.query_selector("#login-form button[type=submit]")
            if btn:
                box = await btn.bounding_box()
                if box:
                    await page.mouse.move(box["x"] + 10, box["y"] - 40, steps=8)
                    await human_delay(0.2, 0.5)
                    await page.mouse.move(box["x"] + box["width"]/2,
                                          box["y"] + box["height"]/2, steps=12)
                    await human_delay(0.3, 0.6)
        except Exception:
            pass  # Non-bloquant

        # Submit — wait for navigation away from login
        log("submit")
        await page.click("#login-form button[type=submit]")
        try:
            await page.wait_for_url(
                lambda u: "customer/account" in u and "login" not in u,
                timeout=35_000,
            )
            log(f"logged in at {page.url}")
            cookies = await ctx.cookies(HOME_URL)
            await ctx.close()
            return cookies, "ok"
        except Exception:
            pass

        # Failure: inspect why
        await page.wait_for_timeout(3_000)
        html = await page.content()
        if "temporairement bloqué" in html.lower():
            log("ACCOUNT LOCKED after submit")
            await ctx.close()
            return [], "locked"
        if "identifiant" in html.lower() and "incorrect" in html.lower():
            log("bad credentials")
            await ctx.close()
            return [], "failed"
        log(f"login did not redirect — url={page.url}")
        try:
            with open("/tmp/dolce-gusto-post-submit.html", "w", encoding="utf-8") as f:
                f.write(html)
            log("saved /tmp/dolce-gusto-post-submit.html")
        except Exception:
            pass
        await ctx.close()
        return [], "failed"


def cookies_to_header(cookies: list[dict], exclude: set[str]) -> str:
    return "; ".join(f"{c['name']}={c['value']}"
                     for c in cookies if c["name"] not in exclude)


def keychain_get(service: str, account: str) -> str:
    """Retrieve a password from macOS Keychain."""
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


async def amain() -> int:
    ha_url   = os.environ.get("HA_URL", HA_URL_DEF).rstrip("/")
    ha_token = os.environ.get("HA_TOKEN", "")
    email    = os.environ.get("DG_EMAIL", "")
    password = os.environ.get("DG_PASSWORD", "")
    cs_key   = os.environ.get("DG_CAPSOLVER_KEY", "")

    # Keychain fallback si DG_USE_KEYCHAIN=1 ou variables absentes
    if os.environ.get("DG_USE_KEYCHAIN") == "1" or (not email or not password):
        if not email:
            email = keychain_get("dolce-gusto", "email")
        if not password:
            password = keychain_get("dolce-gusto", "password")
        if not cs_key:
            cs_key = keychain_get("dolce-gusto", "capsolver_key")

    for k, v in [("HA_TOKEN", ha_token), ("DG_EMAIL", email),
                 ("DG_PASSWORD", password), ("DG_CAPSOLVER_KEY", cs_key)]:
        if not v:
            log(f"ERROR: {k} not set"); return 2

    log("=== DG login (playwright + capsolver) start ===")
    try:
        cs_token = solve_recaptcha(cs_key)
    except Exception as e:
        log(f"capsolver failed: {type(e).__name__}: {e}")
        return 3

    try:
        cookies, status = await login_with_capsolver(email, password, cs_token)
    except Exception as e:
        log(f"login exception: {type(e).__name__}: {e}")
        return 4

    if status == "locked":
        log("aborting — account locked"); return 5
    if status != "ok":
        log(f"login failed status={status}"); return 6

    names = [c["name"] for c in cookies]
    has_phpsess = "PHPSESSID" in names
    has_mage    = "cai_magento_token" in names
    log(f"cookies: PHPSESSID={has_phpsess} cai_magento_token={has_mage} total={len(cookies)}")

    cookie_hdr = cookies_to_header(cookies, IMPERVA_COOKIES)
    log(f"pushing {len(cookie_hdr)} chars to HA")

    # Essayer d'abord le service natif de l'intégration custom
    code, body = ha_post(ha_url, ha_token,
                         "/api/services/dolce_gusto/update_cookie",
                         {"cookie": cookie_hdr})
    log(f"dolce_gusto.update_cookie -> {code}")
    if code != 200:
        # Fallback sur l'ancien python_script
        log(f"custom integration failed ({body}), trying python_script fallback")
        code, body = ha_post(ha_url, ha_token,
                             "/api/services/python_script/save_dg_cookie",
                             {"cookie": cookie_hdr})
        log(f"save_dg_cookie -> {code}")
        if code != 200:
            log(f"push failed: {body}"); return 7

    # Déclencher le refresh des données
    code, _ = ha_post(ha_url, ha_token,
                      "/api/services/dolce_gusto/refresh", {})
    log(f"dolce_gusto.refresh -> {code}")
    if code != 200:
        code, _ = ha_post(ha_url, ha_token,
                          "/api/services/script/dg_save_and_refresh", {})
        log(f"dg_save_and_refresh (fallback) -> {code}")
    log("=== DG login ok ===")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(amain()))
