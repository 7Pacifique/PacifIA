"""
Etat partage entre le thread d'ecoute vocale (arriere-plan) et l'interface
graphique pywebview (thread principal).

Le thread vocal ecrit l'etat (idle/listening/thinking/speaking) et ajoute
des entrees au journal ; l'UI lit cet etat periodiquement (polling cote
JS) pour se mettre a jour sans bloquer ni l'un ni l'autre thread.
Un verrou (threading.Lock) protege les acces concurrents.
"""

import threading
import time

STATE_IDLE = "idle"
STATE_LISTENING = "listening"
STATE_THINKING = "thinking"
STATE_SPEAKING = "speaking"

MAX_LOG_ENTRIES = 200


class AppState:
    def __init__(self):
        self._lock = threading.Lock()
        self._status = STATE_IDLE
        self._log: list[dict] = []

    def set_status(self, status: str) -> None:
        with self._lock:
            self._status = status

    def get_status(self) -> str:
        with self._lock:
            return self._status

    def add_log_entry(self, role: str, text: str) -> None:
        """role : 'user' ou 'assistant' ou 'system'."""
        entry = {"role": role, "text": text, "ts": time.time()}
        with self._lock:
            self._log.append(entry)
            if len(self._log) > MAX_LOG_ENTRIES:
                self._log = self._log[-MAX_LOG_ENTRIES:]

    def get_log(self, since_index: int = 0) -> list[dict]:
        """Retourne les entrees du journal a partir de since_index (pour polling incremental)."""
        with self._lock:
            return list(self._log[since_index:])

    def log_length(self) -> int:
        with self._lock:
            return len(self._log)

    def clear_log(self) -> None:
        with self._lock:
            self._log = []


# Instance unique partagee par tout le processus (thread vocal + UI).
shared_state = AppState()
