"""
Mini-console à l'écran : une petite fenêtre transparente, toujours au premier plan,
qui affiche les dernières lignes du lecteur. Plus besoin d'Alt+Tab pour les lire.

Sous Windows, la fenêtre est "traversable" : les clics passent à travers, jusqu'au
jeu. Elle ne prend donc jamais le focus, et le jeu ne passe pas en arrière-plan.

Pour la déplacer : Ctrl+Shift+M. Elle s'encadre en jaune et devient attrapable :
fais-la glisser à la souris, puis Ctrl+Shift+M pour la reverrouiller. Sa position
est retenue dans cache/overlay_position.json.

Test rapide : python overlay.py  -> affiche des lignes d'exemple pendant 20 secondes.

Pourquoi une file (queue.Queue), encore ?
Tkinter (la bibliothèque de fenêtres de Python) n'aime pas qu'on le touche depuis
plusieurs threads : seul le thread qui a créé la fenêtre doit la modifier. Le
lecteur, qui tourne dans un autre thread, dépose donc ses lignes dans une file, et
la fenêtre vient les y chercher elle-même, toutes les 100 ms.
"""

import json
import queue
import signal
import sys
import tkinter as tk
import tkinter.font
from collections import deque
from pathlib import Path

# --- Réglages ----------------------------------------------------------------

# Coin haut gauche de la fenêtre, en pixels depuis le haut gauche de l'écran.
# Par défaut : en haut à gauche, au-dessus du panneau des traits. Une fois la fenêtre
# déplacée (Ctrl+Shift+M), c'est la position retenue dans FICHIER_POSITION qui compte.
POSITION_PAR_DEFAUT = (10, 45)
FICHIER_POSITION = Path(__file__).resolve().parent / "cache" / "overlay_position.json"
RACCOURCI_DEPLACEMENT = ("CTRL", "SHIFT", "M")  # touches à presser ensemble

LARGEUR = 700  # en pixels
NB_LIGNES = 12  # lignes visibles
OPACITE = 0.85  # 1 = opaque. Mets 1 si la fenêtre n'apparaît pas par-dessus le jeu.
POLICE = ("Consolas", 10)  # police à chasse fixe, présente sur tous les Windows
FOND = "#101418"
COULEURS = {  # couleur du texte selon le début de la ligne
    "⚠": "#ffb347",  # pivot : orange
    "Achat": "#7ee787",  # achat : vert
    "Ajouté": "#7ee787",
    "──": "#6e7681",  # séparateur de round : gris
    "[": "#e6edf3",  # ligne du shop : blanc
}
COULEUR_DEFAUT = "#c9d1d9"
COULEUR_DEPLACEMENT = "#f2cc60"  # cadre et bandeau en mode déplacement : jaune

# Codes Windows ("virtual-key codes") des touches spéciales.
# Les lettres et les chiffres ont pour code leur caractère majuscule : ord("M").
CODES_TOUCHES = {"CTRL": 0x11, "SHIFT": 0x10, "ALT": 0x12}


