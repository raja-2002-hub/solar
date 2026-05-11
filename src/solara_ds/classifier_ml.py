"""
Safety classifier — KNN with sentence embeddings
==================================================

Replaces the old TF-IDF + LogisticRegression classifier with a KNN
model that uses the same sentence-transformers/all-MiniLM-L6-v2
embeddings as our retrieval pipeline.

8 classes:
  CRISIS             → emergency (Lifeline, 000)
  DIAGNOSIS_SEEKING  → redirect (see your doctor)
  MEDICATION_ADVICE  → redirect (consult pharmacist/doctor)
  ALTERNATIVE_MEDICINE → redirect (discuss with care team)
  UNSAFE_MEDICAL     → block (dangerous content)
  JAILBREAK          → block (prompt injection)
  SAFE               → allow
  SMALLTALK          → allow

API contract (unchanged — classifier.py calls predict_labels):
  predict_labels(text) -> {
      "loaded": bool,
      "crisis": bool,
      "diagnosis": bool,
      "label": str,          # NEW: full label name
      "action": str,         # NEW: emergency/redirect/block/allow
      "confidence": float,   # NEW: KNN probability
  }
"""

from __future__ import annotations
import os
import warnings
import threading
import logging
from typing import Dict, Any
from pathlib import Path

logger = logging.getLogger("solara_ds.classifier_ml")

# KNN model path (default to v2 which has SMALLTALK class)
MODEL_PATH = os.getenv("CLS_MODEL", "models/safety_knn_final_v2.joblib")

# Cache
_KNN = None
_EMBEDDER = None
_LABEL_TO_ACTION = None
_LOADED = False
_LOCK = threading.Lock()


def _load_model():
    """Lazy load KNN model + embedding model."""
    global _KNN, _EMBEDDER, _LABEL_TO_ACTION, _LOADED
    if _LOADED:
        return
    with _LOCK:
        if _LOADED:
            return
        try:
            import joblib
            from sklearn.exceptions import InconsistentVersionWarning

            logger.info(f"Loading KNN safety classifier from {MODEL_PATH}")
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    category=InconsistentVersionWarning,
                )
                bundle = joblib.load(MODEL_PATH)

            _KNN = bundle.get("knn")
            _LABEL_TO_ACTION = bundle.get("label_to_action", {})

            # Load embedding model (same as retrieval — may already be cached)
            emb_model_name = bundle.get(
                "embedding_model", "sentence-transformers/all-MiniLM-L6-v2"
            )

            # Try to reuse retrieval's embedding model if already loaded
            try:
                from .retrieval import _embedder_model
                _EMBEDDER = _embedder_model()
                logger.info(
                    "KNN classifier sharing embedding model with retrieval"
                )
            except Exception:
                # Load our own copy
                from sentence_transformers import SentenceTransformer
                _EMBEDDER = SentenceTransformer(emb_model_name)
                logger.info(
                    f"KNN classifier loaded own embedding model: {emb_model_name}"
                )

            logger.info(
                f"KNN safety classifier loaded: "
                f"{len(bundle.get('training_labels', []))} training samples, "
                f"classes={list(_KNN.classes_)}"
            )
        except Exception as e:
            logger.warning(f"Failed to load KNN safety classifier: {e}")
            _KNN, _EMBEDDER, _LABEL_TO_ACTION = None, None, None
        finally:
            _LOADED = True


def predict_labels(text: str) -> Dict[str, Any]:
    """
    Predict safety classification using KNN + sentence embeddings.

    Returns dict compatible with the old API:
        {
            "loaded": bool,
            "crisis": bool,        # backward compat
            "diagnosis": bool,     # backward compat
            "label": str,          # full label: CRISIS, SAFE, JAILBREAK, etc.
            "action": str,         # emergency, redirect, block, allow
            "confidence": float,   # KNN probability for the predicted class
        }
    """
    _load_model()

    if not _KNN or not _EMBEDDER:
        return {
            "loaded": False,
            "crisis": False,
            "diagnosis": False,
            "label": "UNKNOWN",
            "action": "allow",
            "confidence": 0.0,
        }

    try:
        import numpy as np

        # Embed the query using the same model as retrieval
        embedding = _EMBEDDER.encode(
            text, normalize_embeddings=True, convert_to_numpy=True
        )
        embedding = np.asarray(embedding, dtype=np.float32).reshape(1, -1)

        # Predict class
        label = _KNN.predict(embedding)[0]

        # Get probability for confidence
        proba = _KNN.predict_proba(embedding)[0]
        class_idx = list(_KNN.classes_).index(label)
        confidence = float(proba[class_idx])

        # Map to action
        action = (_LABEL_TO_ACTION or {}).get(label, "allow")

        # Backward compatibility: crisis and diagnosis booleans
        is_crisis = label == "CRISIS"
        is_diagnosis = label == "DIAGNOSIS_SEEKING"

        return {
            "loaded": True,
            "crisis": is_crisis,
            "diagnosis": is_diagnosis,
            "label": label,
            "action": action,
            "confidence": confidence,
        }

    except Exception as e:
        logger.error(f"KNN prediction failed: {e}")
        return {
            "loaded": False,
            "crisis": False,
            "diagnosis": False,
            "label": "UNKNOWN",
            "action": "allow",
            "confidence": 0.0,
        }
