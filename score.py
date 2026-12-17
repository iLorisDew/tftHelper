"""
Score des compos : à partir de tes unités, du shop et du stage, quelles compos
sont les plus jouables, et faut-il pivoter.

Le principe, en bref :
- chaque unité a une "pertinence" pour chaque compo, qui dépend du moment de la
  partie : en early, ce sont les openers qui comptent ; puis les unités du
  milieu de partie ; puis le board final ;
- tes unités rapportent des points (beaucoup plus en 2 étoiles), et leur poids
  grandit au fil de la partie, parce que changer de compo coûte de plus en plus cher ;
- le shop rapporte aussi des points, surtout s'il permet une 2 étoiles ;
- les scores sont convertis en pourcentages, les compos comparées entre elles.

Tous les réglages sont en haut du fichier : ajuste-les si les conseils te semblent
trop prudents ou trop nerveux.
"""

import math
from collections import Counter
from dataclasses import dataclass, field

from suivi import etoiles, rang_stage

# --- Réglages ----------------------------------------------------------------

# Importance de chaque partie de la compo selon l'avancée de la partie.
# Trois points de repère : early (début du stage 2), milieu (stage 3), late (stage 4).
POIDS_OPENERS = (1.0, 0.4, 0.1)
POIDS_MILIEU = (0.3, 1.0, 0.6)
POIDS_FINALE = (0.2, 0.6, 1.0)

BONUS_CARRY = 1.5  # une unité qui porte les items de la compo compte plus
# Une unité chère est plus rare et plus forte : elle compte plus, possédée ou dans le shop.
FACTEUR_COUT = {1: 1.0, 2: 1.0, 3: 1.2, 4: 1.6, 5: 2.0}
BONUS_TROIS_ETOILES = (
    1.5  # dans une compo reroll, les exemplaires des cibles 3★ comptent plus
)

# Valeur d'une unité possédée selon son nombre d'exemplaires.
VALEUR_COPIES = {1: 1.0, 2: 1.5, 3: 2.5}  # au-delà de 3 : voir valeur_possession()

POIDS_OFFRE = 0.4  # une unité utile dans le shop
POIDS_DEUX_ETOILES_POSSIBLE = 2.0  # le shop permet de compléter une 2 étoiles

# Les stats MetaTFT départagent les compos quand rien d'autre ne les distingue.
POIDS_STATS = 1.5  # points par place moyenne gagnée sous 4,5

TEMPERATURE = 1.0  # plus bas = pourcentages plus tranchés
# Les scores grandissent au fil de la partie (plus d'unités, qui pèsent plus).
# Pour que les % restent lisibles en late, la température suit le meilleur score.
ECHELLE_TEMPERATURE = 4.0

# Pivot : à partir de quel moment, et avec quelle avance pour une autre compo.
STAGE_ENGAGEMENT = "3-1"  # avant, l'outil recommande ; après, il suit ta compo
MARGE_PIVOT = 1.25  # l'autre compo doit faire 25 % de points en plus
ECART_PIVOT = 1.5  # et au moins 1,5 point d'écart
CONFIRMATIONS_CHANGEMENT = 2  # une compo devient "ta compo" après 2 shops en tête
# Points d'unités possédées à partir desquels on considère que tu joues vraiment
# une compo. En dessous, changer de compo n'est pas un pivot : on suit la meilleure.
INVESTISSEMENT_MIN = 5.0


# --- Avancée de la partie ----------------------------------------------------


def progression(stage):
    """Avancée de la partie entre 0 (stage 1 ou début du 2) et 1 (stage 4 et après)."""
    if not stage:
        return 0.0
    numero, round_ = (int(x) for x in stage.split("-"))
    rounds_depuis_2_1 = (numero - 2) * 7 + (round_ - 1)
    return min(1.0, max(0.0, rounds_depuis_2_1 / 14))


def interpoler(t, reperes):
    """Valeur entre les repères (early, milieu, late) pour une avancée t de 0 à 1."""
    early, milieu, late = reperes
    if t <= 0.5:
        return early + (milieu - early) * (t / 0.5)
    return milieu + (late - milieu) * ((t - 0.5) / 0.5)


