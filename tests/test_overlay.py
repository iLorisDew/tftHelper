"""Tests de la mini-console (sans ouvrir de fenêtre). Lancement : python -m unittest"""

import unittest

from overlay import RACCOURCI_DEPLACEMENT, code_touche


class TestRaccourci(unittest.TestCase):
    def test_codes_des_touches(self):
        self.assertEqual(code_touche("CTRL"), 0x11)
        self.assertEqual(code_touche("SHIFT"), 0x10)
        self.assertEqual(code_touche("M"), 77)
        self.assertEqual(code_touche("m"), 77)

    def test_le_raccourci_configure_est_valide(self):
        for touche in RACCOURCI_DEPLACEMENT:
            code_touche(touche)  # ne doit pas planter


if __name__ == "__main__":
    unittest.main()
