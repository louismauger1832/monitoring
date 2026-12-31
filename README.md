# Monitoring

Appli Windows (Python, PySide6) qui surveille un serveur personnel en temps réel : sites, services systemd,
Tailscale, ressources, batterie, journaux, incidents, sauvegardes, fichiers Nextcloud et terminal SSH.

Elle lit un relais HTTP installé sur le serveur ; `contrat_api.md` décrit ses routes. Le relais n'est pas dans ce dépôt.

- `app3/` : l'appli 3.0 (celle qui est construite). `app/` : l'ancienne 2.0. `maj/` : la fenêtre de mise à jour (MiseAJour.exe).
- `tests_appli/` : tests, lancés contre le faux relais de `faux_relais/`.
- `construire_exe.py` : construction de Monitoring.exe, sous Windows.

Les adresses et noms de machines de ce dépôt sont des exemples. L'adresse du relais et son jeton se règlent au premier
lancement et restent sur le PC (`%APPDATA%\Monitoring\config.json`).

## Essayer sans serveur

    pip install PySide6-Essentials pytest
    QT_QPA_PLATFORM=offscreen python -m pytest tests_appli/test_client.py
