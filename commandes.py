"""
Commandes tapées dans la console pendant que le lecteur tourne.

Le lecteur ne voit que le shop : une unité gagnée sur les monstres, au carrousel
ou donnée au début de la partie lui échappe, comme une unité vendue. Ces commandes
permettent de corriger l'inventaire à la main :

    +galio      ajoute un Galio (aussi : "galio" tout court)
    +galio 3    ajoute trois Galio
    -galio      retire un Galio (vendu)
    inv         affiche ton inventaire
    reset       nouvelle partie : vide l'inventaire

Pourquoi un thread ?
input() bloque tant que tu n'as pas tapé Entrée. Si la boucle principale
l'appelait, elle s'arrêterait de lire le shop en attendant. On lance donc input()
dans un second fil d'exécution (un "thread") qui ne fait que ça : attendre tes
commandes.

Pourquoi une file (queue.Queue) ?
Le thread des commandes ne touche jamais lui-même à l'inventaire : il dépose
chaque commande dans une file, et c'est la boucle principale qui les applique, à
un moment où elle ne fait rien d'autre. Ainsi, deux threads ne modifient jamais
les mêmes données en même temps (ce qu'on appelle une "race condition"). Une
Queue est faite pour ça : on peut y déposer d'un côté et y piocher de l'autre
sans risque.
"""

import difflib
import queue
import re
import threading

from suivi import etoiles

AIDE = "Commandes : +unité [nombre], -unité [nombre], inv, reset"


def demarrer_ecoute():
    """Lance le thread qui écoute la console. Renvoie la file où arrivent les commandes."""
    file = queue.Queue()

    def ecouter():
        # Cette fonction tourne dans le second thread, en boucle.
        while True:
            try:
                ligne = input()  # bloque ce thread-ci seulement
            except EOFError:  # console fermée : plus rien à écouter
                return
            if ligne.strip():
                file.put(ligne.strip())  # on dépose, la boucle principale piochera

    # daemon=True : ce thread s'arrête tout seul quand le programme principal se termine.
    threading.Thread(target=ecouter, daemon=True).start()
    return file


def commandes_en_attente(file):
    """Pioche toutes les commandes déposées depuis le dernier passage, sans attendre."""
    commandes = []
    while True:
        try:
            commandes.append(file.get_nowait())  # get_nowait : ne bloque pas si vide
        except queue.Empty:
            return commandes


def trouver_nom(texte, noms):
    """Retrouve le nom exact d'une unité à partir de ce que tu as tapé ("ksante" -> "K'Sante")."""

    def simplifier(nom):
        # Sans majuscules ni ponctuation, pour que "ksante" trouve "K'Sante".
        return re.sub(r"[^a-z0-9]", "", nom.lower())

    par_forme_simple = {simplifier(n): n for n in noms}
    proches = difflib.get_close_matches(
        simplifier(texte), par_forme_simple, n=1, cutoff=0.7
    )
    return par_forme_simple[proches[0]] if proches else None


def executer(commande, suivi, noms):
    """Applique une commande au suivi de partie. Renvoie le message à afficher."""
    if commande.lower() == "inv":
        if not suivi.inventaire:
            return "Inventaire vide."
        return "Inventaire : " + ", ".join(
            suivi.decrire(u) for u in sorted(suivi.inventaire)
        )
    if commande.lower() == "reset":
        suivi.__init__()
        return "Inventaire remis à zéro."

    # "+galio 3" -> signe "+", nom "galio", nombre "3" (signe et nombre facultatifs).
    morceaux = re.fullmatch(r"([+-]?)\s*(.+?)(?:\s+(\d+))?", commande)
    signe, texte, nombre = morceaux.groups()
    unite = trouver_nom(texte, noms)
    if unite is None:
        return f"Unité inconnue : {texte!r}. {AIDE}"
    nombre = int(nombre or 1)

    if signe == "-":
        retire = min(nombre, suivi.inventaire[unite])
        suivi.inventaire[unite] -= retire
        if suivi.inventaire[unite] <= 0:
            del suivi.inventaire[unite]
        return f"Retiré : {retire} {unite}. Il en reste {suivi.inventaire[unite]}."

    suivi.inventaire[unite] += nombre
    copies = suivi.inventaire[unite]
    message = f"Ajouté : {suivi.decrire(unite)}"
    if etoiles(copies) > etoiles(copies - nombre):
        message += f" → passage en {etoiles(copies)}★ !"
    return message
