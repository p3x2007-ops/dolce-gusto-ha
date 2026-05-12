-- Dolce Gusto Heartbeat intelligent v2
-- Raffraîchit l'onglet DG pour garder la session Magento chaude (PHPSESSID expire en 20 min).
-- Détecte si l'onglet a été redirigé vers la page login → notification locale + HA.
--
-- DEPRECATED: Le script playwright_login gère maintenant le login auto. Ce heartbeat
-- reste actif pour détecter les expirations et notifier l'utilisateur.
--
-- Ne fait rien si Chrome n'est pas lancé.

-- Config : URL du webhook HA (à créer dans HA : Paramètres → Automations & scenes → Blueprints → webhook "dg_session_expired")
-- Laisser vide pour désactiver la notif HA. URL mise à jour avec Nabu Casa.
property haWebhookUrl : "https://n1qgdclj9v74lvxzn2of1ux44beegmxj.ui.nabu.casa/api/webhook/dg_session_expired"

-- Stockage état : "ok" / "expired" — évite de notifier en boucle si déjà alerté
property stateFile : "/tmp/dolce-gusto-heartbeat.state"

on readState()
	try
		return do shell script "cat " & quoted form of stateFile & " 2>/dev/null"
	on error
		return ""
	end try
end readState

on writeState(newState)
	try
		do shell script "echo " & quoted form of newState & " > " & quoted form of stateFile
	end try
end writeState

on notifyUser(msg)
	-- Notification macOS (native)
	try
		display notification msg with title "☕ Dolce Gusto — Session expirée" sound name "Ping"
	end try
	-- Webhook HA (pour avoir la notif sur le téléphone si HA est configuré)
	if haWebhookUrl is not "" then
		try
			do shell script "curl -s -X POST " & quoted form of haWebhookUrl & " -H 'Content-Type: application/json' -d '{\"msg\":\"" & msg & "\"}' >/dev/null 2>&1 &"
		end try
	end if
end notifyUser

on run
	tell application "System Events"
		if not (exists process "Google Chrome") then return
	end tell

	tell application "Google Chrome"
		set dgTab to missing value
		set dgWin to missing value
		repeat with w in windows
			repeat with t in tabs of w
				if URL of t starts with "https://www.dolce-gusto.fr" then
					set dgTab to t
					set dgWin to w
					exit repeat
				end if
			end repeat
			if dgTab is not missing value then exit repeat
		end repeat

		-- Pas d'onglet DG : on en crée un (session warm up initial)
		if dgTab is missing value then
			if (count of windows) > 0 then
				tell window 1 to make new tab with properties {URL:"https://www.dolce-gusto.fr/customer/account/"}
			end if
			return
		end if

		-- Reload l'onglet existant
		tell dgTab to reload

		-- Attendre ~2 secondes que la page charge (reload est asynchrone)
		delay 2.5

		-- Vérifier l'URL réelle après reload/redirect
		set currentUrl to URL of dgTab

		set prevState to my readState()

		if currentUrl contains "customer/account/login" then
			-- Session expirée : page login affichée
			if prevState is not "expired" then
				my notifyUser("Reconnectez-vous dans Chrome (onglet dolce-gusto.fr) pour restaurer la synchro HA.")
				my writeState("expired")
			end if
		else if currentUrl contains "dolce-gusto.fr" then
			-- Session OK
			if prevState is "expired" then
				-- On vient de retrouver une session valide : notif de confirmation
				try
					display notification "Synchro HA restaurée ✓" with title "☕ Dolce Gusto"
				end try
			end if
			my writeState("ok")
		end if
	end tell
end run
