from typing import List
from pathlib import Path
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

from rag.load_data import load_pdfs

def chunk_documents(
    documents: List[Document],
    chunk_size: int = 800, # Medikal bağlam için biraz daha genişletebiliriz
    chunk_overlap: int = 150,
) -> List[Document]:
    
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=[
            "\n\n",   # Paragraflar
            "\n",     # Satırlar (Tablo satırlarını korumak için önemli)
            " SONUÇ:", # Rapor bölümlerini ayırmak için özel flag
            ". ",     # Cümleler
            ":", 
            "•", "-", 
            " "
        ],
        is_separator_regex=False
    )

    chunks = splitter.split_documents(documents)
    final_chunks = []

    for idx, chunk in enumerate(chunks):
        text = chunk.page_content.strip()

        # Çok kısa ve anlamsız parçaları filtrele
        if len(text) < 100:
            continue
            
        # Metadata'yı Vektör Veritabanı için zenginleştiriyoruz
        # 'source' zaten load_data'dan geliyor, burada chunk_id ekliyoruz
        chunk.metadata["chunk_index"] = idx
        
        # Eğer içerik 'AHİ' veya 'SaO2' içeriyorsa bunu metadata'ya işaretle (Arama önceliği için)
        if "AHİ" in text or "indeksi" in text.lower():
            chunk.metadata["priority"] = "high"
            chunk.metadata["category"] = "respiratory_metrics"
        else:
            chunk.metadata["priority"] = "normal"

        final_chunks.append(chunk)

    print(f"✂️ {len(documents)} sayfa, {len(final_chunks)} anlamlı parçaya bölündü.")
    return final_chunks

if __name__ == "__main__":
    # 1. Dosya Yollarını Hazırla
    BASE_DIR = Path(__file__).resolve().parent.parent
    PDF_DIR = BASE_DIR / "C:\\Users\\90531\\Desktop\\sleep_rag_project\\data"

    print(f"🚀 Veri işleme başlatılıyor...")
    
    # 2. PDF'leri Yükle (load_data.py üzerinden)
    if not PDF_DIR.exists():
        print(f"⚠️ Hata: {PDF_DIR} dizini bulunamadı!")
    else:
        raw_docs = load_pdfs(PDF_DIR)
        
        if raw_docs:
            # 3. Parçalara Böl (Chunking)
            processed_chunks = chunk_documents(raw_docs)
            
            print("\n" + "="*50)
            print(f"📊 İŞLEME ÖZETİ")
            print(f"🔹 Toplam Sayfa Sayısı: {len(raw_docs)}")
            print(f"🔹 Oluşturulan Parça Sayısı: {len(processed_chunks)}")
            print("="*50 + "\n")

            # 4. Örnek Çıktıları İncele (İlk 2 parça)
            print("🧪 ÖRNEK PARÇALARI İNCELEME:")
            for i, chunk in enumerate(processed_chunks[:2]):
                print(f"\n--- Parça {i+1} (Kaynak: {chunk.metadata.get('source')}) ---")
                print(f"İçerik Uzunluğu: {len(chunk.page_content)}")
                print(f"İçerik:\n{chunk.page_content[:300]}...") # İlk 300 karakter
                print(f"Metadata: {chunk.metadata}")
                print("-" * 30)
        else:
            print("❌ Hiç doküman yüklenemedi.")