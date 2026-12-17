"""
Charge les compos décrites dans compos.toml.

Test rapide : python compos.py  -> affiche les compos chargées.
"""

import tomllib  # lecteur TOML inclus dans Python depuis la version 3.11
from dataclasses import dataclass
from pathlib import Path

FICHIER_COMPOS = Path(__file__).resolve().parent / "compos.toml"


@dataclass
class Compo:
    """Une compo, telle que décrite dans compos.toml."""

    nom: str
    tier: str
    style: str
    place_moyenne: float
    finale: list[str]  # board final
    carries: set[str]  # unités du board final qui portent des items
    trois_etoiles: set[str]  # unités à monter 3 étoiles (compos reroll)
    a_debloquer: set[str]  # unités à débloquer avant de pouvoir les acheter
    debut: dict[int, list[str]]  # niveau (4 à 7) -> board typique

    @property
    def openers(self):
        """Unités des boards niveaux 4 et 5 : ce qu'on vise en early."""
        return set(self.debut.get(4, [])) | set(self.debut.get(5, []))

    @property
    def milieu(self):
        """Unités des boards niveaux 6 et 7 : le milieu de partie."""
        return set(self.debut.get(6, [])) | set(self.debut.get(7, []))


def charger_compos(chemin=FICHIER_COMPOS):
    """Lit compos.toml et renvoie la liste des compos."""
    with open(chemin, "rb") as fichier:  # tomllib veut un fichier ouvert en binaire
        donnees = tomllib.load(fichier)

    compos = []
    for c in donnees["compo"]:
        compos.append(
            Compo(
                nom=c["nom"],
                tier=c.get("tier", "?"),
                style=c.get("style", ""),
                place_moyenne=c.get("place_moyenne", 4.5),
                finale=c["finale"],
                carries=set(c.get("items", {})),  # les clés de [compo.items]
                trois_etoiles=set(c.get("trois_etoiles", [])),
                a_debloquer=set(c.get("a_debloquer", [])),
                debut={d["niveau"]: d["unites"] for d in c.get("debut", [])},
            )
        )
    return compos


if __name__ == "__main__":
    for compo in charger_compos():
        print(
            f"{compo.tier} {compo.nom:<24} openers : {', '.join(sorted(compo.openers))}"
        )
