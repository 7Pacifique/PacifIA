"""
Controle de VLC via le protocole Remote Control (RC), sous Windows 11.

RC est plus simple et plus fiable que l'interface HTTP : un simple socket
TCP texte, force a chaque lancement par ligne de commande
(--extraintf rc --rc-host ...), independant de toute config enregistree
dans les Preferences de VLC. Aucun mot de passe requis.

Point important : TOUTE instance VLC lancee par PacifIA (que ce soit pour
jouer un fichier precis via music_play_file, ou juste ouvrir le lecteur a
vide via open_app) passe par launch_vlc() ci-dessous, avec RC active dans
les deux cas. apps.py importe launch_vlc() au lieu de dupliquer sa propre
logique de lancement, pour qu'aucune instance VLC ne se retrouve sans
canal RC actif.

Localisation de VLC sous Windows : l'installeur VLC n'ajoute pas toujours
vlc.exe au PATH systeme (contrairement a apt sous Linux), donc
shutil.which("vlc") echoue souvent meme quand VLC est bien installe. On
teste d'abord le PATH, puis les emplacements d'installation standard.

Limite a connaitre : comme pour HTTP, un seul canal RC peut ecouter sur
un port donne a la fois. Si une instance VLC tourne deja avec RC actif,
on reutilise ce canal (commandes RC) plutot que d'en relancer une autre.
"""

import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import psutil

from tools.files import find_files_by_exact_name
from tools.registry import register_tool

VLC_RC_HOST = os.getenv("VLC_RC_HOST", "localhost")
VLC_RC_PORT = int(os.getenv("VLC_RC_PORT", "4212"))
RC_TIMEOUT = 2.0
VLC_STARTUP_TIMEOUT = 30

# Emplacements d'installation standard de VLC sous Windows, utilises en
# repli si vlc.exe n'est pas trouve dans le PATH.
_DEFAULT_VLC_PATHS = [
    r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
]
_AUDIO_EXTENSIONS = {
    ".aac",
    ".aif",
    ".aiff",
    ".alac",
    ".amr",
    ".ape",
    ".au",
    ".flac",
    ".m4a",
    ".m4b",
    ".mp3",
    ".oga",
    ".ogg",
    ".opus",
    ".wav",
    ".wma",
}
_PLAYLIST_EXTENSIONS = {".asx", ".m3u", ".m3u8", ".pls", ".wpl", ".xspf"}
_VLC_NUMERIC_STATES = {3: "playing", 4: "paused", 5: "stopped"}


def _find_vlc_binary() -> str | None:
    found = shutil.which("vlc") or shutil.which("vlc.exe")
    if found:
        return found
    for candidate in _DEFAULT_VLC_PATHS:
        if os.path.isfile(candidate):
            return candidate
    return None


def _rc_send(command: str) -> str:
    """
    Envoie une commande texte RC a VLC via son socket TCP et retourne la
    reponse brute (ou une chaine d'erreur prefixee "error:").
    """
    try:
        with socket.create_connection((VLC_RC_HOST, VLC_RC_PORT), timeout=RC_TIMEOUT) as sock:
            sock.sendall((command + "\n").encode("utf-8"))
            sock.settimeout(RC_TIMEOUT)
            try:
                response = sock.recv(4096).decode("utf-8", errors="ignore")
            except socket.timeout:
                response = ""
            return response.strip() or "ok"
    except OSError as exc:
        return f"error:{exc}"


def _rc_responds() -> bool:
    """Teste si le canal RC de VLC repond deja (evite de relancer une instance)."""
    try:
        with socket.create_connection((VLC_RC_HOST, VLC_RC_PORT), timeout=1):
            return True
    except OSError:
        return False


def _vlc_process_running() -> bool:
    for process in psutil.process_iter(["name"]):
        try:
            if (process.info["name"] or "").casefold() in {"vlc", "vlc.exe"}:
                return True
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    return False


def _is_audio_target(target: Path) -> bool:
    if target.is_dir():
        return any(
            item.is_file() and item.suffix.casefold() in _AUDIO_EXTENSIONS
            for item in target.rglob("*")
        )
    return target.suffix.casefold() in _AUDIO_EXTENSIONS | _PLAYLIST_EXTENSIONS


