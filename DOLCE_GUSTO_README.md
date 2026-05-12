# Dolce Gusto — Intégration Home Assistant

**Version:** 3.0 (2026-05-04)  
**Statut:** Production avec login automatique via CapSolver

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                          DOLCE GUSTO MAC                         │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ LaunchAgent: com.user.dolce-gusto-heartbeat (20 min)    │   │
│  │ → dolce_gusto_heartbeat.applescript                     │   │
│  │   - Rafraîchit onglet Chrome                            │   │
│  │   - Détecte expiration session                          │   │
│  │   - Notifie via webhook HA                              │   │
│  └─────────────────────────────────────────────────────────┘   │
│                              ↓                                   │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ LaunchAgent: com.user.dolce-gusto-refresh (30 min)      │   │
│  │ → dolce_gusto_refresh.py [DEPRECATED]                   │   │
│  │   - Lit cookies Chrome Profile 2                        │   │
│  │   - Pousse vers HA via python_script                    │   │
│  └─────────────────────────────────────────────────────────┘   │
│                              ↓                                   │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ Login Auto: dolce_gusto_playwright_login.py             │   │
│  │ [NOUVELLE MÉTHODE — déclenché si session expirée]       │   │
│  │                                                          │   │
│  │ 1. CapSolver → Token reCAPTCHA v3 Enterprise (0.9)     │   │
│  │ 2. Patchright → Chrome réel + profil persistant        │   │
│  │ 3. Override grecaptcha.execute() → inject token        │   │
│  │ 4. Submit loginPost → extract cookies                   │   │
│  │ 5. Push vers HA (filtre cookies Imperva)               │   │
│  └─────────────────────────────────────────────────────────┘   │
│                              ↓                                   │
└──────────────────────────────┼───────────────────────────────────┘
                               ↓ HTTPS (Nabu Casa)
┌──────────────────────────────┴───────────────────────────────────┐
│                       HOME ASSISTANT                             │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  /config/python_scripts/save_dg_cookie.py                       │
│    └─> sensor.dg_session_data.attributes.session_cookie        │
│                              ↓                                   │
│  /config/packages/dolce_gusto.yaml                              │
│    - command_line sensor (scraper wrapper)                      │
│    - template sensors (parsing JSON)                            │
│    - automations (refresh, notifications)                       │
│    - scripts (dg_save_and_refresh)                              │
│                              ↓                                   │
│  /config/scripts/dolce_gusto_scraper.py                         │
│    - Scrape HTML (5 patterns fallback)                          │
│    - Parse orders, loyalty, machine, products                   │
│    - Output JSON → sensor.dolce_gusto_account                   │
│    - Dump debug: /config/scripts/.dg_orders_last.html          │
│                              ↓                                   │
│  /config/www/dolce-gusto-card.js (v2.0.3)                       │
│    - Custom Lovelace card (5 onglets)                           │
│    - Dashboard: aspirateur → Équipement connecté                │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

---

## 📁 Fichiers

### **Mac (~/)**

| Fichier | Rôle | Statut |
|---------|------|--------|
| `dolce_gusto_playwright_login.py` | Login auto CapSolver+Playwright | ✅ PRODUCTION |
| `dolce_gusto_refresh.py` | Lecture cookies Chrome Profile 2 | ⚠️ DEPRECATED |
| `dolce_gusto_heartbeat.applescript` | Heartbeat Chrome + détection expiration | ✅ PRODUCTION |
| `dolce_gusto_diagnostic.sh` | Diagnostic complet (logs, cookies, HA) | 🆕 NOUVEAU |
| `DOLCE_GUSTO_README.md` | Documentation architecture | 🆕 NOUVEAU |

### **LaunchAgents (~/Library/LaunchAgents/)**

| Fichier | Intervalle | Commande |
|---------|------------|----------|
| `com.user.dolce-gusto-refresh.plist` | 30 min | `python3 ~/dolce_gusto_refresh.py` |
| `com.user.dolce-gusto-heartbeat.plist` | 20 min | `osascript ~/dolce_gusto_heartbeat.applescript` |

### **Home Assistant (/config/)**

| Fichier | Rôle |
|---------|------|
| `packages/dolce_gusto.yaml` | Package complet (sensors, automations, scripts) |
| `scripts/dolce_gusto_scraper.py` | Scraper HTML multi-pattern |
| `scripts/dg_push.sh` | Wrapper venv Python 3.14 |
| `scripts/.dolce_gusto_ha_venv/` | Venv isolé (lxml, beautifulsoup4, requests) |
| `scripts/.dg_config.json` | Fallback cookie persistant |
| `scripts/.dg_orders_last.html` | Dump debug parser HTML |
| `python_scripts/save_dg_cookie.py` | Stocke cookie dans sensor |
| `www/dolce-gusto-card.js` | Custom card Lovelace (1144 lignes) |

