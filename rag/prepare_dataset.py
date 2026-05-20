import json
from pathlib import Path
from docx import Document
# Mevcut fonksiyonlarını projenin içinden import ediyoruz
from rag.report_generator import list_patient_ids, extract_facts, _read_json

# Dosya yollarını projenin kök dizinine göre ayarlıyoruz
BASE_DIR = Path(__file__).resolve().parent.parent
SUMMARY_DIR = BASE_DIR / "TEST_OUTPUT_DOCTOR_MODE_AUTOPSGRESULTS"
APNEA_DIR = BASE_DIR / "APNEA_EVENTNET"
REPORTS_DIR = BASE_DIR / "reports_llm_new"
DATA_DIR = BASE_DIR / "new_data"

# Data klasörü yoksa oluştur
DATA_DIR.mkdir(exist_ok=True)

def get_docx_text(path: Path) -> str:
    """
    Word dökümanının içindeki sadece klinik anlatı (narrative) kısmını çeker.
    Tablolar kısmına gelince okumayı durdurur.
    """
    try:
        doc = Document(path)
        paragraphs = []
        for p in doc.paragraphs:
            # Raporun sonundaki tablolar kısmına gelince dur (ayırt edici başlık)
            if "Respiratory Events" in p.text or "Respiratory Summary Table" in p.text:
                break
            if p.text.strip():
                paragraphs.append(p.text)
        return "\n".join(paragraphs).strip()
    except Exception as e:
        print(f"[HATA] Word okunurken sorun oluştu {path.name}: {e}")
        return ""

def build_fine_tune_jsonl():
    pids = list_patient_ids()
    print(f"Dataset hazırlanıyor... Toplam {len(pids)} hasta taranacak.")
    
    dataset = []
    
    for pid in pids:
        # Gerekli dosya yolları
        docx_p = REPORTS_DIR / f"hasta_{pid}_english_llm_report.docx"
        sleep_p = SUMMARY_DIR / f"hasta_{pid}_summary.json"
        resp_p = APNEA_DIR / f"hasta_{pid}_apnea_report.json"
        
        # Eğer bu hastanın raporu veya verisi eksikse atla
        if not (docx_p.exists() and sleep_p.exists() and resp_p.exists()):
            continue
            
        # 1. Ham verileri (Facts) çek
        sleep_json = _read_json(sleep_p)
        resp_json = _read_json(resp_p)
        facts = extract_facts(pid, sleep_json, resp_json, APNEA_DIR)
        
        # 2. Üretilen raporun metin kısmını Word'den oku
        narrative_output = get_docx_text(docx_p)
        
        if not narrative_output:
            continue

        # 3. Modelin Chat formatına (System-User-Assistant) dönüştür
        entry = {
            "messages": [
                {
                    "role": "system", 
                    "content": "You are an expert sleep medicine physician assistant. Generate a professional clinical PSG report in English based on the provided patient facts."
                },
                {
                    "role": "user", 
                    "content": f"Generate a clinical PSG report for Patient {pid}. Facts: {json.dumps(facts)}"
                },
                {
                    "role": "assistant", 
                    "content": narrative_output
                }
            ]
        }
        dataset.append(entry)

    if not dataset:
        print("[KRİTİK] Hiç veri toplanamadı! Dosya yollarını kontrol et.")
        return

    # Veriyi Eğitim ve Doğrulama (Validation) olarak ikiye böl (%90 - %10)
    split_idx = int(len(dataset) * 0.8)
    train_data = dataset[:split_idx]
    valid_data = dataset[split_idx:]
    
    # JSONL dosyalarını kaydet
    with open(DATA_DIR / "train.jsonl", "w", encoding="utf-8") as f:
        for item in train_data:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
            
    with open(DATA_DIR / "valid.jsonl", "w", encoding="utf-8") as f:
        for item in valid_data:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"\n[BAŞARILI] İşlem tamamlandı!")
    print(f"- Toplam {len(dataset)} hasta işlendi.")
    print(f"- {len(train_data)} adet eğitim verisi (train.jsonl) oluşturuldu.")
    print(f"- {len(valid_data)} adet doğrulama verisi (valid.jsonl) oluşturuldu.")

if __name__ == "__main__":
    build_fine_tune_jsonl()