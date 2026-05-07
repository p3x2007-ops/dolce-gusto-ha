# Dolce Gusto HA Integration

Integration Home Assistant pour Nescafe Dolce Gusto (dolce-gusto.fr).

Scrape les donnees du compte DG via Playwright (vrai navigateur Chrome) depuis un Mac et pousse les informations a Home Assistant via webhook.

## Pourquoi Playwright ?

Le site dolce-gusto.fr est protege par :
- **Imperva** (WAF avec fingerprinting)
- **Akamai Bot Manager** (cookie `_abck`)
- **reCAPTCHA v3 Enterprise** (login)

Aucune librairie HTTP classique (requests, curl_cffi, httpx) ne passe. Seul un vrai navigateur Chrome en mode **non-headless** fonctionne.

## Donnees recuperees

| Donnee | Entite HA |
|--------|-----------|
| Etat connexion | `sensor.dolce_gusto_account_2` |
| Points fidelite PREMIO | `sensor.dolce_gusto_loyalty_points` |
| Derniere commande | `sensor.dolce_gusto_last_order` |
| Historique boissons | `sensor.dolce_gusto_beverages` |
| Info machine (firmware, WiFi) | `sensor.dolce_gusto_machine` |
| Machine connectee | `binary_sensor.dolce_gusto_connected` |
| Detartrage necessaire | `binary_sensor.dolce_gusto_descaling_needed` |

## Architecture

```
Mac (LaunchAgent toutes les 4h) : dolce_gusto_scrape_and_push.py
  -> Playwright + profil Chrome persistant -> scrape account/orders/machine/beverages
  -> Si session expiree -> dolce_gusto_playwright_login.py (CapSolver + patchright)
  -> Push data via webhook dolce_gusto_data_push

Mac (LaunchAgent toutes les 1h) : dolce_gusto_heartbeat.py
  -> Verifie sensor.dolce_gusto_account_2 via API HA
  -> Si degraded >30min -> tente re-login auto
  -> Notification HA si echec
```

## Prerequis

- macOS (pour le Keychain et LaunchAgents)
- Python 3.10+
- Google Chrome installe
- Compte [CapSolver](https://www.capsolver.com/) (environ 0.30 EUR/an)
- Home Assistant avec acces API (token longue duree)

## Installation

```bash
git clone https://github.com/YOUR_USER/dolce-gusto-ha.git
cd dolce-gusto-ha
bash install.sh
```

## Configuration

### 1. Credentials (Keychain macOS)

```bash
bash dolce_gusto_setup_keychain.sh
```

On vous demandera :
- Email du compte Dolce Gusto
- Mot de passe
- Cle API CapSolver

### 2. Variables d'environnement

Copier `.env.example` en `.env` et remplir :

```bash
cp .env.example .env
nano .env
```

### 3. LaunchAgents

Editer les plists dans `~/Library/LaunchAgents/` pour mettre vos chemins et tokens :

```bash
nano ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist
nano ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist
```

Puis charger :

```bash
launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist
launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist
```

## Usage

### Scrape manuel (dry run)

```bash
export HA_URL="https://your-instance.ui.nabu.casa"
export HA_TOKEN="your_token"
./dolce_gusto_scrape_and_push.py --dry
```

### Login manuel (mode visible)

```bash
export DG_HEADFUL=1
./dolce_gusto_playwright_login.py
```

### Diagnostic

```bash
bash dolce_gusto_diagnostic.sh
```

## Contraintes techniques importantes

1. **`headless=False` obligatoire** : Imperva bloque Chrome headless (HTTP 403)
2. **Ne JAMAIS utiliser `ctx.add_init_script()`** : Bug patchright 1.59.1 qui casse la resolution DNS
3. **Laisser reCAPTCHA charger naturellement** : Ne pas bloquer les scripts Google via `page.route()` — Akamai Bot Manager doit les voir

## Integration Home Assistant

Cote HA, vous avez besoin du custom component `dolce_gusto` qui expose :
- Service `dolce_gusto.update_cookie`
- Service `dolce_gusto.refresh`
- Webhook `dolce_gusto_data_push`

Le custom component (a installer dans `/config/custom_components/dolce_gusto/`) n'est pas inclus dans ce repo.

## Fichiers

| Fichier | Role |
|---------|------|
| `dolce_gusto_scrape_and_push.py` | Script principal — scrape + push HA |
| `dolce_gusto_playwright_login.py` | Login automatique (CapSolver + Playwright) |
| `dolce_gusto_heartbeat.py` | Monitoring + re-login auto |
| `dolce_gusto_setup_keychain.sh` | Configuration credentials Keychain |
| `dolce_gusto_diagnostic.sh` | Diagnostic systeme complet |
| `install.sh` | Script d'installation |
| `launchagents/` | Templates LaunchAgents macOS |

## Licence

MIT
