from __future__ import annotations

import os
from typing import List, Union

import torch
from sentence_transformers import SentenceTransformer

# Cache model to avoid re-loading
_embedding_model: SentenceTransformer | None = None


def _pick_device() -> str:
    """
    Pick the best available device:
    - macOS Apple Silicon: MPS (Metal)
    - NVIDIA: CUDA
    - otherwise: CPU
    """
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def load_embedding_model() -> SentenceTransformer:
    """
    Loads the embedding model (cached).
    Uses GPU if available (MPS on Mac, CUDA on NVIDIA).
    """

    global _embedding_model

    if _embedding_model is None:
        device = _pick_device()

        # Change model easily without editing code:
        # export EMBED_MODEL="BAAI/bge-base-en-v1.5"
        model_name = os.getenv("EMBED_MODEL", "sentence-transformers/all-mpnet-base-v2")

        print(f"[embed_data] Loading embedding model: {model_name}")
        print(f"[embed_data] Using device: {device}")

        _embedding_model = SentenceTransformer(model_name, device=device)

    return _embedding_model


def embed_texts(texts: Union[List[str], str]):
    """
    Create embeddings for a list of texts (or a single string).
    Returns a numpy array (convert_to_numpy=True).
    """
    model = load_embedding_model()

    if isinstance(texts, str):
        texts = [texts]

    # Tune batch size (RAM/VRAM dependent):
    # export EMBED_BATCH_SIZE="32"
    batch_size = int(os.getenv("EMBED_BATCH_SIZE", "32"))

    embeddings = model.encode(
        texts,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,
        batch_size=batch_size,
    )
    return embeddings
