"""
Synthese vocale francaise via Kokoro (TTS neuronal, paquet pip "kokoro"),
voix ff_siwis : naturelle, chaleureuse, feminine, conversationnelle.

Remplace l'ancien backend pyttsx3/espeak-ng/MBROLA, juge moins naturel a
l'usage. L'interface publique (VoiceSpeaker().say(text)) reste identique :
aucun autre fichier du projet n'a besoin d'etre modifie.

Prerequis :
    pip install kokoro
    (modele et voix ff_siwis telecharges automatiquement au premier
    appel par la bibliotheque, si pas deja en cache local)

Fonctionnement :
Kokoro.KPipeline genere l'audio par segments (un generateur de tuples
(texte_segment, phonemes, tenseur_audio)) plutot qu'en un seul bloc ; on
concatene les segments et on joue le resultat via sounddevice, deja une
dependance du projet pour la capture micro, donc aucune nouvelle
dependance audio necessaire pour la lecture.
"""

import os
import re

import espeakng_loader
import numpy as np
import sounddevice as sd
from kokoro import KPipeline
from phonemizer.backend.espeak.wrapper import EspeakWrapper

DEFAULT_VOICE = "ff_siwis"
DEFAULT_SPEED = 0.95
MAX_TTS_CHUNK_CHARS = 180
LANG_CODE = "f"  # francais, convention Kokoro (ISO 639-1 en lettre unique)
SAMPLE_RATE = 24000  # frequence native des modeles Kokoro


def _split_tts_text(text: str) -> list[str]:
    chunks = []
    for paragraph in text.splitlines():
        sentences = re.split(r"(?<=[.!?])\s+", " ".join(paragraph.split()))
        current = ""
        for sentence in sentences:
            if not sentence:
                continue
            words = sentence.split()
            for word in words:
                if len(word) > MAX_TTS_CHUNK_CHARS:
                    if current:
                        chunks.append(current)
                        current = ""
                    chunks.extend(
                        word[index : index + MAX_TTS_CHUNK_CHARS]
                        for index in range(0, len(word), MAX_TTS_CHUNK_CHARS)
                    )
                elif current and len(current) + len(word) + 1 > MAX_TTS_CHUNK_CHARS:
                    chunks.append(current)
                    current = word
                else:
                    current = f"{current} {word}".strip()
            if current:
                chunks.append(current)
                current = ""
    return chunks


class VoiceSpeaker:
    def __init__(self):
        self.voice = os.getenv("KOKORO_VOICE", DEFAULT_VOICE)
        self.speed = float(os.getenv("KOKORO_SPEED", str(DEFAULT_SPEED)))
        if self.speed <= 0:
            raise ValueError("KOKORO_SPEED doit etre superieur a 0.")

        # Le G2P francais utilise eSpeak ; charger sa bibliotheque embarquee.
        EspeakWrapper.set_library(espeakng_loader.get_library_path())
        EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
        self.pipeline = KPipeline(lang_code=LANG_CODE)
        list(self.pipeline(" ", voice=self.voice, speed=self.speed))

    def say(self, text: str) -> None:
        if not text or not text.strip():
            return
        chunks = _split_tts_text(text)
        segments = self.pipeline("\n".join(chunks), voice=self.voice, speed=self.speed)
        audio_chunks = [audio for _, _, audio in segments if audio is not None]
        if not audio_chunks:
            return
        full_audio = np.concatenate([chunk.numpy() if hasattr(chunk, "numpy") else chunk for chunk in audio_chunks])
        sd.play(full_audio, samplerate=SAMPLE_RATE)
        sd.wait()