def launch_vlc(target: Path | None = None) -> str:
    """
    Lance une instance VLC avec le canal RC actif, ou reutilise une
    instance existante si son canal RC repond deja.

    target : fichier/dossier/playlist a charger au demarrage, ou None pour
    ouvrir VLC a vide (cas "ouvre VLC" sans contenu precis).

    C'est le SEUL point de lancement de VLC dans tout le projet : apps.py
    (open_app) et music_play_file() appellent tous les deux cette fonction,
    pour garantir qu'aucune instance VLC lancee par PacifIA ne se retrouve
    sans canal RC actif.
    """
    if _rc_responds():
        if target is not None:
            result = _rc_send(f"add {target.resolve().as_uri()}")
            if result.startswith("error:"):
                return f"VLC injoignable malgre un canal RC actif ({result})."
            return f"Lecture lancee dans VLC (instance existante) : {target}"
        return "VLC est deja ouvert."

    if _vlc_process_running():
        return (
            "VLC est deja ouvert, mais son interface de controle a distance "
            "n'est pas active. Je n'ouvre pas de deuxieme instance. Active "
            "l'interface RC dans VLC ou ouvre VLC depuis PacifIA."
        )

    vlc_binary = _find_vlc_binary()
    if not vlc_binary:
        return (
            "VLC est introuvable (ni dans le PATH, ni dans les emplacements "
            "d'installation standard). Verifie que VLC est installe."
        )

    args = [vlc_binary]
    if target is not None:
        args.append(str(target))
    args += [
        "--extraintf",
        "rc",
        "--rc-host",
        f"{VLC_RC_HOST}:{VLC_RC_PORT}",
        "--rc-quiet",
    ]

    try:
        with tempfile.TemporaryFile(mode="w+t") as error_output:
            process = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=error_output,
            )

            deadline = time.monotonic() + VLC_STARTUP_TIMEOUT
            while time.monotonic() < deadline:
                if _rc_responds():
                    if target is not None:
                        return f"Lecture lancee dans VLC : {target}"
                    return "VLC est ouvert."
                returncode = process.poll()
                if returncode is not None:
                    error_output.seek(0)
                    details = error_output.read().strip()
                    return (
                        f"VLC s'est ferme avant de confirmer le demarrage "
                        f"(code {returncode})."
                        + (f" Details : {details}" if details else "")
                    )
                time.sleep(0.5)

            error_output.seek(0)
            details = error_output.read().strip()
            suffix = f" de '{target}'" if target is not None else ""
            return (
                f"VLC n'a pas confirme le demarrage{suffix} apres "
                f"{VLC_STARTUP_TIMEOUT} secondes."
                + (f" Details : {details}" if details else "")
            )
    except FileNotFoundError:
        return "VLC n'est pas installe ou introuvable dans le PATH."


def music_play_file(path: str) -> str:
    """
    Lance VLC (ou reutilise l'instance existante) et joue directement le
    fichier, dossier ou playlist indique.
    A utiliser pour toute demande du type "joue/lance/ouvre [fichier audio]".
    """
    target = Path(path).expanduser()
    if not target.exists():
        if target.name != path:
            return f"'{path}' n'existe pas. Verifie le chemin exact."
        try:
            matches = find_files_by_exact_name(path)
        except OSError as exc:
            return f"Impossible de rechercher '{path}' dans le dossier personnel : {exc}"
        if not matches:
            return (
                f"Aucun fichier audio ou playlist nomme exactement '{path}' "
                "n'a ete trouve dans le dossier personnel."
            )
        try:
            matches = [match for match in matches if _is_audio_target(match)]
        except OSError as exc:
            return f"Impossible de verifier les fichiers correspondant a '{path}' : {exc}"
        if not matches:
            return f"'{path}' ne correspond a aucun format audio ou playlist pris en charge."
        if len(matches) > 1:
            return (
                f"Plusieurs fichiers correspondent a '{path}' :\n"
                + "\n".join(str(match) for match in matches)
            )
        target = matches[0]

    try:
        if not _is_audio_target(target):
            return (
                f"'{path}' n'est pas un fichier audio ou une playlist prise en charge. "
                "Je ne l'ai pas ouvert dans VLC."
            )
    except OSError as exc:
        return f"Impossible de verifier le fichier '{path}' : {exc}"

    return launch_vlc(target)


def _get_vlc_playback_state() -> tuple[str | None, str | None]:
    if not _rc_responds():
        return None, "VLC ne repond pas sur son interface de controle a distance."

    status = _rc_send("status")
    if status.startswith("error:"):
        return None, f"Impossible de lire l'etat de VLC ({status})."
    match = re.search(r"\bstate\s*:?\s*(playing|paused|stopped)\b", status, re.IGNORECASE)
    if match:
        return match.group(1).casefold(), None

    numeric_match = re.search(r"\bplay\s+state\s*:?\s*(\d+)\b", status, re.IGNORECASE)
    if numeric_match:
        state = _VLC_NUMERIC_STATES.get(int(numeric_match.group(1)))
        if state:
            return state, None

    return None, "VLC repond, mais son etat de lecture est indeterminable."


def music_pause() -> str:
    state, error = _get_vlc_playback_state()
    if error:
        return f"{error} Aucune nouvelle instance n'a ete ouverte."
    if state == "paused":
        return "La lecture est deja en pause dans VLC."
    if state == "stopped":
        return "VLC est deja arrete."

    result = _rc_send("pause")
    return (
        "Lecture mise en pause dans VLC."
        if not result.startswith("error:")
        else f"Impossible de mettre VLC en pause ({result})."
    )


