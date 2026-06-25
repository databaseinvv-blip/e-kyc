"""
face.py — Face matching (selfie vs document photo) and basic liveness.

- match_faces: uses DeepFace to verify two images are the same person.
- check_liveness: lightweight passive check based on multiple frames
  (compares frames to detect movement/blink). For a prototype this is a
  deterrent against a static photo-of-photo, NOT production-grade.
"""
import os
import cv2
import numpy as np


def match_faces(doc_image: str, selfie_image: str) -> dict:
    """Compare the document face against the selfie face."""
    try:
        from deepface import DeepFace
        result = DeepFace.verify(
            img1_path=doc_image,
            img2_path=selfie_image,
            model_name="Facenet",
            detector_backend="opencv",
            enforce_detection=False,
        )
        distance = result.get("distance", 1.0)
        threshold = result.get("threshold", 0.4)
        verified = bool(result.get("verified", False))
        # Convert distance to a friendlier 0-100 similarity score.
        score = max(0.0, min(100.0, (1 - distance / (threshold * 2)) * 100))
        return {
            "match": verified,
            "score": round(score, 1),
            "distance": round(distance, 4),
            "threshold": round(threshold, 4),
        }
    except Exception as e:
        return {"match": False, "score": 0.0, "error": str(e)}


def check_liveness(frame_paths: list) -> dict:
    """
    Basic liveness: given several selfie frames, measure pixel-level
    movement between them. A real person produces natural variation;
    a static printed photo produces near-zero variation.
    """
    if len(frame_paths) < 2:
        return {"live": False, "reason": "Need at least 2 frames"}

    grays = []
    for p in frame_paths:
        img = cv2.imread(p)
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (200, 200))
        grays.append(gray)

    if len(grays) < 2:
        return {"live": False, "reason": "Could not read frames"}

    diffs = []
    for i in range(1, len(grays)):
        diff = cv2.absdiff(grays[i], grays[i - 1])
        diffs.append(float(np.mean(diff)))

    avg_motion = float(np.mean(diffs))
    # Empirical threshold; tune for your camera/lighting in a prototype.
    LIVE_THRESHOLD = 2.0
    live = avg_motion > LIVE_THRESHOLD

    return {
        "live": live,
        "motion_score": round(avg_motion, 3),
        "threshold": LIVE_THRESHOLD,
    }
