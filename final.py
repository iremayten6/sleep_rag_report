import json
import re
from pathlib import Path
from typing import Dict, Any, List
import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt

# MLX bağımlılıkları
from mlx_lm import load, generate

# --- KONFİGÜRASYON ---
BASE_DIR = Path(__file__).resolve().parent
SUMMARY_DIR = BASE_DIR / "TEST_OUTPUT_DOCTOR_MODE_AUTOPSGRESULTS"
APNEA_DIR = BASE_DIR / "APNEA_EVENTNET"
OUT_DIR = BASE_DIR / "final_reports"
OUT_DIR.mkdir(exist_ok=True)

MODEL_PATH = "mlx-community/Meta-Llama-3-8B-Instruct-4bit"
ADAPTER_PATH = BASE_DIR / "adapters"

print("🚀 MLX Model ve Adapterlar yükleniyor...")
model, tokenizer = load(str(MODEL_PATH), adapter_path=str(ADAPTER_PATH))

# --- VERİ ARAÇLARI ---

def _read_json(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))

def _fmt(x: Any, nd: int = 2) -> str:
    """Veri varsa gerçek değerini, yoksa klinik standart olan 0.00'ı döner."""
    try:
        if x is None or str(x).lower() in {"nan", "none", "", "not available"}:
            return "0.00"
        val = float(x)
        return f"{val:.{nd}f}" if nd > 0 else str(int(round(val)))
    except:
        return "0.00"

def _safe_float(x: Any, default: float = 0.0) -> float:
    try:
        if x is None or str(x).lower() in {"nan", "none", "", "not available"}:
            return default
        return float(x)
    except:
        return default

# --- TABLO TASARIMI ---

def style_table(table):
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

def add_title(doc, text: str):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(12)

def add_kv_table(doc, title: str, rows: List[tuple[str, str]]):
    add_title(doc, title)
    t = doc.add_table(rows=1, cols=2)
    style_table(t)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Parameter", "Value"
    for k, v in rows:
        rr = t.add_row().cells
        rr[0].text, rr[1].text = str(k), str(v)

def add_df_table(doc, title: str, df: pd.DataFrame):
    add_title(doc, title)
    if df is None or df.empty:
        doc.add_paragraph("0.00")
        return
    df = df.fillna(0)
    t = doc.add_table(rows=1, cols=len(df.columns))
    style_table(t)
    for j, col in enumerate(df.columns):
        t.rows[0].cells[j].text = str(col)
    for _, row in df.iterrows():
        rr = t.add_row().cells
        for j, col in enumerate(df.columns):
            rr[j].text = _fmt(row[col], 2)

# --- VERİ ÇEKME VE BİRLEŞTİRME ---

def get_detailed_resp_values(pid: str, rj: dict, counts: dict):
    """EventNet klasöründeki CSV'lerden gerçek değerleri çeker."""
    rem_nrem_csv = APNEA_DIR / f"hasta_{pid}_resp_rem_nrem_table.csv"
    resp_sum_csv = APNEA_DIR / f"hasta_{pid}_resp_summary_table.csv"
    
    ahi_rem, ahi_nrem, apnea_max = 0.0, 0.0, 0.0
    ahi_total = rj.get("ahi_sleep_only", {}).get("total_per_h", 0)

    if rem_nrem_csv.exists():
        df = pd.read_csv(rem_nrem_csv).fillna(0)
        ahi_row = df[df[df.columns[0]].astype(str).str.contains("AHİ|AHI", case=False, na=False)]
        if not ahi_row.empty:
            ahi_rem = ahi_row.iloc[0].get("REM", 0)
            ahi_nrem = ahi_row.iloc[0].get("Non-REM", 0)
            ahi_total = ahi_row.iloc[0].get("Tüm Uyku", ahi_total)

    if resp_sum_csv.exists():
        df_s = pd.read_csv(resp_sum_csv).fillna(0)
        max_row = df_s[df_s[df_s.columns[0]].astype(str).str.contains("En uzun|max", case=False, na=False)]
        if not max_row.empty:
            apnea_max = max_row.iloc[0].get("Toplam apne", 0)

    return [
        ("AHI Total (events/hour)", _fmt(ahi_total, 2)),
        ("AHI REM (events/hour)", _fmt(ahi_rem, 2)),
        ("AHI NREM (events/hour)", _fmt(ahi_nrem, 2)),
        ("Apnea count", _fmt(counts.get("apnea") or counts.get("obstructive_apnea"), 0)),
        ("Hypopnea count", _fmt(counts.get("hypopnea"), 0)),
        ("Total events (Apnea+Hypopnea)", _fmt(counts.get("apnea_plus_hyp"), 0)),
        ("Apnea max duration (sec)", _fmt(apnea_max, 1)),
    ]

# --- ANA ÜRETİM SÜRECİ ---

