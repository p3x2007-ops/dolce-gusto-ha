#!/bin/bash
# Dolce Gusto — Script de diagnostic v2
# Usage: bash ~/dolce_gusto_diagnostic.sh

set -e

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo "=== DOLCE GUSTO DIAGNOSTIC v2 ==="
echo "Date: $(date '+%Y-%m-%d %H:%M:%S')"
echo

echo "1. LAUNCHAGENTS STATUS"
echo "----------------------"
launchctl list | grep dolce || echo "Aucun service dolce actif"
echo

echo "2. VENV PYTHON"
echo "--------------"
VENV="/Users/iMac/.dolce_gusto_venv/bin/python3"
if [ -f "$VENV" ]; then
    echo -e "${GREEN}✓${NC} $($VENV --version)"
    echo "  SSL: $($VENV -c 'import ssl; print(ssl.OPENSSL_VERSION)')"
    echo "  patchright: $($VENV -c 'import patchright; print("OK")' 2>/dev/null || echo 'NON INSTALLÉ')"
    echo "  curl_cffi: $($VENV -c 'import curl_cffi; print(curl_cffi.__version__)' 2>/dev/null || echo 'NON INSTALLÉ')"
else
    echo -e "${RED}✗ Venv introuvable${NC}"
fi
echo

echo "3. PROFIL PLAYWRIGHT"
echo "--------------------"
PROFILE="$HOME/.dolce_gusto_playwright_profile"
if [ -d "$PROFILE" ]; then
    echo -e "${GREEN}✓${NC} $(du -sh "$PROFILE" | cut -f1)"
else
    echo -e "${RED}✗ Profil absent${NC}"
fi
echo

echo "4. KEYCHAIN"
echo "-----------"
KCH_EMAIL=$(security find-generic-password -s "dolce-gusto" -a "email" -w 2>/dev/null || echo "")
KCH_PASS=$(security find-generic-password -s "dolce-gusto" -a "password" -w 2>/dev/null || echo "")
KCH_CAP=$(security find-generic-password -s "dolce-gusto" -a "capsolver_key" -w 2>/dev/null || echo "")
[ -n "$KCH_EMAIL" ] && echo -e "${GREEN}✓${NC} email: ${KCH_EMAIL:0:5}***" || echo -e "${RED}✗ email: ABSENT${NC}"
[ -n "$KCH_PASS" ] && echo -e "${GREEN}✓${NC} password: ***" || echo -e "${RED}✗ password: ABSENT${NC}"
[ -n "$KCH_CAP" ] && echo -e "${GREEN}✓${NC} capsolver_key: ${KCH_CAP:0:10}..." || echo -e "${YELLOW}⚠ capsolver_key: ABSENT (env var fallback)${NC}"
echo

echo "5. LOGS SCRAPE (playwright)"
echo "---------------------------"
if [ -f /tmp/dolce-gusto-playwright.out.log ]; then
    echo "Dernières 15 lignes:"
    tail -15 /tmp/dolce-gusto-playwright.out.log
else
    echo "Aucun log"
fi
echo

echo "6. LOGS HEARTBEAT"
echo "-----------------"
if [ -f /tmp/dolce-gusto-heartbeat.out.log ]; then
    echo "Dernières 10 lignes:"
    tail -10 /tmp/dolce-gusto-heartbeat.out.log
else
    echo "Aucun log"
fi
echo

echo "7. HEARTBEAT STATE"
echo "------------------"
[ -f /tmp/dolce-gusto-heartbeat.state ] && echo "State: $(cat /tmp/dolce-gusto-heartbeat.state)" || echo "Aucun état"
[ -f /tmp/dolce-gusto-degraded-since ] && echo "Degraded since: $(cat /tmp/dolce-gusto-degraded-since)" || echo "Not degraded"
echo

echo "8. ERREURS RÉCENTES"
echo "-------------------"
for f in /tmp/dolce-gusto-playwright.err.log /tmp/dolce-gusto-heartbeat.err.log; do
    if [ -f "$f" ] && [ -s "$f" ]; then
        echo "$(basename $f):"
        tail -5 "$f" | grep -v "^$" || true
    fi
done
echo

echo "9. CONNECTIVITÉ HA"
echo "------------------"
HA_URL="https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa"
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "$HA_URL/api/" -m 5 2>/dev/null || echo "000")
if [ "$HTTP_CODE" = "401" ] || [ "$HTTP_CODE" = "200" ]; then
    echo -e "${GREEN}✓${NC} HA accessible (HTTP $HTTP_CODE)"
else
    echo -e "${RED}✗${NC} HA inaccessible (HTTP $HTTP_CODE)"
fi
echo

echo "10. FICHIERS PRINCIPAUX"
echo "-----------------------"
for f in ~/dolce_gusto_scrape_and_push.py ~/dolce_gusto_playwright_login.py ~/dolce_gusto_heartbeat.py; do
    [ -f "$f" ] && echo -e "${GREEN}✓${NC} $(basename $f)" || echo -e "${RED}✗${NC} $(basename $f) MANQUANT"
done
echo

echo "=== FIN DIAGNOSTIC ==="
echo
echo "COMMANDES UTILES:"
echo "  bash ~/dolce_gusto_setup_keychain.sh   # Configurer email/password"
echo "  ~/dolce_gusto_scrape_and_push.py --dry # Test scrape sans push"
echo "  DG_HEADFUL=1 ~/dolce_gusto_playwright_login.py  # Login visible"
