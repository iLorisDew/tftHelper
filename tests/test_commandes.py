"""Tests des commandes de la console. Lancement : python -m unittest"""

import queue
import unittest

from commandes import commandes_en_attente, executer, trouver_nom
from suivi import SuiviPartie

NOMS = ["Galio", "K'Sante", "Kai'Sa", "Taric", "Dr. Mundo", "Nunu & Willump"]


class TestCommandes(unittest.TestCase):
    def setUp(self):
        self.suivi = SuiviPartie()

    def test_trouver_nom_tolerant(self):
        self.assertEqual(trouver_nom("ksante", NOMS), "K'Sante")
        self.assertEqual(trouver_nom("KAISA", NOMS), "Kai'Sa")
        self.assertEqual(trouver_nom("mundo", NOMS), "Dr. Mundo")
        self.assertEqual(trouver_nom("nunu", NOMS), None)  # trop loin de "nunuwillump"
        self.assertEqual(trouver_nom("galoi", NOMS), "Galio")  # faute de frappe

    def test_ajouter_et_retirer(self):
        self.assertEqual(
            executer("+galio", self.suivi, NOMS), "Ajouté : Galio (1 exemplaire)"
        )
        executer("taric 2", self.suivi, NOMS)
        message = executer("+taric", self.suivi, NOMS)
        self.assertIn("passage en 2★", message)
        executer("-galio", self.suivi, NOMS)
        self.assertEqual(dict(self.suivi.inventaire), {"Taric": 3})

    def test_commandes_speciales(self):
        executer("+galio", self.suivi, NOMS)
        self.assertIn("Galio", executer("inv", self.suivi, NOMS))
        executer("reset", self.suivi, NOMS)
        self.assertEqual(executer("inv", self.suivi, NOMS), "Inventaire vide.")
        self.assertIn("inconnue", executer("+bidule", self.suivi, NOMS))

    def test_file_videe_sans_bloquer(self):
        file = queue.Queue()
        file.put("+galio")
        file.put("inv")
        self.assertEqual(commandes_en_attente(file), ["+galio", "inv"])
        self.assertEqual(commandes_en_attente(file), [])


if __name__ == "__main__":
    unittest.main()
