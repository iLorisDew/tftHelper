"""
Lecteur de shop TFT - prototype.
Lit les 5 noms d'unités du shop et les affiche dans la console dès que le shop change.

Lancement :
python lecteur_shop.py           -> lecture en direct (Ctrl+C pour arrêter)
python lecteur_shop.py --calib   -> enregistre les découpes dans le dossier "calib" pour vérifier que les zones tombent bien sur les noms
"""

import difflib
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mss
import numpy as np
import pytesseract
from PIL import Image, ImageOps

from donnees_riot import charger_unites  # notre module : liste des unités du set

# --- 1. Réglages -------------------------------------------------------------

# Dossier du script : "calib" y est créé, quel que soit le dossier d'où on lance.
DOSSIER_SCRIPT = Path(__file__).resolve().parent
DOSSIER_CALIB = DOSSIER_SCRIPT / "calib"

# Tesseract : on prend celui du PATH s'il existe, sinon l'emplacement par défaut
# de l'installeur Windows (à adapter si tu l'as installé ailleurs).
TESSERACT_PAR_DEFAUT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
pytesseract.pytesseract.tesseract_cmd = shutil.which("tesseract") or str(
    TESSERACT_PAR_DEFAUT
)

# Les unités à reconnaître ne sont plus écrites ici : elles sont téléchargées
# au lancement depuis les données officielles de Riot (voir donnees_riot.py).

# Position du shop, en fraction de l'écran (mesurée sur ta capture en 1920x1080).
# En fractions, ça reste juste si tu changes de résolution, tant que c'est du 16:9.
PREMIERE_CARTE_X = 483 / 1920  # bord gauche de la 1re carte
ECART_CARTES = 202 / 1920  # distance entre le début de deux cartes voisines
LARGEUR_NOM = 150 / 1920  # largeur de la zone du nom (on évite le coût, à droite)
NOM_HAUT = 1043 / 1080  # haut de la bande des noms
NOM_BAS = 1075 / 1080  # bas de la bande des noms

INTERVALLE = 0.5  # secondes entre deux captures
SEUIL_TEXTE = 150  # luminosité (0-255) à partir de laquelle un pixel est du texte
# Part des pixels de la bande qui doit changer pour relire le shop : 0,1 %,
# soit une trentaine de pixels en 1080p. Un nom court comme "Vi" en compte ~80.
SEUIL_CHANGEMENT = 0.001
# Ressemblance minimale (0 à 1) entre le texte lu et un nom d'unité.
# Plus bas, des bouts de texte au hasard ("BA") passeraient pour une unité ("Bard").
SEUIL_RESSEMBLANCE = 0.75


# --- 2. Capture --------------------------------------------------------------


def capturer_bande_noms(sct, ecran):
    """Capture uniquement la fine bande horizontale qui contient les 5 noms."""
    zone = {
        "left": ecran["left"] + int(PREMIERE_CARTE_X * ecran["width"]),
        "top": ecran["top"] + int(NOM_HAUT * ecran["height"]),
        "width": int((ECART_CARTES * 4 + LARGEUR_NOM) * ecran["width"]),
        "height": int((NOM_BAS - NOM_HAUT) * ecran["height"]),
    }
    brut = sct.grab(zone)  # capture de la zone, très rapide
    return Image.frombytes("RGB", brut.size, brut.rgb)  # conversion en image Pillow


def decouper_cartes(bande, largeur_ecran):
    """Découpe la bande en 5 petits rectangles, un par carte."""
    ecart = int(ECART_CARTES * largeur_ecran)
    largeur = int(LARGEUR_NOM * largeur_ecran)
    return [
        bande.crop((i * ecart, 0, i * ecart + largeur, bande.height)) for i in range(5)
    ]


def signature_texte(bande):
    """Masque des pixels clairs de la bande, c'est-à-dire du texte.

    On compare ce masque plutôt que l'image brute : les petites animations du
    fond des cartes ne le font presque pas bouger, alors qu'un nouveau nom oui.
    """
    gris = np.asarray(ImageOps.grayscale(bande))
    return gris > SEUIL_TEXTE  # tableau de True (texte) / False (fond)


def a_change(avant, apres):
    """True si le texte de la bande a changé depuis la dernière lecture."""
    if avant is None:
        return True
    part_differente = np.mean(avant != apres)  # moyenne de True/False = proportion
    return part_differente > SEUIL_CHANGEMENT


# --- 3. Lecture du texte -----------------------------------------------------


def preparer_pour_ocr(image):
    """Nettoie l'image pour que Tesseract lise mieux."""
    gris = ImageOps.grayscale(image)  # niveaux de gris
    grand = gris.resize(
        (gris.width * 3, gris.height * 3), Image.Resampling.LANCZOS
    )  # agrandi x3 : Tesseract lit mal le petit texte
    binaire = grand.point(
        lambda p: 255 if p > SEUIL_TEXTE else 0
    )  # texte clair -> blanc pur, reste -> noir
    return ImageOps.invert(binaire)  # Tesseract préfère du noir sur fond blanc


