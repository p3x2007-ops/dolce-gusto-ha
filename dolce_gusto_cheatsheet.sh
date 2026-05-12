#!/bin/bash
# Dolce Gusto — Cheatsheet des commandes utiles
# Source: source ~/dolce_gusto_cheatsheet.sh

# Alias rapides
alias dg-diag='bash ~/dolce_gusto_diagnostic.sh'
alias dg-validate='bash ~/dolce_gusto_validate.sh'
alias dg-logs-refresh='tail -50 /tmp/dolce-gusto-refresh.out.log'
alias dg-logs-playwright='tail -50 /tmp/dolce-gusto-playwright.out.log'
alias dg-logs-heartbeat='tail -20 /tmp/dolce-gusto-heartbeat.out.log'
alias dg-logs-all='tail -20 /tmp/dolce-gusto-*.out.log'
alias dg-errors='tail -20 /tmp/dolce-gusto-*.err.log'
alias dg-status='launchctl list | grep dolce'

# Fonctions utiles

dg-reload() {
    echo "🔄 Rechargement LaunchAgents..."
    launchctl unload ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist 2>/dev/null
    launchctl unload ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist 2>/dev/null
    launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist
    launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist
    echo "✅ Rechargement terminé"
    dg-status
}

dg-test-login() {
    echo "🧪 Test login Playwright (mode visible)..."
    export DG_HEADFUL=1
    export HA_URL="https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa"
    export HA_TOKEN="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiI1YTg3MTUwYWVkOGM0YWY5OTRlMGNkYWZkYjIwOWVmYiIsImlhdCI6MTc3NzQ4OTAxOSwiZXhwIjoyMDkyODQ5MDE5fQ.D0QQ8r9AI2w9WZp8zV4gpI7y7roKW8jyyoldpEcUqvQ"

    if [ -z "$DG_EMAIL" ] || [ -z "$DG_PASSWORD" ] || [ -z "$DG_CAPSOLVER_KEY" ]; then
        echo "⚠️  Variables manquantes. Définissez:"
        echo "   export DG_EMAIL='votre@email.fr'"
        echo "   export DG_PASSWORD='votrepassword'"
        echo "   export DG_CAPSOLVER_KEY='CAP-...'"
        return 1
    fi

    python3 ~/dolce_gusto_playwright_login.py
}

dg-test-refresh() {
    echo "🧪 Test refresh cookies Chrome..."
    export HA_URL="https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa"
    export HA_TOKEN="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiI1YTg3MTUwYWVkOGM0YWY5OTRlMGNkYWZkYjIwOWVmYiIsImlhdCI6MTc3NzQ4OTAxOSwiZXhwIjoyMDkyODQ5MDE5fQ.D0QQ8r9AI2w9WZp8zV4gpI7y7roKW8jyyoldpEcUqvQ"
    python3 ~/dolce_gusto_refresh.py
}

dg-ha-refresh() {
    echo "🏠 Déclenchement refresh HA..."
    curl -X POST "https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa/api/services/script/dg_save_and_refresh" \
      -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiI1YTg3MTUwYWVkOGM0YWY5OTRlMGNkYWZkYjIwOWVmYiIsImlhdCI6MTc3NzQ4OTAxOSwiZXhwIjoyMDkyODQ5MDE5fQ.D0QQ8r9AI2w9WZp8zV4gpI7y7roKW8jyyoldpEcUqvQ" \
      -H "Content-Type: application/json" \
      -d '{}'
    echo
    echo "✅ Commande envoyée"
}

dg-ha-sensor() {
    echo "🏠 État sensor Dolce Gusto..."
    curl -s "https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa/api/states/sensor.dolce_gusto_account" \
      -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiI1YTg3MTUwYWVkOGM0YWY5OTRlMGNkYWZkYjIwOWVmYiIsImlhdCI6MTc3NzQ4OTAxOSwiZXhwIjoyMDkyODQ5MDE5fQ.D0QQ8r9AI2w9WZp8zV4gpI7y7roKW8jyyoldpEcUqvQ" \
      | python3 -m json.tool 2>/dev/null || echo "❌ Sensor non trouvé ou erreur"
}

