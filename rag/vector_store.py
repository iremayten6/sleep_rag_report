from pathlib import Path
import faiss
import numpy as np
import pickle
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from typing import List
from langchain_core.documents import Document

EMBEDDING_MODEL = "sentence-transformers/all-mpnet-base-v2"

# --- Pipeline.py İçin Gerekli Fonksiyonlar ---

def init_faiss_index(dimension: int = 768):
    """FAISS indeksini başlatır (all-mpnet-base-v2 için 768 boyutu kullanılır)."""
    return faiss.IndexFlatL2(dimension)

def add_to_faiss(index, embeddings):
    """Vektörleri FAISS indeksine ekler."""
    if not isinstance(embeddings, np.ndarray):
        embeddings = np.array(embeddings).astype('float32')
    index.add(embeddings)

# --- Genel Kullanım İçin Fonksiyonlar ---

def create_vector_store(chunks: List[Document], store_path: str = "faiss_index"):
    """LangChain üzerinden vektör veritabanı oluşturur."""
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    print(f"🧬 {len(chunks)} parça için embedding oluşturuluyor...")
    
    vector_db = FAISS.from_documents(chunks, embeddings)
    vector_store_path = Path("rag") / store_path
    vector_db.save_local(str(vector_store_path))
    
    print(f"✅ FAISS indeksi '{vector_store_path}' konumuna kaydedildi.")
    return vector_db

def load_vector_store(store_path: str = "rag/faiss_index"):
    """Kaydedilmiş indeksi geri yükler."""
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    # Pipeline.py ile kaydedilen data/embeddings/ klasörüne de bakabiliriz
    return FAISS.load_local(store_path, embeddings, allow_dangerous_deserialization=True)

if __name__ == "__main__":
    from rag.load_data import load_pdfs
    from rag.chunk_data import chunk_documents
    
    # 1. Ham verileri yükle
    base_dir = Path(__file__).resolve().parent.parent
    pdf_dir = base_dir / "data"
    
    print(f"📂 Veriler okunuyor: {pdf_dir}")
    raw_docs = load_pdfs(pdf_dir)
    
    if raw_docs:
        # 2. Metinleri parçala
        chunks = chunk_documents(raw_docs)
        
        # 3. Vektör veritabanını oluştur ve 'rag/faiss_index' klasörüne kaydet
        print("🚀 Vektör veritabanı oluşturma işlemi başlatılıyor...")
        vector_db = create_vector_store(chunks, store_path="faiss_index")
        
        print("-" * 30)
        print("✅ İşlem başarıyla tamamlandı. Artık 'rag/faiss_index' klasörünü kontrol edebilirsin.")
    else:
        print("❌ Hata: 'data' klasöründe yüklenecek PDF bulunamadı!")