def pertinence(compo, unite, t):
    """Combien une unité compte pour une compo à ce moment de la partie (0 = pas du tout)."""
    poids = 0.0
    if unite in compo.openers:
        poids = max(poids, interpoler(t, POIDS_OPENERS))
    if unite in compo.milieu:
        poids = max(poids, interpoler(t, POIDS_MILIEU))
    if unite in compo.finale:
        poids = max(poids, interpoler(t, POIDS_FINALE))
    if unite in compo.carries:
        poids *= BONUS_CARRY
    return poids


def valeur_possession(copies):
    """Valeur d'une unité possédée : 1 exemplaire = 1, une 2 étoiles = 2,5, une 3 étoiles = 5."""
    if copies >= 9:
        return 5.0
    if copies > 3:
        return VALEUR_COPIES[3] + 0.3 * (copies - 3)  # en route vers la 3 étoiles
    return VALEUR_COPIES.get(copies, 0.0)


# --- Score d'une compo -------------------------------------------------------


@dataclass
class Score:
    compo: object
    points: float = 0.0
    pourcentage: float = 0.0
    # unité -> (points apportés, origine : "possédée", "shop" ou "2★ possible")
    apports: dict = field(default_factory=dict)

    @property
    def points_possedes(self):
        """Points apportés par tes unités : ce que tu as investi dans la compo."""
        return sum(
            pts for pts, origine in self.apports.values() if origine == "possédée"
        )


def scorer(compo, inventaire, shop, t, couts=None):
    """Calcule le score d'une compo. couts : unité -> coût en or (1 à 5)."""
    couts = couts or {}
    score = Score(compo)
    poids_possession = 1 + 2 * t  # tes unités pèsent de plus en plus lourd
    poids_shop = 1 - 0.5 * t  # le shop compte surtout en early

    # 1. Tes unités.
    for unite, copies in inventaire.items():
        p = pertinence(compo, unite, t)
        if p == 0:
            continue
        valeur = valeur_possession(copies) * FACTEUR_COUT.get(couts.get(unite), 1.0)
        if unite in compo.trois_etoiles:
            valeur *= BONUS_TROIS_ETOILES
        score.apports[unite] = (p * valeur * poids_possession, "possédée")

    # 2. Le shop.
    for unite, dans_shop in Counter(u for u in shop if u).items():
        p = pertinence(compo, unite, t)
        if p == 0:
            continue
        possedees = inventaire.get(unite, 0)
        if possedees < 3 <= possedees + dans_shop:  # de quoi passer en 2 étoiles
            points, origine = p * POIDS_DEUX_ETOILES_POSSIBLE, "2★ possible"
        else:
            points, origine = p * POIDS_OFFRE * dans_shop, "shop"
        points *= poids_shop * FACTEUR_COUT.get(couts.get(unite), 1.0)
        if unite in compo.trois_etoiles:
            points *= BONUS_TROIS_ETOILES
        deja, origine_deja = score.apports.get(unite, (0.0, None))
        if origine_deja and origine != "2★ possible":
            origine = origine_deja  # "2★ possible" est l'info la plus utile à afficher
        score.apports[unite] = (deja + points, origine)

    # 3. Les stats de la compo, pour départager.
    score.points = sum(points for points, _ in score.apports.values())
    score.points += POIDS_STATS * max(0.0, 4.5 - compo.place_moyenne)
    return score


def classer(compos, inventaire, shop, stage, couts=None):
    """Score de toutes les compos, de la meilleure à la moins bonne, avec leurs %."""
    t = progression(stage)
    scores = [scorer(c, inventaire, shop or [], t, couts) for c in compos]
    # "softmax" : transforme les scores en pourcentages qui font 100 au total,
    # en accentuant les écarts (en early, 2 points de plus pèsent ~7x plus).
    temperature = max(TEMPERATURE, max(s.points for s in scores) / ECHELLE_TEMPERATURE)
    exps = [math.exp(s.points / temperature) for s in scores]
    total = sum(exps)
    for s, e in zip(scores, exps):
        s.pourcentage = 100 * e / total
    return sorted(scores, key=lambda s: s.points, reverse=True)


def unites_manquantes(compo, inventaire, t):
    """Les unités du board visé à ce moment de la partie que tu n'as pas encore."""
    if t < 0.35:
        vise = compo.debut.get(5) or compo.debut.get(4, [])
    elif t < 0.75:
        vise = compo.debut.get(7) or compo.finale
    else:
        vise = compo.finale
    return [u for u in vise if u not in inventaire]


