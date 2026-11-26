"""
Ecoute vocale hors ligne avec Vosk.
Fonctionnement : ecoute continue a bas cout CPU, detecte le wake word
"fia" dans une phrase, puis capture la PROCHAINE phrase distincte comme
commande (separation stricte wake word / commande, plus fiable que
d'extraire un reste de phrase).

Note sur le wake word :
"fia" est le wake word officiel retenu (plutot que "pacifia", que Vosk
ne transcrit jamais correctement car absent de son dictionnaire
francais -- il est systematiquement approxime en "pas si fia", "passez
fia", "fia" seul, etc., qui contiennent tous la syllabe "fia"). "fia"
est volontairement choisi comme mot court et distinct, facile a
declencher. Des que detecte (meme en fin de phrase, meme seul), on
bascule en mode "a l'ecoute" et on attend la PROCHAINE phrase vocale
comme commande -- on n'essaie pas d'extraire un reste de la meme
phrase, trop souvent pollue par le bruit de transcription du wake word
lui-meme.

Sur le buffer audio :
brain.respond() et speaker.say() sont bloquants et durent plusieurs
secondes, pendant lesquelles le micro continue de capter du son en
arriere-plan (callback sounddevice). Sans vidage, cet audio perime
pollue le prochain cycle d'ecoute. On vide la file des qu'on quitte le
mode "awake", et aussi juste apres avoir detecte le wake word (pour ne
pas capter la fin de la phrase de reveil comme debut de commande).
"""

import json
import os
import queue

import sounddevice as sd
from vosk import Model, KaldiRecognizer

WAKE_SYLLABLE = os.getenv("WAKE_WORD", "fia").lower()

SAMPLE_RATE = 16000
DEBUG = os.getenv("PACIFIA_DEBUG", "1") == "1"


class VoiceListener:
    def __init__(self, model_path: str | None = None):
        model_path = model_path or os.getenv("VOSK_MODEL_PATH", "./vosk-model-fr-0.22")
        if not os.path.isdir(model_path):
            raise RuntimeError(
                f"Modele Vosk introuvable a '{model_path}'. "
                "Telecharge-le depuis https://alphacephei.com/vosk/models"
            )
        self.model = Model(model_path)
        self.recognizer = KaldiRecognizer(self.model, SAMPLE_RATE)
        self._audio_queue: queue.Queue = queue.Queue()

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if status and DEBUG:
            print(f"[audio] statut : {status}")
        self._audio_queue.put(bytes(indata))

    def _flush_audio_queue(self) -> None:
        """Vide l'audio accumule pendant un traitement bloquant (brain/speaker)
        ou juste apres la phrase de reveil, pour repartir sur un etat propre."""
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break
        self.recognizer.Reset()

    def _contains_wake_word(self, text: str) -> bool:
        """Vrai si le wake word apparait n'importe ou dans le texte transcrit,
        meme comme fragment d'un mot plus long (ex: "fia" dans "passez fia")."""
        return any(WAKE_SYLLABLE in word for word in text.split())

    def listen_for_command(self, on_wake=None, on_command=None) -> None:
        """
        Boucle d'ecoute bloquante.
        - En veille : on attend une phrase contenant le wake word.
        - Une fois reveille : la PROCHAINE phrase distincte captee est
          transmise telle quelle comme commande (pas d'extraction de reste
          de phrase, qui melangeait trop souvent bruit de wake word et
          debut de commande).
        """
        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            blocksize=8000,
            dtype="int16",
            channels=1,
            callback=self._audio_callback,
        ):
            awake = False
            while True:
                data = self._audio_queue.get()

                if DEBUG:
                    partial = json.loads(self.recognizer.PartialResult())
                    partial_text = partial.get("partial", "")
                    if partial_text:
                        print(f"[vosk partiel] {partial_text}", end="\r")

                if self.recognizer.AcceptWaveform(data):
                    result = json.loads(self.recognizer.Result())
                    text = result.get("text", "").strip().lower()
                    if DEBUG:
                        print(f"\n[vosk final] '{text}'")
                    if not text:
                        continue

                    if not awake:
                        if self._contains_wake_word(text):
                            awake = True
                            self._flush_audio_queue()
                            if on_wake:
                                on_wake()
                    else:
                        if on_command:
                            on_command(text)
                        awake = False
                        self._flush_audio_queue()
