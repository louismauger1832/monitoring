# Contrat de l'API v2 du relais pour l'appli Monitoring (version 1, figé le 01/12/2026 par l'engineer)

Relais : `tension_servs/relais.py`, service `relais`, `http://100.64.0.10:8095` (production) ; essais :
`http://127.0.0.1:8496` avec un jeton de test. **Toutes** les routes exigent `Authorization: Bearer <jeton>` (même
contrôle que `/etat` : 401 `{"erreur": "..."}` sinon). `/etat` et `/action` (v1) ne changent pas.
Réponses JSON UTF-8 ; erreurs : `{"erreur": "texte en français"}` avec 400 / 401 / 403 / 404 / 409 / 500.
Heures : ISO local sans fuseau `"2026-12-01T11:31:44"`. Tailles en octets, mémoire en Mo, durées en secondes.

## J1 : `GET /v2/etat` (lecture seule ; cache serveur 3 s ; doit répondre en moins de 4 s)

```json
{
  "version": 1,
  "heure": "2026-12-01T11:31:44",
  "duree_mesure_ms": 850,
  "resume": {"niveau": "ok", "texte": "Tout fonctionne"},
  "sites": [
    {"id": "devis", "nom": "Serveur de devis", "adresse": "https://atelier.tailnet-exemple.ts.net",
     "local": {"code": 200, "ms": 12}, "https": {"code": 200, "ms": 140},
     "pastille": {"etat": "normal", "message": "", "depuis": "2026-11-26T17:06:10"},
     "services": ["devis", "devis-gardien"], "pilotable": true, "avertissement": "..."}
  ],
  "services": [
    {"nom": "devis", "portee": "utilisateur", "actif": "active", "demarrage": "enabled",
     "depuis": "2026-11-26T17:05:58", "memoire_mo": 61, "port": 8000, "relancable": true}
  ],
  "tailscale": {
    "appareils": [
      {"nom": "atelier", "ip": "100.64.0.10", "os": "linux", "en_ligne": true, "role": "serveur",
       "vu": null, "publie": ["https://atelier.tailnet-exemple.ts.net -> 8000", ":8443 -> 8097"]}
    ],
    "dns": "100.100.100.100", "dns_ok": true
  },
  "ssh": {"actif": "active", "port": 22, "ecoute": true, "sessions": 5},
  "systeme": {
    "nom": "atelier", "demarre_depuis_s": 612000, "charge": [0.56, 0.27, 0.16], "coeurs": 2,
    "ram_mo": {"utilise": 2578, "total": 7299}, "swap_mo": {"utilise": 420, "total": 11631},
    "disque_go": {"utilise": 42, "total": 226}, "temperature_c": 48.0, "conso_w": 9.8,
    "batterie": {"niveau": 96, "etat": "charge"}, "linger": true, "capot": "ignore"
  },
  "sauvegardes": [{"site": "devis", "taille_o": 2516582, "derniere": "2026-11-26T15:44:00"}],
  "actions_en_cours": {}
}
```
Règles : `services` contient les 10 services utilisateur de `etat.sh` + `tailscaled`, `smbd`, `ssh`, `nginx`,
`php8.4-fpm`, `mariadb`, `redis-server`, `nextcloud-cron.timer` (portee `"systeme"`, `relancable: false`) et
`batterie-releve.timer`. `relancable` est **toujours false pour `terminal`**. `resume.niveau` ∈ `ok | attention |
panne` (panne = un site sans réponse locale sans pastille modif/relance). Une mesure impossible = `null`, jamais
d'exception. Jamais de jeton, d'adresse e-mail complète ni de chemin de fichier secret dans la réponse.

## J2 (prévu, à figer au départ de J2)
- `POST /v2/action` `{"cible": "devis" | "<service>", "sens": "on" | "off" | "relancer"}` → 202 `{"ok": true, "id_action": "..."}` ;
  403 pour `terminal` et les services système ; 409 si une action est en cours sur la cible. Avant d'agir sur un
  site : `statut relance <site> "Monitoring"`, après vérification : `statut normal <site>`.
- `GET /v2/journal/<service>?n=200` → `{"service", "lignes": [...]}` ; liste blanche des journaux de `etat.sh` ;
  masque `Bearer …`, `token=…`, chaînes de 32+ caractères base64/hex.
- `GET /v2/batterie?h=24` → points et analyse de `linux/bin/batterie_historique.py` (mêmes champs que la fenêtre
  batterie.pyw) ; `GET /v2/conso?h=24`.

## Côté appli (config Windows)
`%APPDATA%\Monitoring\config.json` : `{"relais": "http://100.64.0.10:8095", "jeton": "...",
"cloud": "https://cloud.tailnet-exemple.ts.net", "utilisateur_cloud": "louis", "theme": "sombre"}` ; mot de passe
d'application Nextcloud dans `keyring` (service `Monitoring-cloud`). Rafraîchissement `/v2/etat` toutes les 5 s,
délai 8 s, affichage « hors ligne » propre si le relais ne répond pas.

---------------------------------------------------------------------------------------------------------------------
# Contrat VERSION 2 (figé le 01/12/2026 pour J2 par l'engineer)

