"""Tests du suivi des achats. Lancement : python -m unittest"""

import unittest

from suivi import SuiviPartie

SHOP = ["Kayn", "Lillia", "Katarina", "Lillia", "Varus"]


class TestSuivi(unittest.TestCase):
    def setUp(self):
        self.suivi = SuiviPartie()
        self.suivi.maj(SHOP, "2-1")

    def acheter(self, emplacement, shop=None):
        """Simule un achat : la carte disparaît, puis la relecture confirme."""
        noms = list(shop or self.suivi.shop)
        noms[emplacement] = None
        evenements, a_confirmer = self.suivi.maj(noms, "2-1")
        self.assertTrue(a_confirmer)
        self.assertEqual(evenements, [])
        evenements, a_confirmer = self.suivi.maj(noms, "2-1")
        self.assertFalse(a_confirmer)
        return evenements

    def test_achat_confirme_par_une_deuxieme_lecture(self):
        evenements = self.acheter(0)
        self.assertEqual(evenements, ["Achat : Kayn (1 exemplaire)"])
        self.assertEqual(self.suivi.inventaire["Kayn"], 1)

    def test_rate_d_une_seule_lecture_ignore(self):
        noms = list(SHOP)
        noms[0] = None
        _, a_confirmer = self.suivi.maj(noms, "2-1")
        self.assertTrue(a_confirmer)
        evenements, _ = self.suivi.maj(SHOP, "2-1")  # Kayn est revenu tout de suite
        self.assertEqual(evenements, [])
        self.assertEqual(self.suivi.inventaire, {})

    def test_fausse_lecture_plus_longue_annulee(self):
        self.acheter(0)
        evenements, _ = self.suivi.maj(SHOP, "2-1")  # Kayn réapparaît plus tard
        self.assertIn("Achat annulé (mauvaise lecture) : Kayn", evenements)
        self.assertEqual(self.suivi.inventaire, {})

    def test_reroll_ne_compte_pas_comme_achat(self):
        evenements, a_confirmer = self.suivi.maj(
            ["Olaf", "Gnar", "Taric", "Karthus", "Annie"], "2-1"
        )
        self.assertEqual((evenements, a_confirmer), ([], False))
        self.assertEqual(self.suivi.inventaire, {})

    def test_jeu_pas_a_l_ecran_ignore(self):
        self.suivi.maj([None] * 5, "2-1")
        self.assertEqual(self.suivi.shop, SHOP)

    def test_trois_exemplaires_donnent_une_2_etoiles(self):
        self.acheter(1)
        evenements = self.acheter(3)
        self.assertEqual(evenements, ["Achat : Lillia (2 exemplaires)"])
        shop = ["Lillia", "Olaf", "Gnar", "Taric", "Annie"]
        self.suivi.maj(shop, "2-2")
        evenements = self.acheter(0, shop)
        self.assertEqual(evenements, ["Achat : Lillia 2★ (3 exemplaires)"])

    def test_nouvelle_partie_remet_a_zero(self):
        self.acheter(0)
        self.suivi.maj(["Olaf", "Gnar", "Taric", "Karthus", "Annie"], "4-5")
        evenements, _ = self.suivi.maj(
            ["Olaf", "Gnar", "Taric", "Karthus", "Zac"], "1-2"
        )
        self.assertIn("Nouvelle partie : inventaire remis à zéro.", evenements)
        self.assertEqual(self.suivi.inventaire, {})


if __name__ == "__main__":
    unittest.main()
