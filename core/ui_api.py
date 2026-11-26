"""
API exposee a l'interface pywebview : chaque methode publique de cette
classe devient appelable depuis le JS via window.pywebview.api.<methode>().

Cette classe ne contient aucune logique metier : elle delegue a
auth/face_auth.py, core/brain.py et core/app_state.py. Son role est
uniquement de traduire les appels JS (synchrones, un seul argument a la
fois dans un format JSON-compatible) vers le code Python existant, et
inversement (retourner des dicts serialisables en JSON).

Reconnaissance faciale : DESACTIVEE pour l'instant (mediapipe n'a pas de
wheel compatible Python 3.13, voir requirements.txt). L'import de
auth.face_auth est tente mais tolere son absence : si le module ou ses
dependances (cv2, mediapipe) ne sont pas installes, try_face_login et
register_face renvoient directement un echec explicite au lieu de faire
planter tout le programme au demarrage. Login par mot de passe
uniquement tant que ce n'est pas reactive.
"""

import os
import threading

try:
    from auth.face_auth import authenticate, register_face as _register_face
    _FACE_AUTH_AVAILABLE = True
except ImportError:
    _FACE_AUTH_AVAILABLE = False

from core.app_state import shared_state, STATE_IDLE, STATE_THINKING, STATE_SPEAKING


class UiApi:
    def __init__(self, brain, speaker):
        self.brain = brain
        self.speaker = speaker

    # --- Login ---

    def try_face_login(self) -> dict:
        if not _FACE_AUTH_AVAILABLE:
            return {
                "success": False,
                "message": "Reconnaissance faciale desactivee pour l'instant. Utilisez le mot de passe.",
            }
        result = authenticate()
        if result.startswith("authentifie"):
            return {"success": True}
        if "aucun visage enregistre" in result:
            return {"success": False, "no_face_registered": True}
        return {"success": False, "message": "Visage non reconnu."}

    def try_password_login(self, password: str) -> dict:
        admin_password = os.getenv("ADMIN_PASSWORD", "")
        if not admin_password:
            return {"success": False, "message": "Aucun mot de passe administrateur configure."}
        if password == admin_password:
            return {"success": True}
        return {"success": False, "message": "Mot de passe incorrect."}

    def register_face(self, name: str) -> dict:
        if not _FACE_AUTH_AVAILABLE:
            return {
                "success": False,
                "message": "Reconnaissance faciale desactivee pour l'instant.",
            }
        message = _register_face(name)
        success = "enregistre" in message.casefold()
        return {"success": success, "message": message}

    # --- Etat / journal (polling) ---

    def get_status(self) -> str:
        return shared_state.get_status()

    def get_log_updates(self, since_index: int) -> list[dict]:
        return shared_state.get_log(since_index)

    # --- Commande tapee au clavier ---

    def submit_text_command(self, text: str) -> None:
        """
        Traite une commande tapee, dans un thread separe pour ne jamais
        bloquer l'appel JS (pywebview attend la fin de cette methode avant
        de rendre la main au JS, donc tout traitement long doit etre
        delegue a un thread).
        """
        threading.Thread(target=self._process_command, args=(text,), daemon=True).start()

    def _process_command(self, text: str) -> None:
        shared_state.set_status(STATE_THINKING)
        reply = self.brain.respond(text)
        shared_state.add_log_entry("assistant", reply)
        shared_state.set_status(STATE_SPEAKING)
        self.speaker.say(reply)
        shared_state.set_status(STATE_IDLE)
