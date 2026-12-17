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

Chaque ligne affiche le stage-round, le temps de lecture et les 5 cartes :

```
[2-1] [210 ms] Kayn | Lillia | - | Lillia | Varus
```

Calibrage : après 5 secondes, capture l'écran entier, le stage et le shop, et enregistre le tout
dans `calib/`, pour vérifier que les zones tombent bien sur le texte :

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
- `STAGE_X`, `STAGE_LARGEUR`, `STAGE_HAUT`, `STAGE_BAS` : bande du haut de l'écran où chercher
  le stage-round. Elle est large exprès : la barre du haut change de largeur selon le stage.
- `INTERVALLE_STAGE` : temps maximum entre deux lectures du stage.
- `INTERVALLE` : temps entre deux captures.
- `SEUIL_TEXTE` : luminosité à partir de laquelle un pixel compte comme du texte.
- `SEUIL_CHANGEMENT` : part des pixels de la bande qui doit changer pour relancer la lecture.
- `SEUIL_RESSEMBLANCE` : ressemblance minimale entre le texte lu et un nom d'unité.

## Compos

`compos.toml` contient les compos du set 19 classées S et A sur MetaTFT (patch 19.2) : board final,
unités à monter 3 étoiles, unités à débloquer, items des carries, rythme de montée en niveau et
board typique aux niveaux 4 à 7. Le fichier se modifie à la main : retire les compos que tu ne
joues pas, ajoute les tiennes. Il servira à recommander une compo d'après le shop.

## Conseil de compo

À chaque changement du shop, le script affiche :

```
[2-1] [215 ms] *Kayn* | Lillia | Katarina | *Kayn* | Varus
    Achat : Kayn (2 exemplaires)
    Compos : Slayer Viego 38 % · Bodyguard Jax 17 % · Renegade Qiyana 11 %
    → Slayer Viego : tu as Kayn ×2, Katarina · il manque Camille, Viego, Amumu
    ⚠ Pivot possible vers Prodigy Malzahar : tu as Malzahar
```

- Les cartes entre `*étoiles*` sont utiles pour la compo conseillée.
- `suivi.py` déduit tes unités de tes achats : une carte qui disparaît du shop sans que les
  autres changent est un achat. Il est confirmé par une deuxième lecture, et annulé si la carte
  réapparaît (mauvaise lecture).
- `score.py` donne un score à chaque compo de `compos.toml` :
  - chaque unité compte selon le moment de la partie : les openers (boards niveaux 4 et 5) en
    early, le milieu de partie (niveaux 6 et 7) au stage 3, puis le board final ;
  - tes unités rapportent plus en 2 étoiles, plus si elles sont chères, plus si ce sont des carries
    (unités avec items) ou des cibles 3 étoiles d'une compo reroll, et leur poids augmente au fil de
    la partie ;
  - le shop rapporte des points, surtout s'il permet une 2 étoiles ;
  - les stats MetaTFT de la compo départagent les égalités ;
  - les scores sont convertis en pourcentages, les compos comparées entre elles.
- Avant le stage 3-1, le script recommande simplement la meilleure compo. Ensuite, il suit ta
  compo et propose un pivot si une autre compo passe nettement devant, avec l'unité qui fait la
  différence. Pas de pivot tant que tu n'as presque rien investi dans ta compo.
- Tous les réglages (poids, seuils de pivot…) sont en haut de `score.py`.

### Mini-console à l'écran

Par défaut, les lignes s'affichent aussi dans une petite fenêtre transparente en haut à gauche de
l'écran, par-dessus le jeu : plus besoin d'Alt+Tab pour les lire. Les clics passent à travers, la
fenêtre ne prend jamais le focus. Elle se ferme avec Ctrl+C dans la console.

- Pour la déplacer : **Ctrl+Shift+M**. Elle s'encadre en jaune et devient attrapable : fais-la
  glisser à la souris, puis Ctrl+Shift+M pour la reverrouiller. Sa position est retenue.