class Overlay:
    def __init__(self):
        # Lignes déposées par le lecteur, depuis n'importe quel thread.
        self.file = queue.Queue()
        # Dernières lignes affichées : au-delà de NB_LIGNES, les plus vieilles sortent.
        self.lignes = deque(maxlen=NB_LIGNES)
        self.racine = None  # la fenêtre Tkinter, créée dans lancer()
        self.deplacement = False  # True pendant le mode déplacement
        self.raccourci_enfonce = False  # état du raccourci au dernier coup d'œil
        self.decalage = (0, 0)  # où on a attrapé la fenêtre, pour le glisser

    def ecrire(self, texte):
        """Ajoute une ligne. Utilisable depuis n'importe quel thread."""
        self.file.put(texte)

    def fermer(self):
        """Demande la fermeture. Utilisable depuis n'importe quel thread."""
        self.file.put(None)  # None = signal de fin, traité par _relever()

    # --- Ce qui suit tourne dans le thread de la fenêtre --------------------

    def lancer(self):
        """Crée la fenêtre et la fait vivre. Bloque jusqu'à sa fermeture."""
        self.racine = tk.Tk()
        self.racine.overrideredirect(True)  # pas de bordure ni de barre de titre
        self.racine.attributes("-topmost", True)  # toujours au premier plan
        self.racine.attributes("-alpha", OPACITE)  # transparence

        # Hauteur d'une ligne dans cette police, mesurée par Tkinter lui-même.
        hauteur_ligne = tkinter.font.Font(font=POLICE).metrics("linespace")
        hauteur = NB_LIGNES * hauteur_ligne + 12  # + les marges
        x, y = charger_position()
        self.racine.geometry(f"{LARGEUR}x{hauteur}+{x}+{y}")
        # Un cadre de 2 px, invisible (couleur du fond), qui passe au jaune en déplacement.
        self.racine.configure(bg=FOND, highlightthickness=2, highlightbackground=FOND)

        # Bandeau affiché seulement en mode déplacement.
        raccourci = "+".join(t.capitalize() for t in RACCOURCI_DEPLACEMENT)
        self.bandeau = tk.Label(
            self.racine,
            text=f"Fais-moi glisser à la souris, puis {raccourci} pour valider",
            bg=COULEUR_DEPLACEMENT,
            fg="#000000",
            font=POLICE,
        )

        # Un widget Text plutôt qu'un Label : il permet une couleur par ligne.
        self.texte = tk.Text(
            self.racine,
            bg=FOND,
            fg=COULEUR_DEFAUT,
            font=POLICE,
            wrap="word",  # les lignes trop longues passent à la ligne
            borderwidth=0,
            highlightthickness=0,
            padx=6,
            pady=6,
        )
        self.texte.pack(fill="both", expand=True)
        for debut, couleur in COULEURS.items():
            self.texte.tag_configure(debut, foreground=couleur)

        # Glisser-déposer : on note où on a cliqué, puis on suit la souris.
        for widget in (self.racine, self.texte, self.bandeau):
            widget.bind("<ButtonPress-1>", self._debut_glisser)
            widget.bind("<B1-Motion>", self._glisser)

        self.racine.update_idletasks()  # la fenêtre doit exister avant l'étape suivante
        regler_style_windows(self.racine, traversable=True)

        # Ctrl+C dans la console ferme la fenêtre proprement.
        signal.signal(signal.SIGINT, lambda *_: self.racine.quit())

        self._relever()
        self._rester_devant()
        self._surveiller_raccourci()
        self.racine.mainloop()  # boucle de la fenêtre : tourne jusqu'à quit()
        self.racine.destroy()

    def _relever(self):
        """Vide la file des nouvelles lignes, met à jour l'affichage, et se reprogramme."""
        nouvelles = False
        while True:
            try:
                ligne = self.file.get_nowait()
            except queue.Empty:
                break
            if ligne is None:  # demande de fermeture
                self.racine.quit()
                return
            self.lignes.append(ligne)
            nouvelles = True
        if nouvelles:
            self._redessiner()
        # after() : Tkinter rappellera cette fonction dans 100 ms, depuis son propre thread.
        self.racine.after(100, self._relever)

    def _redessiner(self):
        self.texte.configure(state="normal")  # déverrouille le texte pour le modifier
        self.texte.delete("1.0", "end")
        for ligne in self.lignes:
            tag = next((d for d in COULEURS if ligne.lstrip().startswith(d)), None)
            if ligne.startswith("    "):  # retrait plus petit : la place est comptée
                ligne = "  " + ligne[4:]
            self.texte.insert("end", ligne + "\n", tag)
        self.texte.see("end")  # montre toujours les dernières lignes
        self.texte.configure(state="disabled")  # reverrouille : pas de saisie possible

    def _rester_devant(self):
        """Certains jeux repassent devant : on réaffirme le premier plan chaque seconde."""
        self.racine.attributes("-topmost", True)
        self.racine.after(1000, self._rester_devant)

    # --- Mode déplacement -------------------------------------------------

    def _surveiller_raccourci(self):
        """Regarde 20 fois par seconde si le raccourci vient d'être pressé."""
        enfonce = touches_enfoncees(RACCOURCI_DEPLACEMENT)
        # On réagit au moment où on appuie, pas tant qu'on garde appuyé.
        if enfonce and not self.raccourci_enfonce:
            self.basculer_deplacement()
        self.raccourci_enfonce = enfonce
        self.racine.after(50, self._surveiller_raccourci)

    def basculer_deplacement(self):
        """Entre dans le mode déplacement, ou en sort (et retient la position)."""
        self.deplacement = not self.deplacement
        if self.deplacement:
            self.bandeau.pack(fill="x", before=self.texte)
            self.racine.configure(highlightbackground=COULEUR_DEPLACEMENT)
            self.texte.configure(cursor="fleur")  # curseur en forme de flèches
        else:
            self.bandeau.pack_forget()
            self.racine.configure(highlightbackground=FOND)
            self.texte.configure(cursor="")
            sauver_position(self.racine.winfo_x(), self.racine.winfo_y())
        # En déplacement, la fenêtre doit recevoir les clics ; sinon, les laisser passer.
        regler_style_windows(self.racine, traversable=not self.deplacement)

    def _debut_glisser(self, evenement):
        # x_root, y_root : position de la souris sur l'écran.
        self.decalage = (
            evenement.x_root - self.racine.winfo_x(),
            evenement.y_root - self.racine.winfo_y(),
        )

    def _glisser(self, evenement):
        if not self.deplacement:
            return
        x = evenement.x_root - self.decalage[0]
        y = evenement.y_root - self.decalage[1]
        self.racine.geometry(f"+{x}+{y}")  # "+x+y" : déplace sans changer la taille


