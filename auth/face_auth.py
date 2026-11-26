"""
Authentification par reconnaissance faciale, legere pour CPU modeste.

Approche :
- MediaPipe Tasks (FaceDetector, modele BlazeFace short-range .tflite) pour
  detecter/localiser un visage : rapide sur CPU, API stable (remplace l'ancienne
  API mp.solutions, retiree dans MediaPipe 1.x).
- Comparaison par similarite d'histogramme sur la zone du visage (pas de deep
  learning lourd type FaceNet) : suffisant pour un usage mono-utilisateur
  d'ouverture de session, pas pour de la securite critique.

Pour un usage multi-utilisateurs ou plus robuste, remplacer la comparaison
par un embedding (ex: face_recognition/dlib), au prix d'un cout CPU plus eleve.
"""

import os
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision as mp_vision

KNOWN_FACES_DIR = Path(os.getenv("KNOWN_FACES_DIR", "./data/known_faces"))
MATCH_THRESHOLD = 0.85  # similarite minimale pour valider l'acces

MODEL_DIR = Path(__file__).resolve().parent.parent / "models"
MODEL_PATH = MODEL_DIR / "blaze_face_short_range.tflite"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/"
    "blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
)


def _ensure_model() -> None:
    """Telecharge le modele BlazeFace au premier lancement si absent."""
    if MODEL_PATH.exists():
        return
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    try:
        urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    except Exception as exc:
        raise RuntimeError(
            f"Impossible de telecharger le modele de detection faciale : {exc}. "
            f"Telecharge-le manuellement depuis {MODEL_URL} et place-le dans {MODEL_PATH}."
        ) from exc


def _build_detector() -> mp_vision.FaceDetector:
    _ensure_model()
    base_options = mp_tasks.BaseOptions(model_asset_path=str(MODEL_PATH))
    options = mp_vision.FaceDetectorOptions(
        base_options=base_options,
        min_detection_confidence=0.6,
    )
    return mp_vision.FaceDetector.create_from_options(options)


def _capture_frame() -> np.ndarray | None:
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        cap.release()
        return None
    ok, frame = cap.read()
    cap.release()
    return frame if ok else None


def _extract_face(frame: np.ndarray, detector: mp_vision.FaceDetector) -> np.ndarray | None:
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    result = detector.detect(mp_image)

    if not result.detections:
        return None

    box = result.detections[0].bounding_box
    h, w, _ = frame.shape
    x = max(box.origin_x, 0)
    y = max(box.origin_y, 0)
    bw = box.width
    bh = box.height
    face = frame[y : y + bh, x : x + bw]
    if face.size == 0:
        return None
    return cv2.resize(face, (128, 128))


def _histogram(face: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(face, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [50, 60], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def register_face(user_name: str) -> str:
    """Enregistre le visage de l'utilisateur courant devant la webcam."""
    frame = _capture_frame()
    if frame is None:
        return "Impossible d'acceder a la webcam."

    try:
        detector = _build_detector()
    except RuntimeError as exc:
        return str(exc)

    face = _extract_face(frame, detector)
    if face is None:
        return "Aucun visage detecte. Replace-toi face a la camera et reessaie."

    KNOWN_FACES_DIR.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(KNOWN_FACES_DIR / f"{user_name}.png"), face)
    return f"Visage de '{user_name}' enregistre."


def authenticate() -> str:
    """Compare le visage capte a ceux enregistres. Retourne le nom reconnu ou 'inconnu'."""
    if not KNOWN_FACES_DIR.exists() or not any(KNOWN_FACES_DIR.iterdir()):
        return "inconnu : aucun visage enregistre."

    frame = _capture_frame()
    if frame is None:
        return "Impossible d'acceder a la webcam."

    try:
        detector = _build_detector()
    except RuntimeError as exc:
        return str(exc)

    face = _extract_face(frame, detector)
    if face is None:
        return "Aucun visage detecte."

    candidate_hist = _histogram(face)
    best_name, best_score = None, -1.0

    for file in KNOWN_FACES_DIR.glob("*.png"):
        known_face = cv2.imread(str(file))
        known_hist = _histogram(known_face)
        score = cv2.compareHist(candidate_hist, known_hist, cv2.HISTCMP_CORREL)
        if score > best_score:
            best_name, best_score = file.stem, score

    if best_score >= MATCH_THRESHOLD:
        return f"authentifie : {best_name} (score {best_score:.2f})"
    return f"non reconnu (meilleur score {best_score:.2f})"
