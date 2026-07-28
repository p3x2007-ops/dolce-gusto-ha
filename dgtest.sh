#!/bin/bash
# Download new script (Profile 2) + run test
echo "Téléchargement nouvelle version..."
curl -fsSL "http://homeassistant.local:8123/local/dolce_gusto_mac/dolce_gusto_refresh.py?v=$(date +%s)" -o ~/dolce_gusto_refresh.py
echo "OK ($(wc -c < ~/dolce_gusto_refresh.py) bytes)"
echo ""
echo "Lancement test..."
echo "⚠️  macOS va peut-être afficher une popup Keychain — clique 'Toujours autoriser' + tape ton mot de passe Mac"
echo ""
export HA_URL='http://homeassistant.local:8123'
export HA_TOKEN='eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJlNjk4YWJhNDYwNmU0NjcxYjM0OTM5OTAzZGE5ZjQ2MCIsImlhdCI6MTc3NzIxODI1MywiZXhwIjoyMDkyNTc4MjUzfQ.CgBUgEu8-0T1-qPW1A-YediE42OMbOgxtNHNMjkwEK0'
python3 ~/dolce_gusto_refresh.py
