"""
Suivi de la partie à partir des lectures successives du shop.

Le script ne voit ni le banc ni le board : il déduit tes unités de tes achats.
Une carte qui disparaît du shop sans que les autres changent, c'est un achat.
Un shop dont les noms changent, c'est un reroll ou un nouveau round.

Limites connues : les unités vendues, gagnées sur les monstres, au carrousel ou
par une augment ne sont pas vues. L'inventaire est donc approximatif.
"""

from collections import Counter


def rang_stage(stage):
    """Transforme "3-2" en un nombre qui grandit avec la partie (3 * 10 + 2 = 32)."""
    numero, round_ = stage.split("-")
    return int(numero) * 10 + int(round_)


def etoiles(copies):
    """Nombre d'étoiles obtenu avec ce nombre d'exemplaires (3 = 2 étoiles, 9 = 3 étoiles)."""
    if copies >= 9:
        return 3
    if copies >= 3:
        return 2
    return 1


class SuiviPartie:
    """Garde le dernier shop vu et l'inventaire des unités achetées."""

    def __init__(self):
        self.inventaire = Counter()  # unité -> nombre d'exemplaires achetés
        self.shop = None  # dernier shop visible : 5 noms (None = emplacement vide)
        self.achats = {}  # emplacement -> unité achetée dans ce shop
        self.stage = None  # dernier stage connu, "3-2"
        self.en_attente = None  # lecture avec achats, en attente de confirmation

    def maj(self, noms, stage):
        """Prend en compte une nouvelle lecture du shop.

        Renvoie (événements, à_confirmer) :
        - événements : liste de phrases à afficher ("Achat : Kayn (2 exemplaires)") ;
        - à_confirmer : True si la lecture montre un achat pas encore confirmé.
          Il faut alors relire le shop un instant plus tard et rappeler maj().
        """
        evenements = []

        # Un stage qui recule nettement (4-5 puis 1-2) : c'est une nouvelle partie.
        if stage and self.stage and rang_stage(stage) < rang_stage(self.stage) - 5:
            self.__init__()  # on repart de zéro
            evenements.append("Nouvelle partie : inventaire remis à zéro.")
        if stage:
            self.stage = stage

        # Rien de lisible : jeu pas à l'écran. On garde le dernier shop connu.
        if not any(noms):
            return evenements, False

        if self.shop is None:  # première lecture
            self.shop = list(noms)
            return evenements, False

        achats, annulations, nouveau_shop = [], [], False
        for i, (avant, apres) in enumerate(zip(self.shop, noms)):
            if avant == apres:
                continue
            if avant is not None and apres is None:
                achats.append(i)  # la carte a disparu
            elif avant is None and self.achats.get(i) == apres:
                annulations.append(i)  # la carte "achetée" est revenue : fausse lecture
            else:
                nouveau_shop = True  # un autre nom à la place : nouveau shop

        if nouveau_shop:
            self.shop = list(noms)
            self.achats = {}
            self.en_attente = None
            return evenements, False

        # Un achat doit être vu deux fois de suite pour compter (évite les ratés).
        if achats and self.en_attente != list(noms):
            self.en_attente = list(noms)
            return evenements, True
        self.en_attente = None

        for i in achats:
            unite = self.shop[i]
            self.inventaire[unite] += 1
            self.achats[i] = unite
            evenements.append(f"Achat : {self.decrire(unite)}")
        for i in annulations:
            unite = self.achats.pop(i)
            self.inventaire[unite] -= 1
            if self.inventaire[unite] <= 0:
                del self.inventaire[unite]
            evenements.append(f"Achat annulé (mauvaise lecture) : {unite}")

        self.shop = list(noms)
        return evenements, False

    def decrire(self, unite):
        """Par exemple "Kayn (2 exemplaires)" ou "Kayn 2★ (3 exemplaires)"."""
        copies = self.inventaire[unite]
        texte = unite if etoiles(copies) == 1 else f"{unite} {etoiles(copies)}★"
        return f"{texte} ({copies} exemplaire{'s' if copies > 1 else ''})"