Base : la proposition `jalons/J1/etat.md` § 5 (5.1 /v2/etat version 2, 5.2 POST /v2/action, 5.3 GET /v2/journal,
batterie / conso) est ADOPTÉE, avec les changements ci-dessous (ils l'emportent sur etat.md).

## Pastilles (statut.py) : nouveaux états
`ETATS = normal | modif | relance | gardien | eteint`.
- normal → vert ; modif et relance (Claude) → **orange** tous les deux ; gardien → **violet** (un gardien agit :
  ordre de Monitoring ou relance automatique d'une panne) ; eteint → **gris** (« Éteint par Louis », après un Off
  depuis Monitoring) ; rouge = calculé par la page (serveur muet sans annonce) ; appareil sans réseau → **icône
  Tailscale** (calculé par la page). Commande : `statut gardien|eteint SITE "texte"` en plus des anciennes.
- Le gardien (pas le relais) écrit gardien / eteint / normal. Il ne touche jamais une pastille modif / relance
  (Claude) : il agit quand même si l'ordre vient de Louis, et remet modif/relance d'avant à la fin.
- Tant que les 3 sites n'affichent pas les nouveaux états (chantier « pastilles » après J2), ne rien mettre en service
  qui écrit gardien / eteint dans le vrai statut.json.

## Ordres : relais → gardien (le relais n'exécute plus rien lui-même pour v2)
- `POST /v2/action` valide (codes de etat.md 5.2), puis écrit un ordre `~/Projet/statut/ordres/<id_action>.json`
  `{"id_action","cible","sens","demande_le","source":"monitoring","client"}` (écriture atomique) et répond 202.
- Chaque cible a un gardien qui lit `ordres/` (toutes les 1 s au plus, coût négligeable), prend l'ordre (renommage
  atomique `.pris`), exécute, écrit `ordres/<id_action>.resultat.json` `{"ok","message","debut","fin","duree_s"}`.
  Ordre non pris en 15 s → le relais le marque `ok:false` « aucun gardien n'a pris l'ordre ».
- Gardiens : le gardien commun `~/Projet/statut/gardien/gardien.py`, une instance par cible : `orbit`, `famille`
  (unités existantes orbit-gardien / famille-gardien), `cloud` (nouvelle unité cloud-gardien : santé
  http://127.0.0.1:8090/status.php, service piloté tailscale-cloud), `devis` (nouvelle unité devis-ordres : mode
  « ordres seulement », la surveillance reste à devis-gardien, code du devis NON touché en J2), et les services de
  Q3 (« Relancer » seul) pris par l'instance du site auquel ils appartiennent (devis-gardien → devis,
  tailscale-orbit → orbit, tailscale-famille → famille, tailscale-cloud et cloud-ensemble → cloud).
- Relance automatique d'une panne par un gardien (règle 4 de gardien/NOTES.md) : pastille gardien (violet) pendant
  la relance, puis normal si le site revient.
- `actions_en_cours` / `dernieres_actions` de /v2/etat sont lus depuis `ordres/` (même forme que etat.md 5.1).
- Essais : `--essai` + `RELAIS_ACTIONS_ESSAI=simulees` → l'ordre est écrit dans un dossier d'essai
  (`RELAIS_ORDRES_ESSAI`) ; un gardien d'essai (faux site, faux systemctl, faux statut.json, comme
  ~/essais/gardien_sites/essais.py) le traite.