def music_play_pause() -> str:
    result = _rc_send("pause")
    return "Lecture/pause basculee." if not result.startswith("error:") else f"VLC injoignable ({result})."


def music_resume() -> str:
    state, error = _get_vlc_playback_state()
    if error:
        return f"{error} Aucune nouvelle instance n'a ete ouverte."
    if state == "playing":
        return "La lecture est deja en cours dans VLC."
    if state == "stopped":
        return "VLC est arrete ; aucune lecture en pause n'est a reprendre."

    result = _rc_send("play")
    return (
        "Lecture relancee dans VLC."
        if not result.startswith("error:")
        else f"Impossible de relancer VLC ({result})."
    )


def music_next() -> str:
    result = _rc_send("next")
    return "Morceau suivant." if not result.startswith("error:") else f"VLC injoignable ({result})."


def music_previous() -> str:
    result = _rc_send("prev")
    return "Morceau precedent." if not result.startswith("error:") else f"VLC injoignable ({result})."


def music_set_volume(level: int) -> str:
    """level : volume entre 0 et 100 (RC utilise une echelle 0-256 environ, 256 = 100%)."""
    rc_volume = int(max(0, min(level, 100)) * 2.56)
    result = _rc_send(f"volume {rc_volume}")
    return f"Volume regle a {level}%." if not result.startswith("error:") else f"VLC injoignable ({result})."


def music_toggle_shuffle() -> str:
    result = _rc_send("random")
    return "Lecture aleatoire basculee." if not result.startswith("error:") else f"VLC injoignable ({result})."


def music_toggle_loop() -> str:
    result = _rc_send("loop")
    return "Boucle basculee." if not result.startswith("error:") else f"VLC injoignable ({result})."


def music_stop() -> str:
    result = _rc_send("stop")
    return "Lecture arretee." if not result.startswith("error:") else f"VLC injoignable ({result})."


register_tool(
    name="music_play_file",
    description=(
        "Lance VLC et joue un fichier audio, un dossier contenant de l'audio ou une playlist audio. "
        "Les fichiers non audio ou formats inconnus sont refuses. "
        "A utiliser des qu'il s'agit de JOUER/LANCER/OUVRIR un contenu audio precis, "
        "jamais open_url ou web_search pour un fichier local. Si l'utilisateur donne un nom "
        "de fichier sans chemin, le passer tel quel : l'outil cherche une correspondance "
        "exacte dans son dossier personnel (le nom sans extension est aussi accepte). "
        "Ne pas remplacer par une recherche partielle."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Chemin du fichier, dossier ou playlist a lire (ex: ~/Musique/ma_playlist.m3u).",
            }
        },
        "required": ["path"],
    },
    handler=music_play_file,
)

register_tool(
    name="music_pause",
    description="Met en pause une lecture VLC en cours sans la relancer si elle est deja en pause.",
    parameters={"type": "object", "properties": {}},
    handler=music_pause,
)

register_tool(
    name="music_play_pause",
    description="Bascule lecture/pause d'une instance VLC deja lancee.",
    parameters={"type": "object", "properties": {}},
    handler=music_play_pause,
)

register_tool(
    name="music_resume",
    description=(
        "Reprend la lecture en pause dans l'instance VLC existante. Verifie d'abord "
        "son etat et ne lance jamais une nouvelle instance."
    ),
    parameters={"type": "object", "properties": {}},
    handler=music_resume,
)

register_tool(
    name="music_next",
    description="Passe au morceau suivant dans VLC.",
    parameters={"type": "object", "properties": {}},
    handler=music_next,
)

register_tool(
    name="music_previous",
    description="Revient au morceau precedent dans VLC.",
    parameters={"type": "object", "properties": {}},
    handler=music_previous,
)

register_tool(
    name="music_set_volume",
    description="Regle le volume de VLC entre 0 et 100.",
    parameters={
        "type": "object",
        "properties": {
            "level": {"type": "integer", "description": "Niveau de volume entre 0 et 100."}
        },
        "required": ["level"],
    },
    handler=music_set_volume,
)

register_tool(
    name="music_toggle_shuffle",
    description="Active ou desactive la lecture aleatoire dans VLC.",
    parameters={"type": "object", "properties": {}},
    handler=music_toggle_shuffle,
)

register_tool(
    name="music_toggle_loop",
    description="Active ou desactive la boucle de lecture dans VLC.",
    parameters={"type": "object", "properties": {}},
    handler=music_toggle_loop,
)

register_tool(
    name="music_stop",
    description="Arrete completement la lecture dans VLC.",
    parameters={"type": "object", "properties": {}},
    handler=music_stop,
)
