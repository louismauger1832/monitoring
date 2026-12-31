"""Apparence de Monitoring 3.0 (lot B du jalon J2) : thèmes, barre d'onglets animée, icônes, graphique, cartes.

Point d'entrée pour le lot A :
    from ui import theme, barre, icones, graphique, cartes, cadre
    theme.appliquer(app, "pale")            # ou "vif"
    cadre = cadre.Cadre(onglets, on_change) # barre + en-tête + pages animées, fond du thème
Démonstration : python -m ui.demo (depuis app3/), voir ui/demo.py.
"""