### **Logs (/tmp/)**

| Fichier | Source |
|---------|--------|
| `/tmp/dolce-gusto-refresh.out.log` | LaunchAgent refresh |
| `/tmp/dolce-gusto-refresh.err.log` | Erreurs refresh |
| `/tmp/dolce-gusto-heartbeat.out.log` | LaunchAgent heartbeat |
| `/tmp/dolce-gusto-heartbeat.err.log` | Erreurs heartbeat |
| `/tmp/dolce-gusto-playwright.out.log` | Login Playwright |
| `/tmp/dolce-gusto-heartbeat.state` | État session (`ok`/`expired`) |
| `~/.dolce_gusto_refresh.log` | Historique refresh |

---

## 🔑 Entités Home Assistant

### **Sensors**

| Entity ID | State | Attributs |
|-----------|-------|-----------|
| `sensor.dolce_gusto_account` | `connected` / `degraded` / `unavailable` | `machine_info`, `orders`, `loyalty_points`, `beverage_history`, `beverage_stats`, `recommended_products`, `scraper_diag` |
| `sensor.dg_session_data` | (technique) | `session_cookie` (6500+ chars) — disparaît au reboot HA |

### **Input Text**

| Entity ID | Usage |
|-----------|-------|
| `input_text.dolce_gusto_email` | Email (255 chars max) |
| `input_text.dolce_gusto_password` | Password (255 chars max) |
| `input_text.dolce_gusto_cookie` | Cookie (255 chars max, **TRONQUÉ**, inutilisé) |

---

## 🔐 Sécurité & Protection

### **Triple protection site Dolce Gusto**

1. **Imperva Incapsula** (rackcdn.com/incap)
   - Génère `_abck` cookie dynamique
   - 403 si absent/périmé
   - Cookies filtrés avant push HA : `_abck`, `bm_*`, `ak_bmsc`, `AWSALB*`

2. **reCAPTCHA v3 Enterprise** (invisible)
   - Sitekey: `6LeLpHAoAAAAAJPhOpL_JvPOQLuIKhyaKcNfk7Nf`
   - Page action: `login`
   - Score requis: ≥0.7
   - Rejet: `400 ReCaptcha validation failed`

3. **Amasty InvisibleCaptcha** (Magento)
   - Wrapper JS qui injecte token dans form
   - Intercepte `grecaptcha.execute()`

### **CapSolver (résolution CAPTCHA)**

- **API Key:** `CAP-54E933885580A4D14D0FA61F248F65E4A4DAEBBB79E564571440F5EFF27009AF`
- **Task type:** `ReCaptchaV3EnterpriseTaskProxyLess`
- **Score obtenu:** ~0.9 (excellent)
- **Coût:** ~0.0008 $/login = ~0.30 $/an
- **Solde actuel:** 10 $ (2026-04-30)
- **Temps résolution:** 9-30 secondes

### **Lockdown protection**

- **Seuil:** 3 essais ratés → compte bloqué 1h
- **Détection:** Playwright vérifie "temporairement bloqué" avant submit
- **Stratégie:** Token CapSolver (score élevé) + Playwright (vrai Chrome = `_abck` valide)

---

## 🛠️ Corrections appliquées (2026-05-04)

### **Bugs corrigés**

1. ✅ **Token HA expiré** → Mis à jour Nabu Casa dans plist
2. ✅ **URL HA obsolète** → `http://homeassistant.local` → `https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa`
3. ✅ **`HA_URL_DEF` undefined** → Ajouté constante dans `dolce_gusto_refresh.py`
4. ✅ **Gestion erreurs HTTP** → Distinction `HTTPError` vs exceptions génériques
5. ✅ **Import fallback playwright** → Log si patchright absent
6. ✅ **Navigation errors** → Try/catch sur `page.goto()` + early return
7. ✅ **Form fill timeout** → Ajout timeout 10s sur selectors
8. ✅ **`document.head` null check** → Protection init script grecaptcha
9. ✅ **AppleScript optimisation** → Suppression variable redondante `f`

### **Optimisations**

- **Logging amélioré** → `type(e).__name__` pour distinguer exceptions
- **Mouse humanisation** → Non-bloquant si bounding box échoue
- **Deprecated warnings** → Marquage `dolce_gusto_refresh.py` comme legacy
- **Script diagnostic** → `dolce_gusto_diagnostic.sh` pour troubleshooting
- **Documentation** → Ce README complet

### **Code mort identifié**

