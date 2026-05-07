#!/usr/bin/env python3
"""Dolce Gusto — Scrape via Playwright (vrai navigateur) et push data à HA.

Le site dolce-gusto.fr utilise Imperva + Akamai Bot Manager qui bloquent
toute requête HTTP classique (même curl_cffi). Seul un vrai navigateur
peut passer. Ce script utilise le profil Chrome persistant (déjà loggé)
pour scraper les données et les pousser à HA via webhook.

Usage :
  ./dolce_gusto_scrape_and_push.py          # Scrape + push
  ./dolce_gusto_scrape_and_push.py --dry    # Scrape sans push (debug)

Env vars :
  HA_URL, HA_TOKEN   (requis sauf --dry)
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

BASE_URL = "https://www.dolce-gusto.fr"
GRAPHQL_URL = f"{BASE_URL}/graphql"
USER_DATA_DIR = os.environ.get(
    "DG_USER_DATA",
    str(Path.home() / ".dolce_gusto_playwright_profile"),
)


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} [scrape] {msg}", flush=True)


async def scrape_via_playwright() -> dict[str, Any]:
    """Scrape toutes les données DG via un vrai navigateur."""
    try:
        from patchright.async_api import async_playwright
    except ImportError:
        from playwright.async_api import async_playwright

    result: dict[str, Any] = {}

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

        # 1) Account dashboard
        log("navigate to account dashboard")
        try:
            await page.goto(f"{BASE_URL}/customer/account/index/",
                          wait_until="domcontentloaded", timeout=30_000)
        except Exception as e:
            log(f"navigation failed: {e}")
            await ctx.close()
            return {"state": "error", "error": str(e)}

        await page.wait_for_timeout(2000)
        url = page.url

        if "customer/account/login" in url:
            log("session expired — redirected to login")
            await ctx.close()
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

                        # Beverages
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
                                from collections import Counter
                                bev_counter = Counter(h["name"] for h in history if h["name"])
                                total = sum(bev_counter.values())
                                result["beverage_stats"] = {
                                    "total": total,
                                    "by_beverage": [{"name": n, "count": c, "percent": round(100*c/total, 1)} for n, c in bev_counter.most_common(10)],
                                }
                                log(f"beverages: {total} total")

                # Customer points fallback
                if "loyalty_points" not in result:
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

        await ctx.close()

    has_data = bool(
        result.get("customer_name") or result.get("orders")
        or result.get("machine_info") or result.get("loyalty_points") is not None
    )
    result["state"] = "connected" if has_data else "degraded"
    return result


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


def push_to_ha(ha_url: str, ha_token: str, data: dict) -> tuple[int, int]:
    """Push data via webhook + cookie via service."""
    body = json.dumps(data, default=str).encode()
    req = urllib.request.Request(
        f"{ha_url}/api/webhook/dolce_gusto_data_push",
        data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    data_code = 0
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data_code = r.status
    except urllib.error.HTTPError as e:
        data_code = e.code
    except Exception:
        pass

    body2 = json.dumps({}).encode()
    req2 = urllib.request.Request(
        f"{ha_url}/api/services/dolce_gusto/refresh",
        data=body2, method="POST",
        headers={"Authorization": f"Bearer {ha_token}", "Content-Type": "application/json"},
    )
    refresh_code = 0
    try:
        with urllib.request.urlopen(req2, timeout=15) as r:
            refresh_code = r.status
    except Exception:
        pass

    return data_code, refresh_code


async def amain() -> int:
    ha_url = os.environ.get("HA_URL", "").rstrip("/")
    ha_token = os.environ.get("HA_TOKEN", "")
    dry_run = "--dry" in sys.argv

    if not ha_url and not dry_run:
        log("ERROR: HA_URL not set")
        return 2
    if not ha_token and not dry_run:
        log("ERROR: HA_TOKEN not set")
        return 2

    log("=== scrape start (playwright) ===")
    data = await scrape_via_playwright()

    state = data.get("state", "unknown")
    log(f"result: state={state}, customer={data.get('customer_name', '?')}, "
        f"points={data.get('loyalty_points', '?')}, "
        f"orders={len(data.get('orders', []))}, "
        f"machine={'machine_info' in data}")

    if dry_run:
        log("DRY RUN — full data:")
        print(json.dumps(data, indent=2, default=str)[:5000])
        return 0

    needs_login = state == "expired" or (state == "degraded" and not data.get("customer_name"))
    if needs_login:
        log(f"session needs renewal (state={state}) — triggering login script with CapSolver")
        import subprocess
        login_script = str(Path.home() / "dolce_gusto_playwright_login.py")
        result = subprocess.run([login_script], capture_output=True, text=True, timeout=300,
                              env={**os.environ})
        log(f"login script exit: {result.returncode}")
        if result.returncode == 0:
            log("re-login ok, re-scraping...")
            data = await scrape_via_playwright()
            state = data.get("state", "unknown")
            log(f"after re-login: state={state}")
        else:
            log(f"login failed (exit {result.returncode})")
            if result.stdout:
                log(f"stdout: {result.stdout[-300:]}")
            return 4

    if state in ("connected", "degraded"):
        data_code, refresh_code = push_to_ha(ha_url, ha_token, data)
        log(f"push: data_webhook={data_code}, refresh={refresh_code}")
    else:
        log(f"not pushing (state={state})")
        return 3

    log("=== scrape ok ===")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(amain()))
