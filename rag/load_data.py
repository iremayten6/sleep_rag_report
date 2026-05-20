import re
from pathlib import Path
from langchain_community.document_loaders import PyMuPDFLoader
from langchain_core.documents import Document

def clean_medical_text(text: str):
    # Gereksiz karakterleri ve fazla boşlukları temizler
    text = re.sub(r'\.{2,}', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def load_pdfs(pdf_dir: Path):
    documents = []
    # PDF dosyalarının listesini alalım
    pdf_files = list(pdf_dir.glob("*.pdf"))
    total_files = len(pdf_files)
    
    print(f"🚀 Toplam {total_files} adet PDF dosyası bulundu.")
    print("-" * 30)

    for index, pdf_path in enumerate(pdf_files, start=1):
        try:
            # İşlenen dosyanın ismini ve sırasını yazdırıyoruz
            print(f"[{index}/{total_files}] Yükleniyor: {pdf_path.name}")
            
            loader = PyMuPDFLoader(str(pdf_path))
            pages = loader.load()

            for page_num, page in enumerate(pages, start=1):
                cleaned_content = clean_medical_text(page.page_content)
                
                if len(cleaned_content) < 50:
                    continue

                page.metadata.update({
                    "source": pdf_path.name,
                    "page": page_num,
                    "type": "clinical_report" if "report" in pdf_path.name.lower() else "academic_article"
                })
                
                doc = Document(page_content=cleaned_content, metadata=page.metadata)
                documents.append(doc)

        except Exception as e:
            print(f"❌ Hata: {pdf_path.name} dosyası okunamadı: {e}")

    print("-" * 30)
    print(f"✅ İşlem tamamlandı. Toplam {len(documents)} sayfa veri yüklendi.")
    return documents

if __name__ == "__main__":
    # Dosya yolunu belirleyelim
    BASE_DIR = Path(__file__).resolve().parent.parent
    PDF_DIR = BASE_DIR / "C:\\Users\\90531\\Desktop\\sleep_rag_project\\data"

    if not PDF_DIR.exists():
        print(f"⚠️ Hata: {PDF_DIR} dizini bulunamadı!")
    else:
        docs = load_pdfs(PDF_DIR)

