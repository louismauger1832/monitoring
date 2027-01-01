"""J23 : une session lancée par le serveur (discussion Claude) se RATTACHE, elle n'est jamais créée par l'appli.

Avant : « tmux new-session -A » créait un shell vide au nom de la discussion si elle s'était arrêtée entre le relevé
et le clic sur « Ouvrir dans le Terminal » ; le relais le prenait ensuite pour la discussion (« déjà lancée »)."""
from app3.terminal import ssh


def test_session_du_serveur_rattachee_jamais_creee():
    c = ssh.commande_tmux("monitoring-serveur-claude-c38f63cc", "pc", titre="Claude Serveur")
    assert c == "tmux attach-session -t =monitoring-serveur-claude-c38f63cc"
    assert "new-session" not in c and "set-option" not in c


def test_session_de_l_appli_toujours_creee_ou_rattachee():
    c = ssh.commande_tmux("monitoring-pc-0101abc", "pc")
    assert c.startswith("tmux new-session -A -s monitoring-pc-0101abc")
