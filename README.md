# Dashboard Kindle

Génère toutes les 15 minutes une image 600×800 en niveaux de gris pour une Kindle jailbreakée :

- **Météo** de Vénérieu (38460) sur 4 jours — Open-Meteo, sans clé
- **Trains** La Verpillière → Lyon Part-Dieu (7h56 et 8h26) avec retards et suppressions — données ouvertes SNCF (GTFS TER + GTFS-RT), sans clé
- **Repas** et **liste de courses** — Google Doc relais alimenté par le Planificateur de recettes (bouton « Envoyer vers la Kindle »)

De 5h à 9h en semaine, la page met les trains en premier et en grand.

L'image est publiée sur la branche `image` :
`https://raw.githubusercontent.com/grevert69/kindle-dashboard/image/dash.png`

## Réglages
En haut de `src/dashboard.py` : lieu, gares, horaires des trains, ID du Google Doc.

## Tester en local
```
pip install -r requirements.txt
DASH_SAMPLE=1 DASH_NOW="2026-12-21 07:30" python src/dashboard.py   # données d'exemple
python src/dashboard.py                                              # données réelles
```
Polices : DejaVu (licence libre, voir `fonts/LICENSE-DejaVu.txt`).

## Fréquence
- Toute la journée : toutes les 15 minutes (`dashboard.yml`).
- En semaine de 6h45 à 8h30 : toutes les 5 minutes (`matin.yml`, une exécution qui boucle).

## Côté Kindle (dossier `kindle/`)
- `dash.sh` → `/mnt/us/dashboard/dash.sh` : boucle téléchargement → affichage → veille profonde.
- `dashboard-demarrer.sh` → `/mnt/us/documents/` : lance le dashboard depuis la bibliothèque.
- Sortie : un appui sur le bouton marche/arrêt pendant la veille rend la Kindle normale.
- Journal : `/mnt/us/dashboard/logs/dash.log`.
