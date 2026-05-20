# rag/retrieve.py
from __future__ import annotations
from typing import List
from langchain_core.documents import Document
from rag.vector_store import load_vector_store

GUIDE_QUERIES = {
    "aasm_scoring": "AASM 2020 scoring rules apnea hypopnea arousal oxygen desaturation ODI",
    "ahi_severity": "AHI severity classification mild moderate severe obstructive sleep apnea",
    "positional_osa": "positional obstructive sleep apnea supine AHI lateral AHI interpretation",
    "spo2": "oxygen saturation minimum mean time below 90 88 interpretation",
}

def get_guideline_context(query_type: str = "aasm_scoring", k: int = 6) -> List[Document]:
    db = load_vector_store(store_path="rag/faiss_index")  # senin guideline index’in
    query = GUIDE_QUERIES.get(query_type, GUIDE_QUERIES["aasm_scoring"])
    return db.similarity_search(query, k=k)
