#!/bin/bash
# Dolce Gusto — Validation post-audit
# Vérifie que toutes les corrections sont appliquées

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=== DOLCE GUSTO VALIDATION POST-AUDIT ==="
echo

ERRORS=0
WARNINGS=0

# 1. Syntaxe Python
echo -n "1. Syntaxe Python... "
if python3 -m py_compile /Users/iMac/dolce_gusto_playwright_login.py 2>/dev/null && \
   python3 -m py_compile /Users/iMac/dolce_gusto_refresh.py 2>/dev/null; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${RED}✗ ERREUR${NC}"
    ((ERRORS++))
fi

# 2. LaunchAgents chargés
echo -n "2. LaunchAgents actifs... "
COUNT=$(launchctl list | grep -c dolce || true)
if [ "$COUNT" -eq 2 ]; then
    echo -e "${GREEN}✓ OK (2/2)${NC}"
else
    echo -e "${YELLOW}⚠ WARNING ($COUNT/2)${NC}"
    ((WARNINGS++))
fi

# 3. Token HA dans plist
echo -n "3. Token HA mis à jour... "
PLIST_TOKEN=$(plutil -extract EnvironmentVariables.HA_TOKEN raw ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist 2>/dev/null || echo "")
if [[ "$PLIST_TOKEN" == eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiI1YTg3MTUwYWVkOGM0YWY5OTRlMGNkYWZkYjIwOWVmYiIsImlhdCI6MTc3NzQ4OTAxOSwiZXhwIjoyMDkyODQ5MDE5fQ.D0QQ8r9AI2w9WZp8zV4gpI7y7roKW8jyyoldpEcUqvQ ]]; then
    echo -e "${GREEN}✓ OK (Nabu Casa)${NC}"
else
    echo -e "${RED}✗ ERREUR (ancien token)${NC}"
    ((ERRORS++))
fi

# 4. URL HA dans plist
echo -n "4. URL HA Nabu Casa... "
PLIST_URL=$(plutil -extract EnvironmentVariables.HA_URL raw ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist 2>/dev/null || echo "")
if [[ "$PLIST_URL" == *"nabu.casa"* ]]; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${RED}✗ ERREUR (URL obsolète)${NC}"
    ((ERRORS++))
fi

# 5. HA_URL_DEF dans refresh.py
echo -n "5. HA_URL_DEF défini... "
if grep -q '^HA_URL_DEF = "https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa"' /Users/iMac/dolce_gusto_refresh.py; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${RED}✗ ERREUR${NC}"
    ((ERRORS++))
fi

# 6. HA_URL_DEF dans playwright_login.py
echo -n "6. HA_URL_DEF playwright... "
if grep -q '^HA_URL_DEF.*nabu\.casa' /Users/iMac/dolce_gusto_playwright_login.py; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${RED}✗ ERREUR${NC}"
    ((ERRORS++))
fi

# 7. Profil Playwright existe
echo -n "7. Profil Playwright... "
if [ -d "$HOME/.dolce_gusto_playwright_profile" ]; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${YELLOW}⚠ WARNING (absent)${NC}"
    ((WARNINGS++))
fi

# 8. Chrome cookies
echo -n "8. Chrome cookies Profile 2... "
COOKIE_FILE="$HOME/Library/Application Support/Google/Chrome/Profile 2/Cookies"
if [ -f "$COOKIE_FILE" ]; then
    AGE=$(($(date +%s) - $(stat -f %m "$COOKIE_FILE")))
    if [ $AGE -lt 86400 ]; then  # < 24h
        echo -e "${GREEN}✓ OK (modifié il y a ${AGE}s)${NC}"
    else
        echo -e "${YELLOW}⚠ WARNING (ancien: $AGE s)${NC}"
        ((WARNINGS++))
    fi
else
    echo -e "${RED}✗ ERREUR (absent)${NC}"
    ((ERRORS++))
fi

# 9. Dépendances Python
echo -n "9. Dépendances Python... "
MISSING=""
for pkg in patchright playwright browser-cookie3 requests beautifulsoup4; do
    if ! pip3 list 2>/dev/null | grep -qi "^$pkg "; then
        MISSING="$MISSING $pkg"
    fi
done
if [ -z "$MISSING" ]; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${RED}✗ ERREUR (manquants:$MISSING)${NC}"
    ((ERRORS++))
fi

# 10. Connectivité HA
echo -n "10. Connectivité HA... "
if command -v curl &>/dev/null; then
    HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa/api/" -m 5 || echo "000")
    if [ "$HTTP_CODE" = "401" ] || [ "$HTTP_CODE" = "200" ]; then
        echo -e "${GREEN}✓ OK (HTTP $HTTP_CODE)${NC}"
    else
        echo -e "${RED}✗ ERREUR (HTTP $HTTP_CODE)${NC}"
        ((ERRORS++))
    fi
else
    echo -e "${YELLOW}⚠ curl absent${NC}"
    ((WARNINGS++))
fi

# 11. Deprecated warnings
echo -n "11. Deprecated markers... "
if grep -q "DEPRECATED" /Users/iMac/dolce_gusto_refresh.py && \
   grep -q "DEPRECATED" /Users/iMac/dolce_gusto_heartbeat.applescript; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${YELLOW}⚠ WARNING (absent)${NC}"
    ((WARNINGS++))
fi

# 12. Script diagnostic
echo -n "12. Script diagnostic... "
if [ -x /Users/iMac/dolce_gusto_diagnostic.sh ]; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${RED}✗ ERREUR (absent ou non exécutable)${NC}"
    ((ERRORS++))
fi

# 13. Documentation
echo -n "13. Documentation README... "
if [ -f /Users/iMac/DOLCE_GUSTO_README.md ]; then
    LINES=$(wc -l < /Users/iMac/DOLCE_GUSTO_README.md | tr -d ' ')
    echo -e "${GREEN}✓ OK ($LINES lignes)${NC}"
else
    echo -e "${YELLOW}⚠ WARNING (absent)${NC}"
    ((WARNINGS++))
fi

# 14. Gestion erreurs améliorée
echo -n "14. Error handling... "
if grep -q 'HTTPError' /Users/iMac/dolce_gusto_playwright_login.py && \
   grep -q 'type(e).__name__' /Users/iMac/dolce_gusto_playwright_login.py; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${YELLOW}⚠ WARNING (partiel)${NC}"
    ((WARNINGS++))
fi

# 15. Init script protection
echo -n "15. Init script safety... "
if grep -q 'if (document.head)' /Users/iMac/dolce_gusto_playwright_login.py; then
    echo -e "${GREEN}✓ OK${NC}"
else
    echo -e "${YELLOW}⚠ WARNING${NC}"
    ((WARNINGS++))
fi

echo
echo "============================================"
if [ $ERRORS -eq 0 ] && [ $WARNINGS -eq 0 ]; then
    echo -e "${GREEN}✓ AUDIT COMPLET — AUCUNE ERREUR${NC}"
    exit 0
elif [ $ERRORS -eq 0 ]; then
    echo -e "${YELLOW}⚠ AUDIT OK avec $WARNINGS avertissement(s)${NC}"
    exit 0
else
    echo -e "${RED}✗ AUDIT ÉCHOUÉ : $ERRORS erreur(s), $WARNINGS avertissement(s)${NC}"
    exit 1
fi
