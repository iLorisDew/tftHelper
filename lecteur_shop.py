"""
Lecteur de shop TFT - prototype.
Lit le stage-round et les 5 noms d'unités du shop dès que le shop change, suit tes
achats, et conseille une compo (avec les pivots possibles) d'après compos.toml.

Lancement :
python lecteur_shop.py           -> lecture en direct, avec la mini-console à l'écran (Ctrl+C pour arrêter)
python lecteur_shop.py --sans-overlay  -> lecture en direct, affichage dans la console seulement
python lecteur_shop.py --calib   -> enregistre les découpes dans le dossier "calib" pour vérifier que les zones tombent bien sur le texte
"""

import difflib
import re
import shutil
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mss
import numpy as np
import pytesseract
from PIL import Image, ImageOps

# Nos modules :
from commandes import AIDE, commandes_en_attente, demarrer_ecoute, executer
from compos import charger_compos  # les compos de compos.toml
from donnees_riot import charger_unites  # liste des unités du set
from overlay import Overlay  # la mini-console à l'écran
from score import (  # le score des compos
    Conseiller,
    decrire_inventaire,
    pertinence,
    progression,
    unites_manquantes,
)
from suivi import SuiviPartie  # suivi des achats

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

# Zone où chercher le stage-round ("3-2"), en haut au centre de l'écran.
# La barre du haut s'élargit quand le stage a plus de rounds, donc le texte se
# déplace : on lit une bande large et on y cherche le motif "chiffre-chiffre".
STAGE_X = 640 / 1920  # bord gauche de la bande
STAGE_LARGEUR = 320 / 1920
STAGE_HAUT = 6 / 1080
STAGE_BAS = 29 / 1080
INTERVALLE_STAGE = 5  # secondes max entre deux lectures du stage

INTERVALLE = 0.5  # secondes entre deux captures
DELAI_CONFIRMATION = 0.15  # secondes avant de relire le shop pour confirmer un achat
SEUIL_TEXTE = 150  # luminosité (0-255) à partir de laquelle un pixel est du texte
# Part des pixels de la bande qui doit changer pour relire le shop : 0,1 %,
# soit une trentaine de pixels en 1080p. Un nom court comme "Vi" en compte ~80.
SEUIL_CHANGEMENT = 0.001
# Ressemblance minimale (0 à 1) entre le texte lu et un nom d'unité.
# Plus bas, des bouts de texte au hasard ("BA") passeraient pour une unité ("Bard").
SEUIL_RESSEMBLANCE = 0.75


# --- 2. Capture --------------------------------------------------------------


def capturer_zone(sct, ecran, gauche, haut, largeur, hauteur):
    """Capture un rectangle de l'écran, donné en fractions de l'écran (0 à 1)."""
    zone = {
        "left": ecran["left"] + int(gauche * ecran["width"]),
        "top": ecran["top"] + int(haut * ecran["height"]),
        "width": int(largeur * ecran["width"]),
        "height": int(hauteur * ecran["height"]),
    }
    brut = sct.grab(zone)  # capture de la zone, très rapide
    return Image.frombytes("RGB", brut.size, brut.rgb)  # conversion en image Pillow


def capturer_bande_noms(sct, ecran):
    """Capture uniquement la fine bande horizontale qui contient les 5 noms."""
    largeur = (
        ECART_CARTES * 4 + LARGEUR_NOM
    )  # du début de la 1re carte à la fin de la 5e
    return capturer_zone(
        sct, ecran, PREMIERE_CARTE_X, NOM_HAUT, largeur, NOM_BAS - NOM_HAUT
    )


def capturer_stage(sct, ecran):
    """Capture la bande du haut de l'écran qui contient le stage-round."""
    return capturer_zone(
        sct, ecran, STAGE_X, STAGE_HAUT, STAGE_LARGEUR, STAGE_BAS - STAGE_HAUT
    )


def decouper_cartes(bande, largeur_ecran):
    """Découpe la bande en 5 petits rectangles, un par carte."""
    ecart = int(ECART_CARTES * largeur_ecran)
    largeur = int(LARGEUR_NOM * largeur_ecran)
    return [
        bande.crop((i * ecart, 0, i * ecart + largeur, bande.height)) for i in range(5)
    ]