dg-cookies-age() {
    echo "🍪 Âge cookies Chrome Profile 2..."
    COOKIE_FILE="$HOME/Library/Application Support/Google/Chrome/Profile 2/Cookies"
    if [ -f "$COOKIE_FILE" ]; then
        AGE=$(($(date +%s) - $(stat -f %m "$COOKIE_FILE")))
        HOURS=$((AGE / 3600))
        MINUTES=$(((AGE % 3600) / 60))
        echo "   Modifié: il y a ${HOURS}h ${MINUTES}min"
        echo "   Taille: $(du -h "$COOKIE_FILE" | cut -f1)"
    else
        echo "❌ Fichier cookies absent"
    fi
}

dg-capsolver-balance() {
    if [ -z "$DG_CAPSOLVER_KEY" ]; then
        echo "⚠️  DG_CAPSOLVER_KEY non défini"
        return 1
    fi

    echo "💰 Solde CapSolver..."
    curl -s "https://api.capsolver.com/getBalance" \
      -H "Content-Type: application/json" \
      -d "{\"clientKey\":\"$DG_CAPSOLVER_KEY\"}" \
      | python3 -c "import sys, json; data=json.load(sys.stdin); print(f\"Solde: \${data.get('balance', 'N/A')}\")" 2>/dev/null
}

dg-clean-logs() {
    echo "🧹 Nettoyage logs anciens (>7 jours)..."
    find /tmp -name "dolce-gusto-*.log" -mtime +7 -delete 2>/dev/null
    find /tmp -name "dolce-gusto-*.state" -mtime +7 -delete 2>/dev/null
    echo "✅ Nettoyage terminé"
}

dg-watch-logs() {
    echo "👀 Surveillance logs en temps réel (Ctrl+C pour quitter)..."
    tail -f /tmp/dolce-gusto-refresh.out.log \
           /tmp/dolce-gusto-playwright.out.log \
           /tmp/dolce-gusto-heartbeat.out.log 2>/dev/null
}

dg-help() {
    cat << 'EOF'
╔═══════════════════════════════════════════════════════════════╗
║           DOLCE GUSTO — COMMANDES UTILES                     ║
╚═══════════════════════════════════════════════════════════════╝

📊 DIAGNOSTIC & VALIDATION
  dg-diag              Diagnostic complet système
  dg-validate          Validation post-audit (15 checks)
  dg-status            Status LaunchAgents

📋 LOGS
  dg-logs-refresh      Logs refresh (50 dernières lignes)
  dg-logs-playwright   Logs playwright (50 dernières lignes)
  dg-logs-heartbeat    Logs heartbeat (20 dernières lignes)
  dg-logs-all          Tous les logs
  dg-errors            Erreurs uniquement
  dg-watch-logs        Surveillance temps réel

🧪 TESTS
  dg-test-login        Test login Playwright (mode visible)
  dg-test-refresh      Test refresh cookies Chrome

🔄 GESTION
  dg-reload            Recharger LaunchAgents
  dg-clean-logs        Nettoyer logs anciens (>7j)

🏠 HOME ASSISTANT
  dg-ha-refresh        Déclencher refresh HA
  dg-ha-sensor         État sensor dolce_gusto_account

📈 MONITORING
  dg-cookies-age       Âge cookies Chrome
  dg-capsolver-balance Solde CapSolver API

📖 DOCUMENTATION
  cat ~/DOLCE_GUSTO_README.md      Architecture complète
  cat ~/dolce_gusto_cheatsheet.sh  Ce fichier

VARIABLES ENV REQUISES pour tests manuels:
  export DG_EMAIL="votre@email.fr"
  export DG_PASSWORD="votrepassword"
  export DG_CAPSOLVER_KEY="CAP-..."

EOF
}

# Afficher aide au chargement
if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
    # Script exécuté directement
    dg-help
else
    # Script sourcé
    echo "✅ Dolce Gusto cheatsheet chargé. Tapez 'dg-help' pour la liste des commandes."
fi