- Réglages (raccourci, taille, nombre de lignes, transparence, couleurs) : en haut de `overlay.py`.
- Si la fenêtre n'apparaît pas par-dessus le jeu, mets `OPACITE = 1`.
- `python lecteur_shop.py --sans-overlay` : console seulement, comme avant.
- `python overlay.py` : démo de la fenêtre avec des lignes d'exemple.

### Corriger l'inventaire à la main

Pendant que le lecteur tourne, tu peux taper des commandes dans sa console (puis Entrée) :

| Commande | Effet |
|---|---|
| `+galio` ou `galio` | ajoute un Galio (unité gagnée sur les monstres, au carrousel…) |
| `+taric 2` | ajoute deux Taric |
| `-galio` | retire un Galio (vendu) |
| `inv` | affiche ton inventaire |
| `reset` | vide l'inventaire |

Les fautes de frappe et la ponctuation sont tolérées : `ksante` trouve K'Sante.

Limites : le script ne voit ni ton banc ni ton board. Les unités vendues, gagnées sur les
monstres, au carrousel ou par une augment ne sont pas comptées. Lance-le au début de la partie,
pour qu'il voie tous tes achats. Le contest (autres joueurs sur ta compo) viendra avec le scouting.

Tests : `python -m unittest`

## Architecture

```
lecteur_shop.py    boucle principale : capture l'écran, lit le shop et le stage, affiche
├── donnees_riot.py  liste des unités du set et leur coût (Data Dragon, avec cache)
├── compos.py        lit compos.toml
├── suivi.py         déduit tes achats des lectures successives du shop
├── score.py         note les compos, suit ta compo, repère les pivots
├── commandes.py     commandes tapées dans la console (+galio…)
└── overlay.py       mini-console transparente à l'écran (Tkinter)
```

À chaque tour de boucle (toutes les 0,5 s) : capture → si le shop a changé, lecture OCR → mise à
jour du suivi (achats) → score des compos → affichage.

Le programme fait travailler plusieurs threads (fils d'exécution) en parallèle :

- le **thread principal** fait vivre la mini-console : Tkinter exige que sa fenêtre reste dans le
  thread qui l'a créée ;
- la **boucle de lecture** tourne dans son propre thread. Elle dépose ses lignes dans une file
  (`queue.Queue`) que la fenêtre vient relever toutes les 100 ms ;
- un **pool de 6 threads** (`ThreadPoolExecutor`) lance les 6 lectures Tesseract (5 cartes et le
  stage) en même temps au lieu de les enchaîner : environ 200 ms au lieu de 700 ;
- un **thread pour la console** attend tes commandes sans bloquer la boucle. Il ne modifie jamais
  l'inventaire lui-même : il dépose les commandes dans une file, et c'est la boucle de lecture qui
  les applique.

Le principe commun : les threads ne se partagent pas de données qu'ils modifient, ils se passent
des messages par des files. Un seul thread modifie l'inventaire, un seul touche la fenêtre. Ça
évite les « race conditions » (deux threads qui modifient la même chose en même temps).

## Fonctionnement

1. `mss` capture uniquement la fine bande de l'écran qui contient les 5 noms, et la petite zone
   du haut de l'écran. Le stage y est lu en même temps que le shop, en cherchant le motif
   « chiffre-tiret-chiffre » (`3-2`) au milieu des icônes de la barre.
2. Si la bande a changé depuis la dernière lecture, elle est découpée en 5 cartes.
3. Chaque carte est nettoyée (gris, agrandie ×3, noir et blanc) puis lue par Tesseract.
4. `difflib` ramène chaque lecture au nom d'unité du set le plus proche, pour corriger les fautes
   d'OCR. Une lecture qui ne ressemble à aucune unité (emplacement vide après un achat) s'affiche
   `-`. Avec `--calib`, le texte brut lu par Tesseract est affiché aussi.
5. Une ligne n'est affichée que si les noms changent. Si aucune unité n'est reconnue, le script
   affiche une seule fois `(shop vide ou pas à l'écran)`.

Ce projet lit seulement l'écran : il n'interagit pas avec le client du jeu.