def generate_one(pid: str):
    s_p = SUMMARY_DIR / f"hasta_{pid}_summary.json"
    r_p = APNEA_DIR / f"hasta_{pid}_apnea_report.json"
    
    if not s_p.exists() or not r_p.exists():
        print(f"⚠️ Hasta {pid} için gerekli JSON dosyaları bulunamadı.")
        return

    sj, rj = _read_json(s_p), _read_json(r_p)
    dm = sj.get("doctor_metrics", {})
    glob = sj.get("signal_summary_doctor", {}).get("global", {})
    counts = rj.get("counts_sleep_only", {})
    mins = dm.get("mins", {})
    tst_val = _safe_float(dm.get("TST_min"), 1.0)

    # Narrative Metni İçin Faktörler
    facts = {
        "pid": pid, "trt": _fmt(dm.get("TRT_min"), 1), "tst": _fmt(dm.get("TST_min"), 1),
        "sol": _fmt(dm.get("SOL_min"), 1), "se": _fmt(dm.get("SE_pct"), 1),
        "ahi": _fmt(rj.get("ahi_sleep_only", {}).get("total_per_h"), 2),
        "spo2_min": _fmt(glob.get("spo2_min"), 0), "hr_mean": _fmt(glob.get("hr_mean"), 0)
    }

    # Narrative Üretimi (Temp Hatası Çözülmüş Hali)
    prompt = f"Produce a clinical PSG report for Patient {pid} based on: {json.dumps(facts)}"
    messages = [{"role": "system", "content": "You are a clinical scribe. Do NOT include meta-data comments."},
                {"role": "user", "content": prompt}]
    formatted_prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    
    # GÜVENLİ GENERATE (Temp parametresi try-except içinde)
    try:
        res = generate(model, tokenizer, prompt=formatted_prompt, max_tokens=500, temp=0.1)
    except TypeError:
        # Eğer kütüphane 'temp' anahtarını kabul etmezse parametresiz çalıştır
        res = generate(model, tokenizer, prompt=formatted_prompt, max_tokens=500)
    
    # Temizleme
    narrative = res.split("Tables")[0].strip()
    narrative = re.sub(r"(The report is|The output is|It is a valid).*characters.*", "", narrative, flags=re.IGNORECASE)

    # DOCX OLUŞTURMA
    doc = Document()
    doc.add_heading(f"Patient {pid} – PSG Clinical Report", level=1)
    doc.add_paragraph(narrative)

    # TABLOLAR (Tüm veriler eşleşmiş halde)
    doc.add_page_break()
    doc.add_heading("Tables", level=1)
    
    add_kv_table(doc, "Sleep Summary", [
        ("Total Recording Time (TRT, min)", facts["trt"]),
        ("Total Sleep Time (TST, min)", facts["tst"]),
        ("Sleep Efficiency (%)", facts["se"]),
        ("Sleep Onset Latency (min)", facts["sol"]),
        ("WASO (min)", _fmt(dm.get("WASO_min"), 1))
    ])

    add_title(doc, "Sleep Stages")
    st = doc.add_table(rows=1, cols=3); style_table(st)
    hdr = st.rows[0].cells
    hdr[0].text, hdr[1].text, hdr[2].text = "Stage", "Minutes", "Percent of TST (%)"
    for stage, k in [("Wake", "0"), ("N1", "1"), ("N2", "2"), ("N3", "3"), ("REM", "4")]:
        m = _safe_float(mins.get(k), 0.0)
        rr = st.add_row().cells
        rr[0].text, rr[1].text, rr[2].text = stage, _fmt(m, 1), ("Not applicable" if stage == "Wake" else _fmt((m/tst_val)*100, 1))

    add_kv_table(doc, "SpO₂ Summary", [
        ("Mean SpO₂ (%)", _fmt(glob.get("spo2_mean"), 1)),
        ("Minimum SpO₂ (%)", facts["spo2_min"]),
        ("Time <90% (min)", _fmt(glob.get("t90_min"), 2))
    ])

    # Respiratory Events (CSV ve JSON birleşimi)
    add_kv_table(doc, "Respiratory Events (Sleep-only)", get_detailed_resp_values(pid, rj, counts))

    # Ekstra CSV Tabloları
    csv_map = {f"hasta_{pid}_resp_summary_table.csv": "Respiratory Summary Table", 
               f"hasta_{pid}_resp_rem_nrem_table.csv": "REM / NREM Respiratory Table"}
    for f_n, title in csv_map.items():
        p = APNEA_DIR / f_n
        if p.exists(): add_df_table(doc, title, pd.read_csv(p))

    doc.save(OUT_DIR / f"{pid}_report.docx")
    print(f"✅ Patient {pid} raporu başarıyla kaydedildi.")

if __name__ == "__main__":
    pids = sorted([re.search(r"hasta_(\d+)", p.name).group(1) for p in APNEA_DIR.glob("hasta_*_apnea_report.json")], key=int)
    for pid in pids: generate_one(pid)