def signature_texte(image):
    """Masque des pixels clairs de l'image, c'est-à-dire du texte.

    On compare ce masque plutôt que l'image brute : les petites animations du
    fond des cartes ne le font presque pas bouger, alors qu'un nouveau nom oui.
    """
    gris = np.asarray(ImageOps.grayscale(image))
    return gris > SEUIL_TEXTE  # tableau de True (texte) / False (fond)


def a_change(avant, apres):
    """True si le texte a changé depuis la dernière lecture."""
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


def lire_texte(image, config="--psm 7"):
    """Fait lire une image nettoyée par Tesseract, et renvoie le texte brut."""
    # --psm 7 = "l'image contient une seule ligne de texte"
    return pytesseract.image_to_string(image, config=config).strip()


def lire_stage(image):
    """Lit le stage-round, par exemple "3-2". Renvoie None s'il est illisible."""
    texte = lire_texte(preparer_pour_ocr(image))
    # Les icônes de la barre donnent des caractères parasites ("& 1-3 8&8") :
    # on cherche juste le motif chiffre, tiret, chiffre (stages et rounds de 1 à 9).
    trouve = re.search(r"([1-9])\s*-\s*([1-9])", texte)
    return f"{trouve.group(1)}-{trouve.group(2)}" if trouve else None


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


def enregistrer_calibrage(sct, ecran, noms_par_minuscule):
    """Enregistre l'écran, le stage et chaque carte, pour vérifier les zones à l'œil."""
    dossier = DOSSIER_CALIB
    dossier.mkdir(exist_ok=True)

    # L'écran entier : sert à mesurer les positions si une zone est décalée.
    brut = sct.grab(ecran)
    Image.frombytes("RGB", brut.size, brut.rgb).save(dossier / "ecran_complet.png")

    # Le stage-round.
    stage = capturer_stage(sct, ecran)
    stage.save(dossier / "stage_brut.png")
    preparer_pour_ocr(stage).save(dossier / "stage_ocr.png")
    texte = lire_texte(preparer_pour_ocr(stage))
    print(f"Stage : {lire_stage(stage)}  (texte lu : {texte!r})")

    # Les 5 cartes du shop.
    bande = capturer_bande_noms(sct, ecran)
    bande.save(dossier / "bande.png")
    for i, carte in enumerate(decouper_cartes(bande, ecran["width"]), start=1):
        nettoyee = preparer_pour_ocr(carte)
        carte.save(dossier / f"carte_{i}_brute.png")
        nettoyee.save(dossier / f"carte_{i}_ocr.png")
        texte = lire_texte(nettoyee)
        # Ici on affiche aussi le texte brut, pour comprendre une mauvaise lecture.
        unite = trouver_unite(texte, noms_par_minuscule)
        print(f"Carte {i} : {unite}  (texte lu : {texte!r})")
    print(f"Images enregistrées dans {dossier.resolve()}")


# --- 5. Affichage ------------------------------------------------------------

overlay = None  # la mini-console à l'écran, si elle est ouverte (voir overlay.py)


def dire(texte):
    """Affiche une ligne dans la console, et dans l'overlay s'il est ouvert."""
    print(texte)
    if overlay is not None:
        overlay.ecrire(texte)  # dépose la ligne dans la file de l'overlay


def afficher_shop(stage, duree_ms, noms, compo):
    """Affiche la ligne du shop, avec le "macaron" sur les cartes utiles."""
    t = progression(stage)
    # Le "macaron" : les cartes utiles pour la compo conseillée sont entre *étoiles*.
    cartes = []
    for nom in noms:
        if nom and pertinence(compo, nom, t) > 0:
            cartes.append(f"*{nom}*")
        else:
            cartes.append(nom or "-")
    dire(f"[{stage or '?-?'}] [{duree_ms:.0f} ms] {' | '.join(cartes)}")


