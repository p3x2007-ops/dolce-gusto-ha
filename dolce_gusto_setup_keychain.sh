#!/bin/bash
# Dolce Gusto — Stockage des credentials dans le Keychain macOS
# Usage unique : bash ~/dolce_gusto_setup_keychain.sh
#
# Les credentials sont ensuite récupérés automatiquement par les scripts Python.

set -e

echo "=== Dolce Gusto — Configuration Keychain ==="
echo

read -rp "Email Dolce Gusto : " DG_EMAIL
read -rsp "Mot de passe Dolce Gusto : " DG_PASSWORD
echo

if [ -z "$DG_EMAIL" ] || [ -z "$DG_PASSWORD" ]; then
    echo "ERREUR : email et mot de passe requis."
    exit 1
fi

# Stocker dans le Keychain
security add-generic-password -U -s "dolce-gusto" -a "email" -w "$DG_EMAIL"
security add-generic-password -U -s "dolce-gusto" -a "password" -w "$DG_PASSWORD"
security add-generic-password -U -s "dolce-gusto" -a "capsolver_key" -w "CAP-54E933885580A4D14D0FA61F248F65E4A4DAEBBB79E564571440F5EFF27009AF"

echo
echo "✓ Credentials stockés dans le Keychain macOS."
echo "  Service : dolce-gusto"
echo "  Comptes : email, password, capsolver_key"
echo
echo "Vérification :"
echo "  Email : $(security find-generic-password -s dolce-gusto -a email -w)"
echo "  CapSolver : $(security find-generic-password -s dolce-gusto -a capsolver_key -w | head -c 10)..."
echo
echo "Les LaunchAgents vont maintenant utiliser ces credentials automatiquement."
