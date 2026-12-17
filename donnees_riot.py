"""
Récupère automatiquement la liste des unités TFT du set en cours,
depuis Data Dragon : les fichiers officiels que Riot publie à chaque patch.

La liste est gardée dans le dossier "cache" : on ne la retélécharge que quand
Riot publie un nouveau patch, et le script fonctionne aussi hors ligne.

Test rapide : python donnees_riot.py  -> affiche le patch et toutes les unités.
"""

import json
import urllib.request
from pathlib import Path

# --- 1. Réglages -------------------------------------------------------------

# Langue des noms : celle de ton client TFT ("fr_FR" si ton jeu est en français).
LANGUE = "en_US"

URL_VERSIONS = "https://ddragon.leagueoflegends.com/api/versions.json"
URL_UNITES = (
    "https://ddragon.leagueoflegends.com/cdn/{version}/data/{langue}/tft-champion.json"
)

DOSSIER_CACHE = Path(__file__).resolve().parent / "cache"
FICHIER_CACHE = DOSSIER_CACHE / "unites.json"

DELAI_RESEAU = 10  # secondes max par requête, pour ne pas bloquer si le réseau rame


# --- 2. Téléchargement -------------------------------------------------------


def _telecharger_json(url):
    """Télécharge une URL et transforme sa réponse JSON en objets Python."""
    with urllib.request.urlopen(url, timeout=DELAI_RESEAU) as reponse:
        return json.load(reponse)


def _version_actuelle():
    """Numéro du dernier patch publié par Riot, par exemple "16.24.1"."""
    versions = _telecharger_json(URL_VERSIONS)
    return versions[0]  # la liste est triée : la plus récente en premier


def _telecharger_unites(version):
    """Télécharge les unités d'un patch : dictionnaire nom -> coût en or (1 à 5)."""
    donnees = _telecharger_json(URL_UNITES.format(version=version, langue=LANGUE))
    # "data" associe un identifiant interne ("DA_Olaf19") à chaque unité.
    unites = {}
    for unite in donnees["data"].values():
        cout = unite.get("tier") or unite.get("cost") or 1
        # Certaines unités ont deux entrées (Akali, par exemple) : on garde le coût max.
        unites[unite["name"]] = max(cout, unites.get(unite["name"], 0))
    return dict(sorted(unites.items()))  # trié par nom, plus lisible dans le cache


# --- 3. Cache ----------------------------------------------------------------


def _lire_cache():
    """Renvoie le contenu du cache, ou None s'il n'existe pas ou est abîmé."""
    try:
        cache = json.loads(FICHIER_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # fichier absent, ou JSON illisible
        return None
    cles_attendues = {"version", "langue", "unites"}
    if not isinstance(cache, dict) or not cles_attendues <= cache.keys():
        return None  # pas le format attendu : on fait comme s'il n'y avait pas de cache
    if not isinstance(cache["unites"], dict):  # ancien format, sans les coûts
        return None
    return cache


def _ecrire_cache(version, unites):
    """Enregistre la liste pour les prochains lancements."""
    DOSSIER_CACHE.mkdir(exist_ok=True)
    contenu = {"version": version, "langue": LANGUE, "unites": unites}
    texte = json.dumps(contenu, ensure_ascii=False, indent=2)  # garde les accents
    FICHIER_CACHE.write_text(texte, encoding="utf-8")


# --- 4. Fonction principale --------------------------------------------------


def charger_unites():
    """Renvoie (unités, numéro du patch). unités : dictionnaire nom -> coût en or.

    1. On demande à Riot le numéro du dernier patch.
    2. Si le cache correspond déjà à ce patch et à la langue, on l'utilise tel quel.
    3. Sinon, on télécharge la nouvelle liste et on met le cache à jour.
    4. Sans connexion, on se rabat sur le cache, même s'il date d'un ancien patch.
    """
    cache = _lire_cache()
    try:
        version = _version_actuelle()
        if cache and cache["version"] == version and cache["langue"] == LANGUE:
            return cache["unites"], version
        unites = _telecharger_unites(version)
        _ecrire_cache(version, unites)
        return unites, version
    except (OSError, ValueError, KeyError) as erreur:
        # OSError : pas de réseau, serveur injoignable, délai dépassé...
        # ValueError / KeyError : réponse inattendue (format changé par Riot).
        if cache:
            print(f"Data Dragon injoignable ({erreur}).")
            print(f"Liste du patch {cache['version']} utilisée (cache).")
            return cache["unites"], cache["version"]
        raise RuntimeError(
            "Impossible de télécharger la liste des unités, et aucun cache n'existe "
            "encore. Vérifie ta connexion internet et relance."
        ) from erreur


if __name__ == "__main__":
    unites, version = charger_unites()
    print(f"Patch {version} : {len(unites)} unités")
    print(", ".join(f"{nom} ({cout})" for nom, cout in unites.items()))