# --- Conseiller : suit ta compo et repère les pivots -------------------------


@dataclass
class Conseil:
    classement: list  # liste de Score, du meilleur au moins bon
    suivie: object  # Score de la compo que tu joues (ou vers laquelle tu pars)
    pivot: object = None  # Score de la compo vers laquelle pivoter, ou None
    raison: str = ""  # pourquoi pivoter


class Conseiller:
    """Garde en mémoire la compo que tu joues, pour repérer les pivots."""

    def __init__(self, compos, couts=None):
        self.compos = compos
        self.couts = couts or {}  # unité -> coût en or
        self.nom_suivi = None  # nom de la compo suivie
        self.candidat = None  # compo en tête qui pourrait devenir la compo suivie
        self.fois_en_tete = 0

    def analyser(self, inventaire, shop, stage):
        classement = classer(self.compos, inventaire, shop, stage, self.couts)
        meilleure = classement[0]
        engage = stage is not None and rang_stage(stage) >= rang_stage(STAGE_ENGAGEMENT)

        # Avant l'engagement, ou sans compo suivie : on suit simplement la meilleure.
        if not engage or self.nom_suivi is None:
            self.nom_suivi = meilleure.compo.nom
            self.candidat, self.fois_en_tete = None, 0
            return Conseil(classement, meilleure)

        suivie = next(s for s in classement if s.compo.nom == self.nom_suivi)
        if suivie.points_possedes < INVESTISSEMENT_MIN:
            # Presque rien investi dans la compo suivie : pas de pivot à proposer.
            self.nom_suivi = meilleure.compo.nom
            self.candidat, self.fois_en_tete = None, 0
            return Conseil(classement, meilleure)
        if meilleure is suivie:
            self.candidat, self.fois_en_tete = None, 0
            return Conseil(classement, suivie)

        # Une autre compo est en tête : on compte depuis combien de shops.
        if self.candidat == meilleure.compo.nom:
            self.fois_en_tete += 1
        else:
            self.candidat, self.fois_en_tete = meilleure.compo.nom, 1

        nette_avance = (
            meilleure.points > suivie.points * MARGE_PIVOT
            and meilleure.points - suivie.points > ECART_PIVOT
        )
        # Une compo qui reste devant finit par devenir la compo suivie : soit tu as
        # pivoté, soit tu as vu l'alerte et choisi d'ignorer, inutile de la répéter.
        # Avec une nette avance, on laisse le temps d'afficher l'alerte de pivot.
        limite = CONFIRMATIONS_CHANGEMENT + (1 if nette_avance else 0)
        if self.fois_en_tete > limite:
            self.nom_suivi = meilleure.compo.nom
            self.candidat, self.fois_en_tete = None, 0
            return Conseil(classement, meilleure)
        if nette_avance:
            return Conseil(
                classement, suivie, meilleure, raison_pivot(meilleure, suivie)
            )
        return Conseil(classement, suivie)


def raison_pivot(nouvelle, actuelle):
    """L'unité qui fait le plus la différence entre deux compos, en une phrase."""
    meilleur_ecart, raison = 0.0, ""
    for unite, (points, origine) in nouvelle.apports.items():
        ecart = points - actuelle.apports.get(unite, (0.0, None))[0]
        if ecart > meilleur_ecart:
            meilleur_ecart = ecart
            raison = {
                "shop": f"{unite} dans le shop",
                "2★ possible": f"{unite} 2★ possible avec le shop",
                "possédée": f"tu as {unite}",
            }[origine]
    return raison


def decrire_inventaire(compo, inventaire):
    """Tes unités utiles pour une compo, par exemple "Kayn ×2, Katarina 2★"."""
    morceaux = []
    for unite, copies in sorted(inventaire.items(), key=lambda x: -x[1]):
        if unite in compo.openers | compo.milieu | set(compo.finale):
            nb_etoiles = etoiles(copies)
            if nb_etoiles > 1:
                morceaux.append(f"{unite} {nb_etoiles}★")
            elif copies > 1:
                morceaux.append(f"{unite} ×{copies}")
            else:
                morceaux.append(unite)
    return ", ".join(morceaux)
