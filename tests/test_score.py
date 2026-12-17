"""Tests du score des compos, sur les vraies compos de compos.toml.
Lancement : python -m unittest"""

import unittest
from collections import Counter

from compos import charger_compos
from score import Conseiller, classer, progression

COMPOS = charger_compos()
NOMS = {c.nom for c in COMPOS}
COMPOS_ZIGGS = {c.nom for c in COMPOS if "Ziggs" in c.openers}
COMPOS_GNAR_OLAF = {c.nom for c in COMPOS if {"Gnar", "Olaf"} <= c.openers}


class TestProgression(unittest.TestCase):
    def test_reperes(self):
        self.assertEqual(progression(None), 0.0)
        self.assertEqual(progression("1-3"), 0.0)
        self.assertEqual(progression("2-1"), 0.0)
        self.assertEqual(progression("3-1"), 0.5)
        self.assertEqual(progression("4-1"), 1.0)
        self.assertEqual(progression("6-2"), 1.0)


class TestScore(unittest.TestCase):
    def test_gnar_olaf_partage_entre_plusieurs_compos(self):
        """Un opener commun fait monter plusieurs compos à la fois."""
        classement = classer(COMPOS, Counter(Gnar=1, Olaf=1), [], "2-1")
        top4 = {s.compo.nom for s in classement[:4]}
        self.assertTrue(top4 <= COMPOS_GNAR_OLAF, top4)
        self.assertLess(classement[0].pourcentage, 50)  # rien n'est encore tranché

    def test_trois_ziggs_dans_le_shop(self):
        """Trois Ziggs dans le shop : une compo à Ziggs passe en tête."""
        shop = ["Ziggs", "Ziggs", "Ziggs", "Vi", "Kayn"]
        classement = classer(COMPOS, Counter(Gnar=1, Olaf=1), shop, "2-1")
        meilleure = classement[0]
        self.assertIn(meilleure.compo.nom, COMPOS_ZIGGS)
        self.assertEqual(meilleure.apports["Ziggs"][1], "2★ possible")

    def test_ziggs_achetes_pesent_plus_que_dans_le_shop(self):
        avant = classer(COMPOS, Counter(), ["Ziggs"] * 3 + [None] * 2, "2-1")[0]
        apres = classer(COMPOS, Counter(Ziggs=3), [None] * 5, "2-1")[0]
        self.assertGreater(apres.points, avant.points)

    def test_pourcentages_font_100(self):
        classement = classer(COMPOS, Counter(Kayn=2), ["Viego"], "3-2")
        self.assertAlmostEqual(sum(s.pourcentage for s in classement), 100)


class TestPivot(unittest.TestCase):
    def setUp(self):
        self.conseiller = Conseiller(COMPOS, couts={"Mel": 4, "Kayle": 4})
        # Une partie partie sur Trickshot Draven Braum, engagée en 3-1.
        self.inventaire = Counter(Gnar=3, Olaf=1, Braum=1, Draven=1)
        conseil = self.conseiller.analyser(self.inventaire, [], "3-1")
        self.nom_depart = conseil.suivie.compo.nom

    def test_pas_de_pivot_sans_raison(self):
        conseil = self.conseiller.analyser(self.inventaire, [], "3-2")
        self.assertIsNone(conseil.pivot)
        self.assertEqual(conseil.suivie.compo.nom, self.nom_depart)

    def test_pivot_propose_puis_adopte(self):
        # Gros changement : Mel, Kayle, Yorick, Galio achetés.
        self.inventaire.update(Mel=3, Kayle=1, Yorick=1, Galio=1, Swain=1)
        conseil = self.conseiller.analyser(self.inventaire, [], "3-3")
        self.assertIsNotNone(conseil.pivot)
        self.assertEqual(
            conseil.suivie.compo.nom, self.nom_depart
        )  # pas encore adoptée
        self.assertTrue(conseil.raison.startswith("tu as "), conseil.raison)
        nom_pivot = conseil.pivot.compo.nom
        # Si la situation dure, la nouvelle compo devient la compo suivie.
        for stage in ("3-4", "3-5", "3-6"):
            conseil = self.conseiller.analyser(self.inventaire, [], stage)
        self.assertEqual(conseil.suivie.compo.nom, nom_pivot)
        self.assertIsNone(conseil.pivot)

    def test_pas_de_pivot_sans_investissement(self):
        """Lancé en cours de partie, presque rien de connu : pas d'alerte."""
        conseiller = Conseiller(COMPOS)
        conseiller.analyser(Counter(), ["Bard", "Katarina", "Locke"], "3-6")
        conseil = conseiller.analyser(Counter(Kennen=1), [], "3-6")
        self.assertIsNone(conseil.pivot)

    def test_avant_l_engagement_pas_d_alerte(self):
        conseiller = Conseiller(COMPOS)
        conseiller.analyser(Counter(Gnar=1, Olaf=1), [], "2-1")
        conseil = conseiller.analyser(Counter(Ziggs=3), [], "2-2")
        self.assertIsNone(conseil.pivot)


if __name__ == "__main__":
    unittest.main()
