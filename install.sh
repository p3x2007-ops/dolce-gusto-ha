#!/bin/bash
# Dolce Gusto HA — Script d'installation
# Usage: bash install.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$HOME/.dolce_gusto_venv"
PROFILE_DIR="$HOME/.dolce_gusto_playwright_profile"

echo "=== Dolce Gusto HA — Installation ==="
echo

# 1. Créer le venv Python
echo "1. Creation venv Python..."
if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
    echo "   Venv cree: $VENV_DIR"
else
    echo "   Venv existant: $VENV_DIR"
fi

echo "2. Installation dependances..."
"$VENV_DIR/bin/pip" install --upgrade pip -q
"$VENV_DIR/bin/pip" install patchright requests -q
echo "   patchright + requests installes"

echo "3. Installation navigateur Chromium (patchright)..."
"$VENV_DIR/bin/python3" -m patchright install chromium 2>/dev/null || true

# 2. Créer le profil Playwright
echo "4. Profil Playwright..."
mkdir -p "$PROFILE_DIR"
echo "   Profil: $PROFILE_DIR"

# 3. Copier les scripts
echo "5. Copie des scripts..."
for f in dolce_gusto_scrape_and_push.py dolce_gusto_playwright_login.py dolce_gusto_heartbeat.py; do
    cp "$SCRIPT_DIR/$f" "$HOME/$f"
    chmod +x "$HOME/$f"
    echo "   ~/$f"
done

# 4. Configurer les LaunchAgents
echo "6. Configuration LaunchAgents..."
mkdir -p "$HOME/Library/LaunchAgents"

for plist in com.user.dolce-gusto-refresh.plist com.user.dolce-gusto-heartbeat.plist; do
    sed -e "s|/path/to/.dolce_gusto_venv|$VENV_DIR|g" \
        -e "s|/path/to/dolce_gusto|$HOME/dolce_gusto|g" \
        -e "s|/Users/YOUR_USERNAME|$HOME|g" \
        "$SCRIPT_DIR/launchagents/$plist" > "$HOME/Library/LaunchAgents/$plist"
    echo "   ~/Library/LaunchAgents/$plist"
done

echo
echo "=== Installation terminee ==="
echo
echo "ETAPES SUIVANTES :"
echo "  1. Configurer vos credentials :"
echo "     bash $SCRIPT_DIR/dolce_gusto_setup_keychain.sh"
echo
echo "  2. Editer les LaunchAgents pour ajouter HA_URL et HA_TOKEN :"
echo "     nano ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist"
echo "     nano ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist"
echo
echo "  3. Charger les LaunchAgents :"
echo "     launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist"
echo "     launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist"
echo
echo "  4. Premier login (mode visible pour debug) :"
echo "     export HA_URL='https://your-instance.ui.nabu.casa'"
echo "     export HA_TOKEN='your_token'"
echo "     export DG_HEADFUL=1"
echo "     ~/dolce_gusto_playwright_login.py"