def afficher_conseil(stage, conseil, inventaire):
    """Affiche les meilleures compos, ce que tu as, ce qu'il manque, et un éventuel pivot."""
    compo = conseil.suivie.compo
    t = progression(stage)

    top = " · ".join(
        f"{s.compo.nom} {s.pourcentage:.0f} %" for s in conseil.classement[:3]
    )
    dire(f"    Compos : {top}")

    details = []
    possedees = decrire_inventaire(compo, inventaire)
    if possedees:
        details.append(f"tu as {possedees}")
    manquantes = [
        f"{u} (à débloquer)" if u in compo.a_debloquer else u
        for u in unites_manquantes(compo, inventaire, t)
    ]
    if manquantes:
        details.append(f"il manque {', '.join(manquantes)}")
    dire(f"    → {compo.nom} : {' · '.join(details) or 'rien encore'}")

    if conseil.pivot:
        dire(f"    ⚠ Pivot possible vers {conseil.pivot.compo.nom} : {conseil.raison}")


def verifier_compos(compos, unites):
    """Prévient si compos.toml cite des unités absentes du set (après un nouveau set)."""
    inconnues = set()
    for c in compos:
        for unite in [*c.finale, *(u for board in c.debut.values() for u in board)]:
            if unite not in unites:
                inconnues.add(unite)
    if inconnues:
        print(
            f"Attention, unités inconnues dans compos.toml : {', '.join(sorted(inconnues))}"
        )


# --- 6. Boucle principale ----------------------------------------------------


def lire_en_boucle(unites, noms_par_minuscule, conseiller, suivi):
    """Boucle de lecture : capture, OCR, suivi des achats, conseil. Tourne sans fin."""
    # mss doit être utilisé dans le thread qui l'a créé : on le crée donc ici.
    with mss.MSS() as sct:
        ecran = sct.monitors[1]  # écran principal (0 = tous les écrans réunis)

        dire("Lecture du shop... (Ctrl+C pour arrêter)")
        dire(f"{AIDE} (tape-les ici, puis Entrée)")
        file_commandes = demarrer_ecoute()  # thread qui attend tes commandes

        precedente = None  # signature de la dernière bande lue
        derniers_noms = None  # derniers noms lus (y compris "rien de lisible")
        dernier_affiche = None  # dernier shop affiché, pour ne pas le répéter
        dernier_stage_affiche = None  # pour afficher un séparateur à chaque round
        stage = None  # dernier stage lu, par exemple "3-2"
        dernier_stage_lu = 0.0  # moment de la dernière lecture du stage

        # 6 "ouvriers" : un par carte, plus un pour le stage, tous en parallèle.
        with ThreadPoolExecutor(max_workers=6) as executeur:
            while True:
                debut = time.perf_counter()

                # Les commandes tapées depuis le dernier tour (voir commandes.py).
                # C'est ce thread-ci, et lui seul, qui modifie l'inventaire.
                commandes = commandes_en_attente(file_commandes)
                for commande in commandes:
                    dire(f"    {executer(commande, suivi, unites)}")
                if commandes and suivi.shop:
                    conseil = conseiller.analyser(suivi.inventaire, suivi.shop, stage)
                    afficher_conseil(stage, conseil, suivi.inventaire)

                bande = capturer_bande_noms(sct, ecran)
                signature = signature_texte(bande)
                shop_change = a_change(precedente, signature)

                # Le stage : relu à chaque changement du shop (un nouveau round
                # amène un nouveau shop), et au moins toutes les INTERVALLE_STAGE
                # secondes, au cas où le shop serait verrouillé.
                lecture_stage = None
                if shop_change or debut - dernier_stage_lu > INTERVALLE_STAGE:
                    dernier_stage_lu = debut
                    # submit() lance la lecture en arrière-plan et rend la main
                    # tout de suite : elle tourne pendant qu'on lit le shop.
                    lecture_stage = executeur.submit(
                        lire_stage, capturer_stage(sct, ecran)
                    )

                noms = None
                # On ne relance l'OCR du shop que si le texte a changé.
                if shop_change:
                    precedente = signature
                    noms = lire_shop(
                        bande, ecran["width"], noms_par_minuscule, executeur
                    )

                if lecture_stage is not None:
                    # result() attend la fin de la lecture lancée plus haut.
                    # Si le stage est illisible, on garde le dernier connu.
                    stage = lecture_stage.result() or stage

                # Un séparateur à chaque nouveau round : la console reste lisible,
                # et on voit que le lecteur tourne même si le shop ne change pas.
                if stage and stage != dernier_stage_affiche:
                    dernier_stage_affiche = stage
                    dire(f"──────── {stage} ────────")

                # On ne réagit que si les noms sont différents des derniers vus.
                if noms is None or noms == derniers_noms:
                    time.sleep(INTERVALLE)
                    continue
                # Le jeu était-il hors de l'écran juste avant ? (pour le message de retour)
                revient = derniers_noms is not None and not any(derniers_noms)
                derniers_noms = noms

                evenements, a_confirmer = suivi.maj(noms, stage)
                if a_confirmer:
                    # Une carte a disparu : achat probable. On relit le shop un
                    # instant plus tard pour être sûr que ce n'est pas un raté.
                    time.sleep(DELAI_CONFIRMATION)
                    bande = capturer_bande_noms(sct, ecran)
                    precedente = signature_texte(bande)
                    noms = lire_shop(
                        bande, ecran["width"], noms_par_minuscule, executeur
                    )
                    derniers_noms = noms
                    evenements, _ = suivi.maj(noms, stage)

                duree_ms = (time.perf_counter() - debut) * 1000
                if any(noms):
                    # Retour sur un shop déjà affiché, sans achat : rien de neuf,
                    # on signale juste qu'on a retrouvé le jeu.
                    if noms == dernier_affiche and not evenements:
                        if revient:
                            dire("(de retour en jeu, shop inchangé)")
                        time.sleep(INTERVALLE)
                        continue
                    dernier_affiche = noms
                    conseil = conseiller.analyser(suivi.inventaire, noms, stage)
                    afficher_shop(stage, duree_ms, noms, conseil.suivie.compo)
                    for evenement in evenements:
                        dire(f"    {evenement}")
                    afficher_conseil(stage, conseil, suivi.inventaire)
                else:
                    # Aucune unité reconnue : le jeu n'est pas à l'écran
                    # (ou les 5 cartes ont été achetées).
                    for evenement in evenements:
                        dire(f"    {evenement}")
                    dire("(shop vide ou pas à l'écran)")

                time.sleep(INTERVALLE)