## Appli (B)
Boutons On / Off / Relancer avec confirmation (texte d'avertissement de sites[].avertissement), suivi de l'ordre
(en attente → pris par le gardien → fini), couleurs des pastilles selon les 5 états + icône Tailscale, journaux
(page par service, filtre, auto-défilement, masquage déjà fait côté relais), page Batterie complète (courbe, repères,
phases, pente, suite, prévision, comme batterie.pyw) et conso. Réserves J1 2-4.

---------------------------------------------------------------------------------------------------------------------
# v0.7 (J8, lot 1, 03/12/2026) : routes en lecture ajoutées (jeton exigé comme partout ; 401 sinon)

Déjà en J7 (non décrite plus haut) : `GET /v2/incidents?jours=7` (1-90, sinon 400) → `{"jours", "heure", "sites":
[{"id", "nom", "surveille_depuis", "minutes_observees", "minutes_hors_ligne", "disponibilite", "nb", "incidents":
[{"debut", "fin", "duree_min", "action", "cause"}]}]}` (tension_servs/monitoring_incidents.py).

## `GET /v2/historique?jours=7` (1 à 90, sinon 400 `{"erreur"}` ; cache 10 s) — monitoring_historique.py
```json
{"jours": 7, "heure": "2026-12-03T20:44:47", "nb": 11, "compte": {"louis": 3, "claude": 3, "gardien": 5},
 "evenements": [{"quand": "2026-12-03T18:44:37", "qui": "louis", "site": "site", "cible": "site",
                 "quoi": "Éteindre Site familial", "resultat": "ok", "detail": "Éteint (jusqu'au prochain démarrage du PC)",
                 "duree_s": 1, "source": "ordres"}]}
```
`qui` ∈ `louis | claude | gardien` ; `site` ∈ `devis | site | orbit | cloud | null` ; `resultat` ∈ `ok | echec |
en_cours | info` ; `source` ∈ `ordres | gardien | statut`. Du plus récent au plus ancien, 300 au plus (`nb` = total).
Sources lues SANS RIEN ÉCRIRE : ordres de Monitoring (`statut/ordres/`, client « …essai… » / « engineer… » = Claude),
`gardien.log` des 4 sites (relances automatiques, pannes vues, gardien démarré / arrêté, « relance demandée (…) » du
devis = mise en service par Claude ; lignes « ordre … » ignorées : déjà dans les ordres), pastilles modif / relance de
Claude encore posées (`statut.json`), et `statut/historique.jsonl` s'il existe un jour. Jamais d'adresse IP, de chemin ni
de secret (`detail` coupé à 160 caractères et masqué comme les journaux). Essai : `RELAIS_HISTORIQUE_ESSAI=<racine>`.

## `GET /v2/sauvegardes` (cache 60 s ; ls / stat seulement, aucune archive ouverte) — monitoring_sauvegardes.py
```json
{"heure": "...", "resume": {"niveau": "ok", "texte": "Sauvegardes à jour"},
 "elements": [{"id": "devis", "nom": "Serveur de devis", "derniere": "2026-11-26T15:44:33",
               "age_h": 173.0, "controle": "2026-12-03T20:19:04", "taille_o": 2494464, "nb": 1, "max_h": 2, "etat": "ok",
               "detail": "contrôlée il y a 25 min ; archive refaite à chaque modification"}],
 "disque_externe": {"present": false, "detail": "aucun disque externe : les copies sont sur le même SSD que le système"}}
```
`etat` ∈ `ok | vieille | absente | erreur | desactivee | inconnue`. Éléments : devis (vieille si le fil de sauvegarde
n'a pas réussi depuis 2 h, erreur si son dernier passage a échoué : le texte de l'erreur ne sort pas), site familial
(vieille au-delà de 50 h), Orbit (N-1 et N-2, vieille au-delà de 14 j), Nextcloud (minuteur système désactivé = voulu :
`desactivee`, jamais d'alerte). `resume.niveau` = `attention` si un élément est vieille / absente / erreur.
Essai : `RELAIS_SAUVEGARDES_ESSAI=<racine>` (sans l'élément Nextcloud).
Aucun chemin ni point de montage dans la réponse (J8 correcteur, 04/12/2026 : champ `dossier` retiré ; `disque_externe.detail` = « N disque(s) externe(s) branché(s) ») : aucun « / » dans les champs texte.

## `GET /v2/vitesse?ko=N` (test de vitesse)
`ko=0` → 200 `{"ok": true, "heure"}` (aller-retour) ; `ko=1..8192` → 200 `application/octet-stream`, N × 1024 octets
nuls (débit), `Cache-Control: no-store` ; hors bornes → 400 ; un seul téléchargement à la fois → 409 sinon. Rien n'est
lu sur le disque. Côté appli : 5 allers-retours (min / moyenne / max), puis 256 Ko et 4 Mo si le premier a pris < 1 s.

## Appli (lot 1)
Alertes (zone_notif.Alertes) : disque ≥ 90 % (réarmée sous 85 %), température ≥ 80 °C 3 mesures de suite (sous 72 °C),
RAM ≥ 90 % 3 mesures de suite (sous 85 %), sauvegarde vieille / absente / en échec (relue toutes les 10 min) ; réglages
`alertes_ressources` et `alertes_sauvegardes` du config.json (vrais par défaut, posés par la page Paramètres).
Page « Historique » ; carte « Sauvegardes » (page Serveur, remplace l'ancienne dès que la route répond) ; carte « Test
de vitesse » (page Tailscale, 30 derniers tests gardés dans `%APPDATA%\Monitoring\vitesse.json`).

## v0.8 · J9 lot C : présence des appareils (champ ajouté à `GET /v2/etat`, pas de nouvelle route)
`tailscale.appareils[].presence` (monitoring_presence.py ; un fil du relais relève le tailscaled système toutes les
60 s, historique de 30 jours dans `tension_servs/donnees/presence.json`, noms courts seulement) :
`{"suivi": bool|null, "depuis": ISO|null, "approx": bool, "vu_en_ligne": ISO|null, "passages_7j": int,
"suivi_depuis": ISO|null}`. `depuis` = début de l'état actuel (null si le suivi n'est pas d'accord avec `en_ligne`) ;
`approx` = changement survenu pendant un arrêt du relais ou premier relevé (« au moins depuis ») ; `vu_en_ligne` =
dernier relevé où l'appareil était en ligne (null s'il l'est). Champ absent (relais d'avant v0.8) : l'appli affiche
comme avant. Essai : `RELAIS_PRESENCE_ESSAI=<fichier>` ; `--essai` sans la variable : en mémoire seulement.
Rapport de la semaine (appli seulement, app/rapport.py) : lit /v2/incidents?jours=7, /v2/historique?jours=7,
/v2/sauvegardes, /v2/batterie?h=168, /v2/etat et, s'ils existent, /v2/majsys et /v2/disque (404 → « — »).

## v0.8 · J9 lot B : `GET /v2/processus` et `GET /v2/reseau?h=` (jeton exigé ; 401 sinon) — monitoring_processus.py / monitoring_reseau.py
`/v2/processus` (cache 4 s ; lecture de /proc, aucune commande ; 1re lecture : 2 relevés à 0,5 s) →
`{"heure", "intervalle_s", "coeurs_logiques", "nb_processus", "cpu_total_pct", "ram_total_mo", "ram_utilisee_mo",
"cpu": [5 au plus], "ram": [5]}`, lignes `{"nom", "service", "utilisateur", "nb", "cpu_pct", "ram_mo", "ram_pct"}`.
Regroupées par (programme, service, utilisateur) ; `nom` = /proc/<pid>/comm (JAMAIS la ligne de commande) ;
`service` = unité systemd du cgroup (« orbit », « nginx »), « noyau » pour un fil du noyau, null hors unité ;
`cpu_pct` = part de toute la machine (100 = tous les cœurs pleins).
`/v2/reseau?h=6` (1 à 24, sinon 400 ; cache 2 s) → `{"heure", "h", "pas_s": 60, "depuis", "actuel": {"rx_os", "tx_os",
"sur_s"}, "interfaces": [{"nom", "type": physique|tailscale|autre, "rx_os", "tx_os", "jour_rx_o", "jour_tx_o"}],
"points": [{"t", "rx_os", "tx_os", "ts_rx_os", "ts_tx_os"}] (360 au plus), "jour", "sept_jours", "trente_jours":
{"rx_o", "tx_o"}, "jours": [{"jour", "rx_o", "tx_o", "ts_rx_o", "ts_tx_o"}] (30 au plus)}`. rx = reçu, tx = envoyé,
octets (/s). Totaux = interfaces physiques (Tailscale y passe déjà, chiffré) ; ts_* = tailscale0 seul ; lo exclu ; aucune IP.
Compteur de fond lancé par relais.py au démarrage : 1 lecture de /proc/net/dev par minute (courbe 24 h en mémoire,
repart à zéro à la relance) ; volumes par jour dans `tension_servs/donnees/reseau_jours.json` (30 j, écrit toutes les
10 min et au changement de jour). Essai : `RELAIS_RESEAU_ESSAI=<fichier>` ; `--essai` sans la variable : en mémoire.
Appli : cartes « Gourmands du moment » et « Réseau du serveur » (page Serveur, app/ressources.py), lues seulement
quand la page est affichée (processus 5 s, réseau 15 s ; 1 h / 6 h / 24 h).

## v0.8 · J9 lot A : `GET /v2/securite`, `GET /v2/majsys`, `GET /v2/disque` (jeton exigé ; 401 sinon) — monitoring_systeme.py
Lecture seule. Le journal de ssh et la santé SMART demandent root : relevé root `monitoring-releve-root.timer` (toutes
les 10 min, installé par Louis : `sudo bash ~/Projet/linux/installer_monitoring_root.sh`) qui écrit
`/var/lib/monitoring/ssh.json` et `disque.json` (644, agrégats seulement). Sans lui : `installe: false`, résumé
`{"niveau": "inconnu", "texte": "Relevé root non installé"}` (jamais 500). Tous ont `heure`, `resume {niveau
ok|attention|panne|inconnu, texte}`, `erreur` (texte ou null).
- `/v2/securite` (cache 30 s) : `installe, a_jour` (relevé de moins de 35 min), `genere, age_min, jours` (7),
  `serie {en_cours, refus_1h, adresses_refus_1h, seuil}` (série = au moins 10 refus dans l'heure), `total {reussies,
  refusees}`, `recent {refus_1h, refus_24h, reussies_24h}`, `par_jour` (7 × `{jour, reussies, refusees}`),
  `par_heure` (24 × `{heure "AAAA-MM-JJTHH:00", reussies, refusees}`, heures vides comprises), `utilisateurs`
  (`{utilisateur, reussies, refusees}` ; nom inexistant tenté → « inexistant »), `adresses` (`{ip, genre
  tailscale|local|internet|inconnu, reussies, refusees, derniere}` ; ip masquée « a.b.x.x » sauf Tailscale),
  `dernieres_reussies` (10 × `{quand, utilisateur, ip, genre, methode clé|mot de passe|…}`), `ssh {actif, ecoute}`.
  Une connexion = un processus sshd (plusieurs « Failed » d'une même connexion = 1 refus).
  **J9 suite (Tailscale SSH, relevé v2)** : Tailscale SSH est actif (« RunSSH ») : les connexions de la tailnet vers
  100.x:22 sont prises et journalisées par tailscaled, pas par sshd. Le relevé lit aussi `SYSLOG_IDENTIFIER=tailscaled`
  (MESSAGE seul, `--grep`). Réussie = ligne « audit: SSH login » ; refus = ligne ssh-conn / ssh-session contenant
  denied / rejected / not allowed / failed, 1 par connexion ssh-conn sans audit (format réel des refus NON observé).
  Champs ajoutés : `dernieres_reussies[]` + `source` (« tailscale » | « openssh » ; absent = relevé v1), `appareil`
  (nom court Tailscale, 1er élément de node= ; null pour OpenSSH), `duree_s` (audit → « Session complete », sinon
  null) ; méthode « tailscale » ; `adresses[]` + `appareil` ; `par_source {openssh, tailscale: {reussies, refusees,
  reussies_24h, refus_24h}}` (null si relevé v1). Le compte Tailscale (e-mail, ts_user) n'est JAMAIS recopié.
- `/v2/majsys` (cache 60 s ; `apt list --upgradable` relu au plus 1 fois / h) : `verifie, listes` (dernier apt update),
  `listes_age_h, nb, nb_securite, securite_plus_vieille_j` (depuis que le relais a vu la mise à jour ;
  `donnees/majsys_vus.json`), `seuil_securite_j` (7), `paquets` (`{nom, version, depuis, origines, securite, vu_le}`,
  sécurité d'abord ; sécurité = origine en « -security »), `redemarrage {requis, paquets}`, `derniere_maj`
  (history.log). `attention` si sécurité en attente ≥ 7 j ou redémarrage demandé.
- `/v2/disque` (cache 30 s) : `installe, a_jour, genere, age_min, seuils {usure_alerte_pct 80, usure_attention_pct
  60}`, `disques` (`{nom, type, modele, capacite_o, etat_global ok|echec|inconnu, usure_pct, temperature_c,
  temperatures_c, erreurs_media, heures, arrets_brutaux, reserve_pct, reserve_seuil_pct, ecrit_to,
  avertissement_critique, niveau, raisons}` ; pas de numéro de série). `panne` : état global en échec, usure ≥ 80 %,
  erreurs média > 0, avertissement critique.
Essai : `RELAIS_SYSTEME_ESSAI=<dossier>` (à la place de /var/lib/monitoring), `RELAIS_MAJSYS_ESSAI=<dossier>`
(`apt_upgradable.txt`, `history.log`, `reboot-required(.pkgs)`, `vus.json`) ; banc : `tests_serveur/banc_v08_lotA.py`.
Appli : page « Système » (onglet après « Serveur et ssh », app/systeme.py), relue toutes les 10 min (60 s si visible) ;
alertes série de refus ssh / sécurité en attente ≥ 7 j / disque (usure ≥ 80 %, erreurs média, état SMART en échec),
cases `alerte_ssh`, `alerte_majsys`, `alerte_disque_sante` (Paramètres › Alertes, cochées). Faux relais :
`faux_relais/faux_systeme_v08.py`, `POST /_systeme/ok|alerte|non_installe`.

## v0.9 · J10 lot D : `GET /v2/latence?h=` et `GET /v2/certificats` (jeton exigé ; 401 sinon) — monitoring_latence.py / monitoring_certificats.py
`/v2/latence?h=24` (1 à 168, sinon 400 ; cache 5 s) → `{"heure", "h", "pas_s", "depuis", "garde_j": 7, "sites":
[{"id", "nom", "local": {"derniere_ms", "moyenne_ms", "max_ms", "p95_ms"}, "https": {idem}, "nb",
"sans_reponse_local", "sans_reponse_https", "points": [{"t", "local", "https"}]}]}` ; ms entiers ou null (pas de
réponse, ou code null côté /v2/etat) ; points = moyennes par tranches de `pas_s` (240 s pour 24 h, 1800 s pour 7 j ;
361 au plus), `t` = début de la tranche. Sources : les mesures de `/v2/etat` (sites[].local / https, une même mesure
en cache comptée une fois), sinon relevé de secours du relais (mêmes requêtes que /v2/etat, au plus 1 toutes les 5 min,
seulement si aucune mesure depuis 5 min). Stockage : paquets de 2 min (24 h) puis 15 min (jusqu'à 7 j) dans
`tension_servs/donnees/latence.json` (~60 Ko, écrit toutes les 10 min, atomique). Essai : `RELAIS_LATENCE_ESSAI=<fichier>`,
sinon en mémoire.
`/v2/certificats` (cache 6 h ; 4 poignées de main TLS vers l'IP Tailscale de chaque appareil, SNI = nom du site, comme
`curl --resolve` ; aucune requête HTTP) → `{"heure", "verifie", "cache_s": 21600, "seuils_j": {"attention": 14,
"panne": 3}, "resume": {"niveau", "texte"}, "sites": [{"id", "nom", "domaine", "expire_le", "jours_restants",
"emetteur", "valide" (true / false = refusé / null = illisible), "niveau" ok|attention|panne|inconnu, "erreur"}]}`.
`jours_restants` recalculé à chaque réponse. panne : < 3 j, expiré ou refusé ; attention : < 14 j ; inconnu : pas de
réponse TLS.
Appli : dans chaque carte de la page Sites (app/latence.py, BlocLatence) mini-courbe 24 h / 7 j (HTTPS bleu, local
vert, marques rouges = sans réponse ; une carte change la période de toutes), résumé « HTTPS moy. · max · local »,
ligne « Certificat valable jusqu'au … (N j) » orange < 14 j, rouge < 3 j / refusé. `/v2/latence` lu seulement page
Sites affichée (2 min) ; `/v2/certificats` toutes les heures (4 s après la création des cartes) → alerte
(`zone_notif.Alertes.certificats`, case `alerte_certificat`, cochée). Faux relais : `faux_relais/faux_latence.py`,
`POST /_certificats/ok|alerte`.

## v0.9 · J10 lot E : `POST /v2/rapide` et `GET / POST /v2/programmation` (jeton exigé ; 401 sinon) — monitoring_rapides.py / monitoring_programmation.py
Corps POST : 1000 octets au plus (400 sinon). LISTE BLANCHE EN DUR côté relais : aucune commande, aucun service, aucun
texte libre ne vient de l'appli ; terminal et relais impossibles par construction.
- `POST /v2/rapide {"action": "sites_vert"|"relancer_gardiens"|"mesurer"}` (toute autre clé ou valeur : 400).
  `sites_vert` : `statut.ecrire("tous", "normal", par="monitoring")` (= `statut normal tous`) ; `relancer_gardiens` :
  `systemctl --user restart` de devis-ordres, orbit-gardien, famille-gardien, cloud-gardien, devis-gardien puis
  `is-active`. Les deux → **202** `{"ok", "id_action", "action", "cible": "pastilles"|"gardiens", "sens": "vert"|
  "relancer", "duree_max_s"}`, exécutés par le relais dans un fil ; trace `<id>.pris` + `<id>.resultat.json` dans le
  dossier des ordres (donc dans `actions_en_cours` / `dernieres_actions` de `/v2/etat` et dans `/v2/historique` :
  « Tous les sites en vert », « Relancer les gardiens », qui = louis). **409** si un ordre est en cours (n'importe
  quelle cible). `mesurer` → **200** `{"ok", "action", "vides": [...], "heure"}` (caches en mémoire du relais vidés,
  rien d'exécuté ni d'écrit) ; **409** si moins de 10 s depuis la précédente. « Vider le cache d'aperçu » : appli seule
  (cache %APPDATA%\Monitoring\cache_apercu), aucune route.
- `GET /v2/programmation` → `{"heure", "max": 20, "retard_max_s": 300, "taches": [{"id": "p-xxxxxxxx", "cible":
  devis|site|orbit|cloud, "nom", "sens": on|off|relancer, "heure": "HH:MM", "repetition": une_fois|chaque_jour,
  "date": "AAAA-MM-JJ"|null, "actif", "cree_le", "prochaine": ISO|null, "derniere": null|{"prevue", "quand",
  "id_action", "ok": bool|null, "message", "resultat": ok|echec|en_cours|sautee|manquee}}]}`.
- `POST /v2/programmation` : `{"op": "ajouter", "cible", "sens", "heure", "repetition", "date"?}` (date obligatoire
  pour une_fois, future, ≤ 366 j ; interdite pour chaque_jour) | `{"op": "supprimer", "id"}` | `{"op": "activer",
  "id", "actif": bool}` ; champ en trop → 400 → **200** liste à jour + `"ok": true` (+ `"id"` après ajouter) ;
  400 champ refusé ; 404 id inconnu ; 409 20 tâches ou doublon.
- Exécution : fil du relais toutes les 20 s ; échéance passée depuis moins de 5 min → ordre normal déposé
  (`monitoring_actions.deposer(…, client "programmé", source "programmation")`) que le gardien du site exécute ;
  plus tard → « manquée » (jamais en retard) ; cible occupée → « sautée » ; échéance antérieure à la création :
  ignorée ; une_fois : désactivée après. Fichier `tension_servs/donnees/programmation.json` (atomique, revalidé à la
  lecture). Historique : `qui` = **"programme"** (nouvelle valeur ; `compte.programme`).
Essai : `RELAIS_PROGRAMMATION_ESSAI=<fichier>` (sinon mémoire) ; actions réelles seulement avec
`RELAIS_ACTIONS_ESSAI=simulees` + `RELAIS_ORDRES_ESSAI`, `sites_vert` seulement avec `RELAIS_STATUT_ESSAI` (jamais le
vrai), `relancer_gardiens` seulement avec `RELAIS_SYSTEMCTL_ESSAI=<faux systemctl>` (sinon 403). Banc :
`~/essais/monitoring_J10_lotE/` (lancer.sh / arreter.sh, port 8497). Appli : page Admin, segment « Actions »
(app/actions_rapides.py) ; faux relais `faux_relais/faux_actions_v09.py`, `POST /_programmation/vide|exemples`.

## v0.9 · J10 lot F : `GET /v2/supervision` (jeton exigé ; 401 sinon) — monitoring_supervision.py
Décision de Louis (04/12/2026) : « le relais est le sup hiérarchique au gardien et peut donner l'ordre de les relancer
sans moi et sans claude uniquement si c'est justifié ». Un fil du relais relève toutes les 60 s les 5 unités EN DUR
(`devis-ordres, orbit-gardien, famille-gardien, cloud-gardien, devis-gardien`) : `systemctl --user show` + battement
(`gardien_etat.json` : `dernier_passage`, `intervalle` ; devis-ordres / devis-gardien n'en écrivent pas : systemd seul).
Relance justifiée = `failed`, ou `inactive` alors qu'`enabled`, ou figé (actif, battement > 5 × intervalle, unité active
depuis plus que ce seuil), CONFIRMÉ sur 2 relevés consécutifs (figé : battement inchangé). Jamais : non enabled,
pastille grise / orange de Claude / violette, un ordre en cours (quel qu'il soit), service du site arrêté, arrêt
demandé (`arret: "demande"` depuis le démarrage du PC), relevé ambigu. Garde-fous : 1 relance / 15 min et 3 / h par
gardien, 60 s mini entre deux relances de gardiens (partagé avec `relancer_gardiens`), suspension après 3 échecs dans
l'heure jusqu'au retour à la normale. Trace : `<id>.pris` {`cible`: unité, `sens`: relancer, `source`: "supervision",
`client`: "relais", `action`: "relance_auto", `raison`} + `<id>.resultat.json` → `/v2/etat`, `/v2/historique`
(`qui`: **"relais"**, `quoi` « Relance automatique : <unité> », `compte.relais`).
```
{"active": bool, "mode": "supervision"|"observation"|"arretee", "raison", "heure", "dernier_releve", "periode_s",
 "regles": {"releves_pour_confirmer": 2, "seuil_fige_n": 5, "entre_relances_min": 15, "max_par_heure": 3,
            "echecs_avant_suspension": 3}, "relances_24h",
 "gardiens": [{"unite", "nom", "site", "etat": ok|arrete|fige|ignore|attente|suspendu|inconnu, "detail", "systemd",
               "sous_etat", "enabled", "actif_depuis_s", "battement": {"disponible", "dernier", "age_s", "periode_s",
               "seuil_s"}, "suspect", "suspendu", "alerte"|null, "relances_heure", "echecs_heure",
               "prochaine_possible"|null, "relances": [{"id_action", "quand", "raison", "ok"|null, "message"}] (5, 24 h)}]}
```
Corrections du relecteur J10 (même lot) : `POST /v2/action` → **409** « Relance des gardiens en cours » pendant une
trace `gardiens`, `pastilles` ou une relance auto (et la programmation est « sautée ») ; `POST /v2/rapide
relancer_gardiens` → **409** si une relance de gardien (manuelle ou auto) date de moins de 60 s ; `sites_vert` ne touche
plus une pastille grise ; `/v2/certificats` : `cache_s` = 600 quand aucun site n'est « ok ».
Essai : jamais démarrée sans `RELAIS_SYSTEMCTL_ESSAI` (`mode` « arretee ») ; `RELAIS_SUPERVISION_ESSAI=<fausse racine>`,
`RELAIS_SUPERVISION_PERIODE_ESSAI=<s>` ; sans dossier d'ordres simulé : « observation ». Banc
`~/essais/monitoring_J10_lotF/` (port 8497). Appli : bloc « Supervision des gardiens » sous les actions rapides
(app/supervision.py), case `alerte_supervision` ; faux relais `faux_relais/faux_supervision.py`,
`POST /_supervision/normal|relance|suspendu|ancien`.

## v0.9.2 · J10 lot K : `GET /v2/agents` « agents » (jeton exigé ; 401 sinon) — monitoring_agents.py

Agents Claude au travail sur le serveur (onglet « Monitoring » de l'appli, vue en toile). Lecture seule, cache 5 s,
**toujours 200** : si les journaux sont introuvables ou illisibles, `{"disponible": false, "message": "journaux
d'agents introuvables", …listes vides}` (jamais 500). Source : fin des journaux JSONL de Claude Code
(`~/.claude/projects/<projet>/<session>.jsonl` et `<session>/subagents/agent-<id>.jsonl|.meta.json`), sessions et
agents actifs dans les 48 h, 60 agents au plus (« en cours » d'abord, puis les plus récents).
```
{"disponible": bool, "message": str, "heure": "AAAA-MM-JJTHH:MM:SS", "fenetre_h": 48,
 "sessions": [{"id" (8 car.), "projet", "debut", "derniere_activite", "active" (activité < 10 min), "nb_agents"}],
 "agents": [{"id" (8 car.), "session", "parent" (session ou agent lanceur), "description" (≤ 80 car.),
             "type", "etat": "en_cours"|"attente"|"fini"|"echec"|"limite", "debut", "fin"|null, "duree_s"|null,
             "nb_actions"|null, "actions_approx" (true = « au moins »), "arriere_plan",
             "actions": [{"outil", "texte", "quand"}] (8 dernières, la plus récente d'abord), "rapport"|null,
             "lot": "J10 lot K"|"J10"|null, "messages": [{"de", "resume"|null, "quand"}] (10 derniers)}],
 "liens": [{"de", "vers", "genre": "lancement"|"message", "resume"|null, "quand"}],
 "lots": [{"id": "J10 lot K", "jalon", "nom", "etat"}] (lots cités par un agent ou « en cours »),
 "jalons": [{"id": "J10", "nom", "etat"}]}
```
États : notification de fin `completed` → fini ; `failed` avec limite atteinte (rate_limit) → limite ; `failed` /
`stopped` → echec ; activité du journal après la notification → de nouveau en_cours ; sans notification : rapport
rendu → fini, activité < 10 min → en_cours, sinon attente. Actions : `Bash` → son champ description (sinon
« commande ») ; `Read` / `Edit` / `Write` → « Lit / Modifie / Écrit <nom de fichier sans chemin> » ; jamais de
contenu, de commande ni d'argument. Filtre défensif sur TOUTES les valeurs : supprimée si elle contient token, jeton,
password, mot de passe, @, Bearer, secret, une suite hexadécimale ≥ 24 caractères ou un nom de fichier de secrets
(description → « (description masquée) », résumé → null, fichier → « Lit un fichier »).
Essai : `RELAIS_AGENTS_ESSAI=<fausse racine ~/.claude/projects>` (sans elle : réponse vide « essai sans
RELAIS_AGENTS_ESSAI »), `RELAIS_AVANCEMENT_ESSAI=<avancement.json>` (facultatif). Banc :
`python3 -B tests_serveur/banc_agents.py <dossier>`. Appli : `app/agents.py` (onglet « Monitoring », lu toutes les
5 s quand il est visible, rien quand il est caché ; seul endroit avec le lien « Tableau de bord »).
Faux relais : `faux_relais/faux_agents.py` (14 agents, 2 sessions).

## Lot P (07/12/2026) : `GET /v2/appareils` « registre des appareils » (jeton exigé ; 401 sinon) — monitoring_appareils.py

En-têtes envoyés par l'appli sur CHAQUE requête au relais (facultatifs : les anciennes versions et tension_servs.exe
n'envoient rien, tout reste compatible) : `X-Monitoring-Appareil` (nom machine en minuscules, `[a-z0-9._-]`, ≤ 64),
`X-Monitoring-Version` (ex. `1.2 (J10)`, ASCII `[A-Za-z0-9 ._()+-]`, ≤ 40), `X-Monitoring-Utilisateur`
(`[A-Za-z0-9 ._-]`, ≤ 64). Valeur hors règle (trop longue, autre caractère, retour ligne) : ignorée en entier (le relais
passe le nom en minuscules ; seuls espaces / tabulations de bord sont retirés), jamais de 400 pour autant.
Seules les requêtes authentifiées sont notées ; un jeton faux n'écrit rien. Clé = nom d'appareil, sinon `ip:<IP>`.
Fichier `tension_servs/donnees/appareils_vus.json` (écriture atomique ; au plus une écriture toutes les 30 s par
appareil, sauf nouvel appareil, changement de version ou d'IP ; 100 appareils au plus). La réponse vient de la mémoire
(à jour à la requête près).
```
{"heure": "AAAA-MM-JJTHH:MM:SS", "plus_recent": cle|null,
 "appareils": [{"cle", "ip", "nom_tailscale"|null (déduit de l'IP, tailscale status en cache 5 min),
                "version"|null (dernière reçue), "utilisateur"|null, "premier_vu", "dernier_vu",
                "derniere_route" (chemin sans requête, « autre » s'il est bizarre), "nb_requetes"}]}   (plus récent d'abord)
```
relais.log : les lignes d'action (v1 /action, /v2/action, /v2/rapide, /v2/programmation) portent le nom après l'IP
(`100.64.0.22 pc-fixe v2 relancer orbit reçu …` ; nom = en-tête, sinon nom Tailscale) ; ligne
`pc-portable passe de 0.9.7 (J10) à 1.2` à chaque changement de version. Le champ `client` des ordres reste l'IP.
Essai : `RELAIS_APPAREILS_ESSAI=<fichier>` (sinon mémoire ; jamais dans donnees/), `RELAIS_TAILSCALE_ESSAI=<faux
tailscale status --json>` (sinon aucun nom Tailscale). Outil Claude (lecture seule) : `tension_servs/outils/qui.sh`.

## Lot Q (08/12/2026) : « Monitoring mobile » (web-app iPhone) — `GET /m` SANS jeton ; champs ajoutés à `GET /v2/etat`

Web-app installable (Safari → Partager → « Sur l'écran d'accueil »), fichiers de `tension_servs/mobile/` (aucun secret,
aucune donnée). Adresse prévue : **https://monitoring.tailnet-exemple.ts.net/m** (5e appareil Tailscale « monitoring »,
`serve` 443 → http://100.64.0.10:8095 ; mise en service par l'engineer).
- `GET /m`, `/m/` = `index.html` ; `GET /m/<nom>` pour la **liste blanche** `FICHIERS_MOBILE` de relais.py seulement
  (`index.html`, `app.js`, `style.css`, `manifest.webmanifest`, `icone-180.png`, `icone-512.png`), sinon 404
  `{"erreur": "Fichier inconnu"}` (aucun chemin construit depuis la requête : pas de traversée). En-têtes :
  `Cache-Control: max-age=60`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, CSP sur index.html
  (`default-src 'self'` …). Aucune donnée sous /m : tout le reste exige toujours le jeton (401).
- `GET /` sans jeton : **302 `Location: /m` seulement si l'en-tête Host commence par `monitoring.`** ; tout autre Host
  (100.64.0.10:8095…) : 401 comme avant.
- Derrière le proxy, le relais voit l'IP du pair TCP (le proxy), pas celle de l'iPhone ; `X-Forwarded-For` et
  `Tailscale-User-*` sont **ignorés** (ni autorisation, ni journal). Le jeton reste la seule autorisation. Le registre du
  lot P range l'iPhone grâce à `X-Monitoring-Appareil: iphone-14` / `X-Monitoring-Version: mobile-1.0`.
- `/v2/etat` → `systeme.batterie` (champs NOUVEAUX seulement, `niveau` / `etat` inchangés) : `statut` (texte brut de
  BAT0 : Charging | Discharging | Full | Not charging), `energie_wh` (energy_now), `energie_pleine_wh` (energy_full),
  `puissance_w` (|power_now| : consommation sur batterie, charge entrante si branché), `maintien`
  (`{"mode", "bas", "haut", "conservation", "phase", "genere"}` lu dans /var/lib/batterie-maintien/etat.json, ou null),
  `derniere_decharge` (`{"w", "heure"}` dernier relevé sur batterie à W > 0 du CSV de batterie-releve, ou null).
  Autonomie (appli) = `energie_wh / W` et « à 100 % » = `energie_pleine_wh / W`, W = `puissance_w` sur batterie,
  sinon `derniere_decharge.w` (comme la ligne « Autonomie (W) » de linux/bin/batterie_autonomie.py, mais une seule
  lecture de power_now au lieu de 5 sur 2 s).
- `/v2/etat` → `tailscale.appareils[].partage` (bool, nouveau) : appareil d'un autre compte (UserID différent de celui
  du serveur, ou `ShareeNode`).
- Appli mobile : lit `/v2/etat` et `/v2/agents` toutes les 10 s **seulement quand la page est visible**
  (visibilitychange), `/v2/appareils` au plus une fois par minute (versions de Monitoring) ; jeton en localStorage
  (`monitoring_mobile_jeton`), 401 → écran du jeton.
Essai : `RELAIS_MAINTIEN_ESSAI=<faux etat.json>` ; `RELAIS_BATTERIE_ESSAI` sert aussi à `derniere_decharge`.
Tests : `tests_serveur/test_lotQ_mobile.py` (13).
