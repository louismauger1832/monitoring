"""Terminal SSH de Monitoring 3.0 (J5 lot T), repris de working/app/terminal_ssh.py (2.0).

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin : Louis ouvre l'onglet Terminal, ouvre une ou plusieurs sessions vers le serveur, y lance `claude` puis `/rc`
  et laisse tourner des heures SANS taper ; il va sur d'autres pages et revient : tout est encore là, au même endroit.
  Si le réseau tombe (partage de connexion du téléphone au lycée), il le voit (heure, cause) et reconnecte d'un clic.
  Jamais : une session fermée par l'appli parce qu'il n'a rien tapé ; une session perdue en changeant de page ; un
  onglet où une commande tourne fermé sans confirmation ; une boucle de reconnexion muette ; un secret en clair.
  Règles toujours vraies :
    1. Une session (connexion SSH + écran pyte) vit dans sessions.Sessions, HORS de la page : la page et sa vue ne font
       que l'afficher ; montrer / cacher la page ne touche jamais une session.
    2. L'appli ne ferme JAMAIS une session d'elle-même : aucun minuteur d'inactivité. Seuls Louis (Fermer /
       Déconnecter), le serveur ou le réseau la ferment. Un keepalive SSH part toutes les KEEPALIVE_S secondes.
    3. Une coupure donne UN état « perdu » (heure + cause, écrit aussi dans l'écran) et un bouton Reconnecter ; aucune
       reconnexion automatique. Un serveur muet (keepalive sans réponse) est signalé, sans fermer la session.
    3 bis (OUI de Louis, tmux). Chaque onglet tourne dans SA session tmux, au nom unique et propre au PC
       « monitoring-<PC>-<date><aléa> » : « + » ouvre TOUJOURS une session neuve (jamais un nom réutilisé, donc jamais
       une session où claude tourne, ni celle d'un autre PC). Une coupure, Déconnecter ou la fermeture de l'onglet
       DÉTACHENT seulement (claude continue) ; Reconnecter rattache la session de CET onglet (« ── session … retrouvée
       ── ») ; reprendre une autre session est un geste explicite (« Sessions du serveur… » : nom @nom, PC @pc,
       création, client attaché, commande en cours ; autre PC ou client attaché signalés avant). Arrêter une session :
       confirmation, Non par défaut. tmux absent : shell normal + message.
    6. Gros débit (yes, cat) : contre-pression (au-delà de 8 Ko en attente, le fil ne lit plus le canal ; la fenêtre
       SSH de 32 Ko se remplit et le serveur attend) et digestion par budget de temps (14 ms toutes les 8 ms au plus) :
       la boucle Qt n'est jamais figée, la mémoire ne grossit pas, un Ctrl+C agit en quelques secondes.
    4. L'état d'une session n'est écrit qu'à un endroit, dans le fil de l'interface (Session._appliquer) ; les fils
       réseau n'envoient que des messages (signaux en file).
    5. La taille du pty est celle de la vue qui montre la session (une seule vue : la session affichée).
  Architecture retenue : sessions-modèles (SSH + écran) dans un gestionnaire unique + UNE vue qui affiche la session
  choisie. Comparée à : (a) un widget terminal par onglet qui garde l'écran (2.0) — l'écran vit dans la page, perdu si
  la page est refaite, et des vues cachées gardent une taille périmée ; (b) une reconnexion automatique transparente —
  rejetée : elle masquerait la coupure ; avec tmux, la reconnexion explicite retrouve de toute façon la même session.
"""
