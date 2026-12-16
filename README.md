# TFT Helper — lecteur de shop

Prototype qui lit les 5 unités du shop de Teamfight Tactics à l'écran (capture + OCR)
et les affiche dans la console à chaque changement du shop (reroll, achat, nouveau tour).

```
[142 ms] Sett | Kennen | - | Varus | Zoe
```

## Prérequis

- Windows, jeu en 16:9 (positions mesurées en 1920×1080, adaptées automatiquement aux autres résolutions 16:9)
- Python 3.10 ou plus récent
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (installeur Windows).
  Le script le cherche dans le `PATH`, puis dans `C:\Program Files\Tesseract-OCR\`.

## Installation

```powershell
git clone <url-du-depot>
cd <dossier-du-depot>
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Utilisation

Lecture en direct (Ctrl+C pour arrêter) :

```powershell
python lecteur_shop.py
```

Calibrage : capture le shop après 5 secondes et enregistre les découpes dans `calib/`,
pour vérifier que les zones tombent bien sur les noms des unités :

```powershell
python lecteur_shop.py --calib
```

## Réglages

La liste des unités se met à jour toute seule : au lancement, le script télécharge celle du
patch en cours depuis Data Dragon, les données officielles de Riot, et la garde dans `cache/`. Elle n'est retéléchargée qu'au
patch suivant, et le cache sert de secours sans connexion. Pour vérifier la liste :

```powershell
python donnees_riot.py
```

Dans `donnees_riot.py` :

- `LANGUE` : langue des noms, celle de ton client TFT (`en_US`, `fr_FR`…).

En haut de `lecteur_shop.py` :

- `PREMIERE_CARTE_X`, `ECART_CARTES`, `LARGEUR_NOM`, `NOM_HAUT`, `NOM_BAS` : position des noms
  dans le shop, en fraction de l'écran. À ajuster avec `--calib` si les découpes sont décalées.
- `INTERVALLE` : temps entre deux captures.
- `SEUIL_TEXTE` : luminosité à partir de laquelle un pixel compte comme du texte.
- `SEUIL_CHANGEMENT` : part des pixels de la bande qui doit changer pour relancer la lecture.
- `SEUIL_RESSEMBLANCE` : ressemblance minimale entre le texte lu et un nom d'unité.

## Compos

`compos.toml` contient les compos du set 19 classées S et A sur MetaTFT (patch 19.2) : board final,
unités à monter 3 étoiles, unités à débloquer, items des carries, rythme de montée en niveau et
board typique aux niveaux 4 à 7. Le fichier se modifie à la main : retire les compos que tu ne
joues pas, ajoute les tiennes. Il servira à recommander une compo d'après le shop.

## Fonctionnement

1. `mss` capture uniquement la fine bande de l'écran qui contient les 5 noms.
2. Si la bande a changé depuis la dernière lecture, elle est découpée en 5 cartes.
3. Chaque carte est nettoyée (gris, agrandie ×3, noir et blanc) puis lue par Tesseract.
4. `difflib` ramène chaque lecture au nom d'unité du set le plus proche, pour corriger les fautes
   d'OCR. Une lecture qui ne ressemble à aucune unité (emplacement vide après un achat) s'affiche
   `-`. Avec `--calib`, le texte brut lu par Tesseract est affiché aussi.
5. Une ligne n'est affichée que si les noms changent. Si aucune unité n'est reconnue, le script
   affiche une seule fois `(shop vide ou pas à l'écran)`.

Ce projet lit seulement l'écran : il n'interagit pas avec le client du jeu.
