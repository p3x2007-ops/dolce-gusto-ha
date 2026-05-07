# Dolce Gusto HA Integration

Integration Home Assistant pour Nescafe Dolce Gusto (dolce-gusto.fr).

## Installation

### Via HACS (recommande)

1. Ajouter ce depot comme depot custom dans HACS
2. Installer "Dolce Gusto"
3. Redemarrer Home Assistant
4. Aller dans **Parametres > Appareils et services > Ajouter une integration > Dolce Gusto**
5. Entrer votre email et mot de passe du compte dolce-gusto.fr

### Manuelle

Copier le dossier `custom_components/dolce_gusto/` dans votre `/config/custom_components/` puis redemarrer Home Assistant.

## Configuration

L'integration utilise un **config flow** — lors de l'ajout, vous serez invite a saisir :

| Champ | Description | Requis |
|-------|-------------|--------|
| Email | Adresse e-mail du compte dolce-gusto.fr | Oui |
| Mot de passe | Mot de passe du compte | Oui |
| Cle CapSolver | API key pour le reCAPTCHA v3 (login automatique) | Non |

## Entites creees

| Entite | Type | Description |
|--------|------|-------------|
| `sensor.dolce_gusto_account` | sensor | Etat connexion (connected/expired/degraded) |
| `sensor.dolce_gusto_loyalty_points` | sensor | Points fidelite PREMIO |
| `sensor.dolce_gusto_last_order` | sensor | Derniere commande |
| `sensor.dolce_gusto_beverages` | sensor | Statistiques boissons |
| `sensor.dolce_gusto_machine` | sensor | Infos machine (firmware, WiFi, modele) |
| `binary_sensor.dolce_gusto_connected` | binary_sensor | Machine connectee |
| `binary_sensor.dolce_gusto_descaling_needed` | binary_sensor | Detartrage necessaire |

## Architecture

```
Home Assistant (custom_components/dolce_gusto/)
  <- config_flow demande email/password
  <- webhook dolce_gusto_data_push recoit les donnees
  <- services: dolce_gusto.update_cookie, dolce_gusto.refresh

Mac (LaunchAgent toutes les 4h) : dolce_gusto_scrape_and_push.py
  -> Playwright + profil Chrome persistant -> scrape account/orders/machine/beverages
  -> Si session expiree -> dolce_gusto_playwright_login.py (CapSolver + patchright)
  -> Push data via webhook dolce_gusto_data_push
```

## Pourquoi un scraper externe ?

Le site dolce-gusto.fr est protege par :
- **Imperva** (WAF avec fingerprinting)
- **Akamai Bot Manager** (cookie `_abck`)
- **reCAPTCHA v3 Enterprise** (login)

Aucune librairie HTTP classique (requests, curl_cffi, httpx) ne passe. Seul un vrai navigateur Chrome en mode **non-headless** fonctionne. Le scraper tourne sur un Mac et pousse les donnees a HA via webhook.

## Prerequis

- macOS (pour le scraper + Keychain + LaunchAgents)
- Python 3.10+
- Google Chrome installe
- Compte [CapSolver](https://www.capsolver.com/) (environ 0.30 EUR/an)
- Home Assistant avec acces API (token longue duree)

## Installation du scraper (Mac)

```bash
git clone https://github.com/p3x2007-ops/dolce-gusto-ha.git
cd dolce-gusto-ha
bash install.sh
```

### Credentials (Keychain macOS)

```bash
bash dolce_gusto_setup_keychain.sh
```

### Variables d'environnement

```bash
cp .env.example .env
nano .env
```

### LaunchAgents

```bash
launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist
launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist
```

## Contraintes techniques

1. **`headless=False` obligatoire** : Imperva bloque Chrome headless
2. **Ne JAMAIS utiliser `ctx.add_init_script()`** : Bug patchright 1.59.1 qui casse la resolution DNS
3. **Laisser reCAPTCHA charger naturellement** : Ne pas bloquer les scripts Google

## Fichiers

| Fichier | Role |
|---------|------|
| `custom_components/dolce_gusto/` | Integration HA (config flow + sensors) |
| `dolce_gusto_scrape_and_push.py` | Script principal — scrape + push HA |
| `dolce_gusto_playwright_login.py` | Login automatique (CapSolver + Playwright) |
| `dolce_gusto_heartbeat.py` | Monitoring + re-login auto |
| `dolce_gusto_setup_keychain.sh` | Configuration credentials Keychain |
| `dolce_gusto_diagnostic.sh` | Diagnostic systeme complet |
| `install.sh` | Script d'installation |

## Licence

MIT
