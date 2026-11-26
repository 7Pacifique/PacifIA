"""
PacifIA - Assistant de bureau IA pour Windows 11.
Point d'entree : lance une fenetre pywebview (login, puis interface
principale) pendant que l'ecoute vocale tourne dans un thread separe en
arriere-plan.

Architecture :
- Thread principal : pywebview (obligatoire, le moteur de rendu sous-
  jacent -- WebView2/edgechromium sous Windows -- doit tourner sur le
  thread principal).
- Thread "voice" : VoiceListener.listen_for_command(), boucle bloquante
  qui ecoute en continu ; demarre seulement apres un login reussi (signal
  via threading.Event), pour ne pas solliciter le micro avant que
  l'utilisateur soit authentifie.
- core/app_state.py : etat partage (statut + journal) entre les deux
  threads, protege par un verrou.
- core/ui_api.py : methodes exposees a l'UI (login, statut, commande
  tapee) ; le JS les appelle via window.pywebview.api.
"""

import os
import threading

import webview
from dotenv import load_dotenv

from core.app_state import shared_state, STATE_IDLE, STATE_LISTENING, STATE_THINKING, STATE_SPEAKING
from core.brain import Brain
from core.ui_api import UiApi
from voice.listener import VoiceListener
from voice.speaker import VoiceSpeaker

load_dotenv()

UI_DIR = os.path.join(os.path.dirname(__file__), "ui")

# Signale au thread vocal qu'un login a reussi et qu'il peut demarrer.
_login_event = threading.Event()


def _voice_thread_main(brain: Brain, speaker: VoiceSpeaker) -> None:
    """Boucle d'ecoute vocale, lancee dans son propre thread apres login."""
    _login_event.wait()

    try:
        listener = VoiceListener()
    except RuntimeError as exc:
        shared_state.add_log_entry("system", f"Erreur d'initialisation vocale : {exc}")
        return

    def on_wake() -> None:
        shared_state.set_status(STATE_LISTENING)
        speaker.say("Oui ?")

    def on_command(text: str) -> None:
        shared_state.set_status(STATE_THINKING)
        shared_state.add_log_entry("user", text)
        reply = brain.respond(text)
        shared_state.add_log_entry("assistant", reply)
        shared_state.set_status(STATE_SPEAKING)
        speaker.say(reply)
        shared_state.set_status(STATE_IDLE)

    shared_state.add_log_entry("system", "PacifIA est prete. Dites 'fia' suivi de votre demande.")
    listener.listen_for_command(on_wake=on_wake, on_command=on_command)


class _LoginBridge:
    """
    Enveloppe UiApi pour declencher _login_event des qu'un login reussit,
    sans dupliquer la logique de try_face_login/try_password_login/register_face.
    """

    def __init__(self, ui_api: UiApi):
        self._ui_api = ui_api

    def try_face_login(self) -> dict:
        result = self._ui_api.try_face_login()
        if result.get("success"):
            _login_event.set()
        return result

    def try_password_login(self, password: str) -> dict:
        result = self._ui_api.try_password_login(password)
        if result.get("success"):
            _login_event.set()
        return result

    def register_face(self, name: str) -> dict:
        result = self._ui_api.register_face(name)
        if result.get("success"):
            _login_event.set()
        return result

    def get_status(self) -> str:
        return self._ui_api.get_status()

    def get_log_updates(self, since_index: int) -> list:
        return self._ui_api.get_log_updates(since_index)

    def submit_text_command(self, text: str) -> None:
        return self._ui_api.submit_text_command(text)


def main() -> None:
    brain = Brain()
    speaker = VoiceSpeaker()

    ui_api = UiApi(brain, speaker)
    bridge = _LoginBridge(ui_api)

    voice_thread = threading.Thread(target=_voice_thread_main, args=(brain, speaker), daemon=True)
    voice_thread.start()

    window = webview.create_window(
        "PacifIA",
        os.path.join(UI_DIR, "interface.html"),
        js_api=bridge,
        width=420,
        height=640,
        min_size=(320, 420),
    )
    # edgechromium (WebView2) est le moteur pywebview natif de Windows 11 ;
    # equivalent de gui="gtk" sous Linux.
    webview.start(gui="edgechromium")


if __name__ == "__main__":
    main()