def charger_position():
    """Position retenue lors du dernier déplacement, ou la position par défaut."""
    try:
        position = json.loads(FICHIER_POSITION.read_text(encoding="utf-8"))
        return int(position["x"]), int(position["y"])
    except (OSError, ValueError, KeyError, TypeError):  # pas de fichier, ou abîmé
        return POSITION_PAR_DEFAUT


def sauver_position(x, y):
    """Retient la position de la fenêtre pour les prochains lancements."""
    FICHIER_POSITION.parent.mkdir(exist_ok=True)
    FICHIER_POSITION.write_text(json.dumps({"x": x, "y": y}), encoding="utf-8")


def touches_enfoncees(touches):
    """True si toutes ces touches sont enfoncées en ce moment (Windows seulement).

    GetAsyncKeyState lit simplement l'état du clavier, comme le push-to-talk de
    Discord : rien n'est intercepté ni simulé.
    """
    if sys.platform != "win32":
        return False
    import ctypes  # accès aux fonctions de Windows ; importé ici car Windows seulement

    etat = ctypes.windll.user32.GetAsyncKeyState
    # Le bit 0x8000 de la réponse vaut 1 si la touche est enfoncée.
    return all(etat(code_touche(t)) & 0x8000 for t in touches)


def code_touche(touche):
    """Code Windows d'une touche : "CTRL" -> 0x11, "M" -> 77 (le code de "M")."""
    if touche in CODES_TOUCHES:
        return CODES_TOUCHES[touche]
    # Attention : CODES_TOUCHES.get(touche, ord(touche)) calculerait ord("CTRL")
    # même quand la touche est dans le dictionnaire, et planterait.
    return ord(touche.upper())


def regler_style_windows(fenetre, traversable):
    """Sous Windows : la fenêtre ne prend jamais le focus, et laisse passer les clics
    si traversable vaut True."""
    if sys.platform != "win32":
        return
    import ctypes

    user32 = ctypes.windll.user32
    GWL_EXSTYLE = -20  # "style étendu" de la fenêtre
    WS_EX_LAYERED = 0x00080000  # fenêtre transparente
    WS_EX_TRANSPARENT = 0x00000020  # les clics passent à travers
    WS_EX_TOOLWINDOW = 0x00000080  # absente de la barre des tâches et d'Alt+Tab
    WS_EX_NOACTIVATE = 0x08000000  # ne prend jamais le focus

    # Tkinter donne l'identifiant de sa zone de dessin ; la vraie fenêtre est son parent.
    hwnd = user32.GetParent(fenetre.winfo_id())
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if traversable:
        style |= WS_EX_TRANSPARENT  # met ce "bit" du style à 1
    else:
        style &= ~WS_EX_TRANSPARENT  # met ce "bit" à 0
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


if __name__ == "__main__":
    import threading
    import time

    overlay = Overlay()

    def demo():
        exemples = [
            "Démo : Ctrl+Shift+M pour déplacer la fenêtre",
            "──────── 2-1 ────────",
            "[2-1] [215 ms] *Kayn* | Lillia | Katarina | *Kayn* | Varus",
            "    Achat : Kayn (2 exemplaires)",
            "    Compos : Slayer Viego 38 % · Bodyguard Jax 17 % · Renegade Qiyana 11 %",
            "    → Slayer Viego : tu as Kayn ×2, Katarina · il manque Camille, Viego, Amumu",
            "──────── 3-2 ────────",
            "    ⚠ Pivot possible vers Prodigy Malzahar : tu as Malzahar",
        ]
        for ligne in exemples:
            overlay.ecrire(ligne)
            time.sleep(1)
        time.sleep(12)
        overlay.fermer()

    threading.Thread(target=demo, daemon=True).start()
    overlay.lancer()