- `dolce_gusto_refresh.py` → **Redondant** avec Playwright login (conservé en fallback)
- Cookie `input_text.dolce_gusto_cookie` → **Tronqué 255 chars**, inutilisé (sensor.dg_session_data est la source)

---

## 🚀 Utilisation

### **Test manuel**

```bash
# 1. Diagnostic complet
bash ~/dolce_gusto_diagnostic.sh

# 2. Test login Playwright (env vars requises)
export HA_URL="https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa"
export HA_TOKEN="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
export DG_EMAIL="votre@email.fr"
export DG_PASSWORD="votrepassword"
export DG_CAPSOLVER_KEY="CAP-54E933885580A4D14D0FA61F248F65E4A4DAEBBB79E564571440F5EFF27009AF"
export DG_HEADFUL=1  # Mode visible (debug)

python3 ~/dolce_gusto_playwright_login.py

# 3. Vérifier logs
tail -f /tmp/dolce-gusto-playwright.out.log

# 4. Tester refresh legacy (si Chrome ouvert + connecté)
python3 ~/dolce_gusto_refresh.py
```

### **Rechargement LaunchAgents**

```bash
# Unload
launchctl unload ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist
launchctl unload ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist

# Load
launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-refresh.plist
launchctl load ~/Library/LaunchAgents/com.user.dolce-gusto-heartbeat.plist

# Status
launchctl list | grep dolce
```

### **Déclenchement manuel HA**

```bash
# Via HA service
curl -X POST "https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa/api/services/script/dg_save_and_refresh" \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{}'
```

---

## 🔍 Troubleshooting

### **Erreur 401 Unauthorized**

- **Cause:** Token HA expiré
- **Fix:** Mettre à jour token dans `~/Library/LaunchAgents/com.user.dolce-gusto-*.plist`
- **Vérif:** `bash ~/dolce_gusto_diagnostic.sh` (section 9)

### **Erreur CapSolver timeout**

- **Cause:** Solde API insuffisant ou sitekey changé
- **Fix:** Vérifier solde sur [capsolver.com](https://capsolver.com)
- **Fallback:** Login manuel dans Chrome + refresh.py

### **Erreur "Account locked"**

- **Cause:** 3 essais login ratés (score captcha trop bas)
- **Durée:** 1 heure
- **Fix:** Attendre unlock automatique, **ne pas réessayer**

### **Cookies absents Chrome**

- **Cause:** Profil 2 pas connecté à dolce-gusto.fr
- **Fix:** Ouvrir Chrome → Profil 2 → Se connecter manuellement
- **Vérif:** `ls -lh ~/Library/Application\ Support/Google/Chrome/Profile\ 2/Cookies`

### **Playwright timeout**

- **Cause:** Site inaccessible ou détection bot
- **Debug:** `export DG_HEADFUL=1` → observer navigation
- **Logs:** `/tmp/dolce-gusto-playwright.out.log`

### **Session expirée (heartbeat)**

- **État:** `/tmp/dolce-gusto-heartbeat.state` = `expired`
- **Cause:** PHPSESSID Magento expiré (20 min inactivité)
- **Fix:** Automatique via heartbeat reload ou manual login

---

## 📊 Statistiques

- **Uptime LaunchAgents:** Continu depuis 2026-04-30
- **Fréquence refresh:** Toutes les 30 min
- **Fréquence heartbeat:** Toutes les 20 min
- **Coût CapSolver:** ~0,30 $/an (1 login/jour)
- **Taille profil Playwright:** 9,4 MB
- **Taille cookies Chrome:** 416 KB
- **Durée session Magento:** 20 min inactivité

---

## 🎯 Prochaines améliorations possibles

- [ ] Migration scraper vers API REST Magento (si endpoint accessible)
- [ ] Intégration sensor historique orders (graphiques tendances)
- [ ] Notification proactive solde CapSolver <5 $
- [ ] Détection automatique changement sitekey reCAPTCHA
- [ ] Dashboard mobile-friendly (custom card responsive)
- [ ] Backup automatique config vers GitHub

---

## 📝 Notes

- **Playwright profile persistant:** `~/.dolce_gusto_playwright_profile/`
- **Chrome real binary:** `channel="chrome"` (meilleur fingerprint)
- **Magento cookies:** `PHPSESSID` (session) + `cai_magento_token` (auth)
- **REST API Magento:** `/rest/V1/*` rejette même avec token valide (captcha différent)
- **Seule voie fonctionnelle:** Form HTML `/customer/account/loginPost/`

---

**Dernière mise à jour:** 2026-05-04 20:24  
**Auteur:** Claude Code + iMac  
**Version architecture:** 3.0