def lire_en_boucle_protegee(*arguments):
    """Lance la boucle de lecture et signale une éventuelle erreur dans l'overlay."""
    try:
        lire_en_boucle(*arguments)
    # On attrape volontairement toutes les erreurs : dans un thread, une erreur non
    # attrapée arrête le thread sans bruit, et on ne la verrait pas derrière le jeu.
    except Exception as erreur:  # noqa: BLE001
        dire(f"Erreur : {erreur}")
        traceback.print_exc()


def main():
    """Prépare tout, puis lance la lecture et la mini-console (ou le calibrage)."""
    calibrage = "--calib" in sys.argv

    # Les symboles (★, ⚠) passent mal si la sortie n'est pas en UTF-8.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    # Liste des unités du set en cours (téléchargée, ou lue dans le cache) :
    # dictionnaire nom -> coût en or.
    unites, version = charger_unites()
    noms_par_minuscule = indexer_noms(unites)
    print(f"Patch {version} : {len(unites)} unités connues.")

    compos = charger_compos()
    verifier_compos(compos, unites)
    conseiller = Conseiller(compos, couts=unites)
    suivi = SuiviPartie()
    print(f"{len(compos)} compos chargées depuis compos.toml.")

    if calibrage:
        with mss.MSS() as sct:
            ecran = sct.monitors[1]  # écran principal (0 = tous les écrans réunis)
            print("Passe sur TFT, capture dans 5 secondes...")
            time.sleep(5)
            enregistrer_calibrage(sct, ecran, noms_par_minuscule)
        return

    arguments = (unites, noms_par_minuscule, conseiller, suivi)
    if "--sans-overlay" in sys.argv:
        # Tout dans ce thread, affichage dans la console seulement.
        lire_en_boucle(*arguments)
        return

    # Tkinter exige que la fenêtre vive dans le thread principal : c'est donc la
    # lecture du shop qui part dans un thread à part.
    global overlay  # on remplit la variable "overlay" du module (utilisée par dire())
    overlay = Overlay()
    lecteur = threading.Thread(
        target=lire_en_boucle_protegee, args=arguments, daemon=True
    )
    lecteur.start()
    overlay.lancer()  # bloque jusqu'à la fermeture (Ctrl+C dans la console)
    print("\nArrêt.")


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