def lire_texte(image):
    """Fait lire une carte nettoyée par Tesseract, et renvoie le texte brut."""
    # --psm 7 = "l'image contient une seule ligne de texte"
    return pytesseract.image_to_string(image, config="--psm 7").strip()


def indexer_noms(unites):
    """Index minuscule -> nom propre, pour comparer sans se soucier des majuscules."""
    return {nom.lower(): nom for nom in unites}


def trouver_unite(texte, noms_par_minuscule):
    """Ramène un texte lu au nom d'unité le plus proche, ou None si rien ne colle.

    L'OCR fait parfois des fautes ("Kenncn") : difflib retrouve "Kennen".
    Un texte qui ne ressemble à aucune unité (emplacement vide, bureau Windows...)
    donne None.
    """
    proches = difflib.get_close_matches(
        texte.lower(), noms_par_minuscule, n=1, cutoff=SEUIL_RESSEMBLANCE
    )
    return noms_par_minuscule[proches[0]] if proches else None


def lire_shop(bande, largeur_ecran, noms_par_minuscule, executeur):
    """Lit les 5 cartes du shop et renvoie leurs noms (None = rien de reconnu)."""
    cartes = [preparer_pour_ocr(c) for c in decouper_cartes(bande, largeur_ecran)]
    # Chaque lecture lance un petit programme Tesseract à part. L'executeur les
    # lance en même temps au lieu de les attendre l'un après l'autre.
    textes = list(executeur.map(lire_texte, cartes))
    return [trouver_unite(t, noms_par_minuscule) for t in textes]


# --- 4. Calibrage ------------------------------------------------------------


def enregistrer_calibrage(bande, largeur_ecran, noms_par_minuscule):
    """Enregistre la bande et chaque découpe, brute et nettoyée, pour vérifier les zones à l'œil."""
    dossier = DOSSIER_CALIB
    dossier.mkdir(exist_ok=True)
    bande.save(dossier / "bande.png")
    for i, carte in enumerate(decouper_cartes(bande, largeur_ecran), start=1):
        nettoyee = preparer_pour_ocr(carte)
        carte.save(dossier / f"carte_{i}_brute.png")
        nettoyee.save(dossier / f"carte_{i}_ocr.png")
        texte = lire_texte(nettoyee)
        # Ici on affiche aussi le texte brut, pour comprendre une mauvaise lecture.
        unite = trouver_unite(texte, noms_par_minuscule)
        print(f"Carte {i} : {unite}  (texte lu : {texte!r})")
    print(f"Images enregistrées dans {dossier.resolve()}")


# --- 5. Boucle principale ----------------------------------------------------


def main():
    calibrage = "--calib" in sys.argv

    # Liste des unités du set en cours (téléchargée, ou lue dans le cache).
    unites, version = charger_unites()
    noms_par_minuscule = indexer_noms(unites)
    print(f"Patch {version} : {len(unites)} unités connues.")

    with mss.MSS() as sct:
        ecran = sct.monitors[
            1
        ]  # écran principal (monitors[0] = tous les écrans réunis)

        if calibrage:
            print("Passe sur TFT, capture dans 5 secondes...")
            time.sleep(5)
            enregistrer_calibrage(
                capturer_bande_noms(sct, ecran), ecran["width"], noms_par_minuscule
            )
            return

        print("Lecture du shop... (Ctrl+C pour arrêter)")
        precedente = None  # signature de la dernière bande lue
        derniers_noms = None  # derniers noms affichés

        # 5 "ouvriers" : un par carte, pour lire les 5 cartes en parallèle.
        with ThreadPoolExecutor(max_workers=5) as executeur:
            while True:
                debut = time.perf_counter()
                bande = capturer_bande_noms(sct, ecran)
                signature = signature_texte(bande)

                # On ne relance l'OCR que si le texte a changé : ça économise le processeur.
                if a_change(precedente, signature):
                    precedente = signature
                    noms = lire_shop(
                        bande, ecran["width"], noms_par_minuscule, executeur
                    )

                    # On n'affiche que si le résultat est différent du dernier affiché.
                    if noms != derniers_noms:
                        derniers_noms = noms
                        duree_ms = (time.perf_counter() - debut) * 1000
                        if any(noms):
                            ligne = " | ".join(n or "-" for n in noms)
                            print(f"[{duree_ms:.0f} ms] {ligne}")
                        else:
                            # Aucune unité reconnue : le jeu n'est pas à l'écran
                            # (ou les 5 cartes ont été achetées).
                            print("(shop vide ou pas à l'écran)")

                time.sleep(INTERVALLE)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nArrêt.")
    except pytesseract.TesseractNotFoundError:
        sys.exit(
            "Tesseract OCR est introuvable. Installe-le (voir README.md), "
            "ou corrige TESSERACT_PAR_DEFAUT dans lecteur_shop.py."
        )
    except RuntimeError as erreur:  # liste des unités impossible à obtenir
        sys.exit(str(erreur))
