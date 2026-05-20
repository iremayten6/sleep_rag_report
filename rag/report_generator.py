# rag/report_generator.py
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Any, List, Optional

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt

from rag.llm import generate_clinical_report
from rag.retrieve import get_guideline_context


# =========================
# PATHS (SENİN PROJE YAPINA GÖRE)
# =========================
BASE_DIR = Path(__file__).resolve().parent.parent

# Summary JSON'lar burada:
SUMMARY_DIR = BASE_DIR / "TEST_OUTPUT_DOCTOR_MODE_AUTOPSGRESULTS"

# Apnea JSON + CSV'ler burada:
APNEA_DIR = BASE_DIR / "APNEA_EVENTNET"

OUT_DIR = BASE_DIR / "reports_llm_new"
OUT_DIR.mkdir(exist_ok=True)

print(f"[PATH] BASE_DIR    = {BASE_DIR}")
print(f"[PATH] SUMMARY_DIR = {SUMMARY_DIR}")
print(f"[PATH] APNEA_DIR   = {APNEA_DIR}")
print(f"[PATH] OUT_DIR     = {OUT_DIR}")


# =========================
# BASIC UTILS
# =========================
def _read_json(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _fmt(x: Any, nd: int = 2) -> str:
    try:
        if x is None:
            return "Not available"
        if isinstance(x, (int, float)):
            return f"{x:.{nd}f}"
        s = str(x).strip()
        return "Not available" if s.lower() in {"", "nan", "none"} else s
    except:
        return "Not available"


def style_table(table):
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER


def add_title(doc, text: str):
    p = doc.add_paragraph(text)
    run = p.runs[0]
    run.bold = True
    run.font.size = Pt(12)


def add_kv_table(doc, title: str, rows: List[tuple[str, str]]):
    add_title(doc, title)
    t = doc.add_table(rows=1, cols=2)
    style_table(t)
    t.rows[0].cells[0].text = "Parameter"
    t.rows[0].cells[1].text = "Value"
    for k, v in rows:
        rr = t.add_row().cells
        rr[0].text = str(k)
        rr[1].text = str(v)


def add_df_table(doc, title: str, df: pd.DataFrame, max_rows: int = 60):
    add_title(doc, title)
    if df is None or df.empty:
        doc.add_paragraph("Not available")
        return

    df2 = df.head(max_rows)
    t = doc.add_table(rows=1, cols=len(df2.columns))
    style_table(t)

    # header
    for j, col in enumerate(df2.columns):
        t.rows[0].cells[j].text = str(col)

    # rows
    for _, row in df2.iterrows():
        rr = t.add_row().cells
        for j, col in enumerate(df2.columns):
            rr[j].text = str(row[col])


def list_patient_ids() -> List[str]:
    """
    APNEA_DIR içindeki hasta_*_apnea_report.json dosyalarından hasta id çıkarır.
    """
    ids = set()
    for p in APNEA_DIR.glob("hasta_*_apnea_report.json"):
        m = re.match(r"hasta_(\d+)_apnea_report\.json$", p.name)
        if m:
            ids.add(m.group(1))
    return sorted(ids, key=lambda x: int(x))


# =========================
# FACT EXTRACTION (JSON + CSV)
# =========================
def _safe_get(d: dict, keys: List[str], default=None):
    cur = d
    for k in keys:
        if isinstance(cur, dict) and k in cur:
            cur = cur[k]
        else:
            return default
    return cur


def _as_float(x) -> Optional[float]:
    try:
        if x is None:
            return None
        if isinstance(x, (int, float)):
            return float(x)
        s = str(x).strip()
        if not s or s.lower() in {"nan", "none"}:
            return None
        return float(s)
    except:
        return None


def _find_any(d: dict, candidate_paths: List[List[str]]):
    for path in candidate_paths:
        v = _safe_get(d, path, None)
        if v is not None:
            return v
    return None


def extract_facts(pid: str, sleep_json: dict, resp_json: dict, apnea_dir: Path) -> dict:
    """
    LLM'e verilecek "facts" bloğunu JSON + CSV'den mümkün olduğunca eksiksiz çıkarır.
    Eksik olanları None bırakır (prompt Not available yazmak yerine cümleyi atlayacak).
    """
    facts: dict = {}

    # ---- timing (summary.json içinde farklı alan isimleri olabilir)
    facts["test_start"] = _find_any(sleep_json, [
        ["recording_info", "start_time"],
        ["recording", "start_time"],
        ["test", "start_time"],
        ["start_time"],
        ["start"],
    ])
    facts["test_end"] = _find_any(sleep_json, [
        ["recording_info", "end_time"],
        ["recording", "end_time"],
        ["test", "end_time"],
        ["end_time"],
        ["end"],
    ])

    # ---- sleep metrics
    dm = sleep_json.get("doctor_metrics", {}) or {}
    facts["trt_min"] = _as_float(dm.get("TRT_min"))
    facts["tst_min"] = _as_float(dm.get("TST_min"))
    facts["sol_min"] = _as_float(dm.get("SOL_min"))
    facts["se_pct"] = _as_float(dm.get("SE_pct"))
    facts["rem_latency_min"] = _as_float(dm.get("REM_latency_min"))
    facts["waso_min"] = _as_float(dm.get("WASO_min"))

    # ---- sleep stages minutes and %
    mins = dm.get("mins", {}) or {}
    n1 = _as_float(mins.get("1"))
    n2 = _as_float(mins.get("2"))
    n3 = _as_float(mins.get("3"))
    rem = _as_float(mins.get("4"))
    facts["n1_min"], facts["n2_min"], facts["n3_min"], facts["rem_min"] = n1, n2, n3, rem

    tst = facts.get("tst_min") or 0
    if tst:
        facts["n1_pct"] = (n1 / tst * 100) if n1 is not None else None
        facts["n2_pct"] = (n2 / tst * 100) if n2 is not None else None
        facts["n3_pct"] = (n3 / tst * 100) if n3 is not None else None
        facts["rem_pct"] = (rem / tst * 100) if rem is not None else None

    # ---- SpO2 & HR (global signal summary)
    global_sig = _find_any(sleep_json, [
        ["signal_summary_doctor", "global"],
        ["signal_summary", "global"],
        ["signals", "global"],
        ["global"],
    ]) or {}

    facts["spo2_mean"] = _as_float(_find_any(global_sig, [["spo2_mean"], ["SpO2_mean"], ["mean_spo2"]]))
    facts["spo2_min"] = _as_float(_find_any(global_sig, [["spo2_min"], ["SpO2_min"], ["min_spo2"]]))
    facts["spo2_wake"] = _as_float(_find_any(global_sig, [["spo2_wake"], ["wake_spo2"], ["spo2_awake"]]))
    facts["t90_min"] = _as_float(_find_any(global_sig, [["t90_min"], ["time_below_90_min"]]))
    facts["t88_min"] = _as_float(_find_any(global_sig, [["t88_min"], ["time_below_88_min"]]))

    facts["hr_mean"] = _as_float(_find_any(global_sig, [["hr_mean"], ["mean_hr"], ["heart_rate_mean"]]))
    facts["hr_min"] = _as_float(_find_any(global_sig, [["hr_min"], ["min_hr"], ["heart_rate_min"]]))
    facts["hr_max"] = _as_float(_find_any(global_sig, [["hr_max"], ["max_hr"], ["heart_rate_max"]]))

    # ---- respiratory (apnea_report.json)
    ahi = resp_json.get("ahi_sleep_only", {}) or {}
    facts["ahi_total"] = _as_float(ahi.get("total_per_h"))
    facts["ahi_rem"] = _as_float(ahi.get("rem_ahi"))
    facts["ahi_nrem"] = _as_float(ahi.get("nrem_ahi"))

    counts = resp_json.get("counts_sleep_only", {}) or {}
    facts["resp_events_total"] = _as_float(counts.get("apnea_plus_hyp"))
    facts["hypopnea_count"] = _as_float(counts.get("hypopnea"))

    # Bu alanlar bazı jsonlarda farklı adlarla gelebilir:
    facts["oa_count"] = _as_float(counts.get("obstructive_apnea") or counts.get("oa") or counts.get("obstructive"))
    facts["ca_count"] = _as_float(counts.get("central_apnea") or counts.get("ca") or counts.get("central"))
    facts["ma_count"] = _as_float(counts.get("mixed_apnea") or counts.get("ma") or counts.get("mixed"))

    # fallback: sadece "apnea" varsa onu OA_count olarak kullan
    if facts["oa_count"] is None and facts["ca_count"] is None and facts["ma_count"] is None:
        facts["oa_count"] = _as_float(counts.get("apnea"))

    durations = resp_json.get("durations_sleep_only", {}) or {}
    apnea_dur = durations.get("apnea", {}) or {}
    facts["longest_apnea_sec"] = _as_float(apnea_dur.get("max_sec"))

    # ---- positional AHI (CSV)
    pos_csv = apnea_dir / f"hasta_{pid}_resp_position_table.csv"
    if pos_csv.exists():
        df = pd.read_csv(pos_csv)

        # position column
        pos_col = None
        for c in df.columns:
            if str(c).lower() in {"position", "pos", "sleep_position"}:
                pos_col = c
                break
        if pos_col is None:
            pos_col = df.columns[0]  # fallback

        # AHI column
        ahi_col = None
        for c in df.columns:
            if "ahi" in str(c).lower():
                ahi_col = c
                break

        def _ahi_for(keyword_list: List[str]) -> Optional[float]:
            if not ahi_col:
                return None
            for _, r in df.iterrows():
                p = str(r[pos_col]).lower()
                if any(k in p for k in keyword_list):
                    return _as_float(r[ahi_col])
            return None

        facts["ahi_supine"] = _ahi_for(["supine", "sırt", "sirt", "back"])
        facts["ahi_left"] = _ahi_for(["left", "sol"])
        facts["ahi_right"] = _ahi_for(["right", "sağ", "sag"])

    return facts


# =========================
# TABLE BUILDER (DOCX)
# =========================
def add_tables(doc: Document, sleep_json: Dict[str, Any], resp_json: Dict[str, Any], pid: str):
    dm = sleep_json.get("doctor_metrics", {}) or {}
    mins = dm.get("mins", {}) or {}
    tst = dm.get("TST_min") or 0

    add_kv_table(doc, "Sleep Summary", [
        ("Total Recording Time (TRT, min)", _fmt(dm.get("TRT_min"), 1)),
        ("Sleep Period Time (SPT, min)", _fmt(dm.get("SPT_min"), 1)),
        ("Total Sleep Time (TST, min)", _fmt(dm.get("TST_min"), 1)),
        ("Sleep Efficiency (%)", _fmt(dm.get("SE_pct"), 1)),
        ("Sleep Onset Latency (SOL, min)", _fmt(dm.get("SOL_min"), 1)),
        ("REM Latency (min)", _fmt(dm.get("REM_latency_min"), 1)),
        ("WASO (min)", _fmt(dm.get("WASO_min"), 1)),
        ("Total Wake Time (TWT, min)", _fmt(dm.get("TWT_min"), 1)),
    ])

    # Sleep stages
    add_title(doc, "Sleep Stages")
    t = doc.add_table(rows=1, cols=3)
    style_table(t)
    t.rows[0].cells[0].text = "Stage"
    t.rows[0].cells[1].text = "Minutes"
    t.rows[0].cells[2].text = "Percent of TST (%)"

    for stage, key in [("Wake", "0"), ("N1", "1"), ("N2", "2"), ("N3", "3"), ("REM", "4")]:
        mv = mins.get(key, None)
        rr = t.add_row().cells
        rr[0].text = stage
        rr[1].text = _fmt(mv, 1)
        if stage == "Wake":
            rr[2].text = ""
        else:
            try:
                rr[2].text = _fmt((float(mv) / float(tst)) * 100, 1) if tst else "Not available"
            except:
                rr[2].text = "Not available"

    # SpO2
    sg = (sleep_json.get("signal_summary_doctor", {}) or {}).get("global", {}) or {}
    add_kv_table(doc, "SpO₂ Summary", [
        ("Mean SpO₂ (%)", _fmt(sg.get("spo2_mean"), 1)),
        ("Minimum SpO₂ (%)", _fmt(sg.get("spo2_min"), 0)),
        ("Time <92% (min)", _fmt(sg.get("t92_min"), 2)),
        ("Time <90% (min)", _fmt(sg.get("t90_min"), 2)),
        ("Time <88% (min)", _fmt(sg.get("t88_min"), 2)),
        ("Time <85% (min)", _fmt(sg.get("t85_min"), 2)),
        ("ODI3 event count", _fmt(sg.get("odi3_event_count"), 0)),
        ("ODI4 event count", _fmt(sg.get("odi4_event_count"), 0)),
    ])

    # Respiratory
    ahi = resp_json.get("ahi_sleep_only", {}) or {}
    counts = resp_json.get("counts_sleep_only", {}) or {}
    dur_apnea = ((resp_json.get("durations_sleep_only", {}) or {}).get("apnea", {}) or {})

    add_kv_table(doc, "Respiratory Events (Sleep-only)", [
        ("AHI Total (events/hour)", _fmt(ahi.get("total_per_h"), 2)),
        ("AHI REM (events/hour)", _fmt(ahi.get("rem_ahi"), 2)),
        ("AHI NREM (events/hour)", _fmt(ahi.get("nrem_ahi"), 2)),
        ("Apnea count", _fmt(counts.get("apnea"), 0)),
        ("Hypopnea count", _fmt(counts.get("hypopnea"), 0)),
        ("Total events (Apnea+Hypopnea)", _fmt(counts.get("apnea_plus_hyp"), 0)),
        ("Apnea max duration (sec)", _fmt(dur_apnea.get("max_sec"), 1)),
    ])

    # Optional CSV tables
    csv_map = {
        "Respiratory Summary Table": APNEA_DIR / f"hasta_{pid}_resp_summary_table.csv",
        "REM / NREM Respiratory Table": APNEA_DIR / f"hasta_{pid}_resp_rem_nrem_table.csv",
        "Positional Respiratory Table": APNEA_DIR / f"hasta_{pid}_resp_position_table.csv",
    }
    for title, p in csv_map.items():
        if p.exists():
            add_df_table(doc, title, pd.read_csv(p))
        else:
            add_title(doc, title)
            doc.add_paragraph("Not available")


# =========================
# MAIN GENERATION
# =========================
def generate_one(pid: str):
    sleep_p = SUMMARY_DIR / f"hasta_{pid}_summary.json"
    resp_p = APNEA_DIR / f"hasta_{pid}_apnea_report.json"

    if not sleep_p.exists() or not resp_p.exists():
        miss = []
        if not sleep_p.exists():
            miss.append("summary")
        if not resp_p.exists():
            miss.append("apnea")
        print(f"[SKIP] hasta_{pid}: missing -> {', '.join(miss)}")
        return

    sleep_json = _read_json(sleep_p)
    resp_json = _read_json(resp_p)

    # 🔥 FACTS çıkar (start/end time dahil)
    facts = extract_facts(pid, sleep_json, resp_json, APNEA_DIR)

    # 🔥 LLM'e gidecek birleşik yapı
    patient_data = {
        "patient_id": pid,
        "sleep": sleep_json,
        "resp": resp_json,
        "facts": facts,
    }

    # Guideline context (RAG) – sadece phrasing/standart için
    ctx = []
    ctx += get_guideline_context("aasm_scoring", k=4)
    ctx += get_guideline_context("ahi_severity", k=3)
    ctx += get_guideline_context("positional_osa", k=3)
    ctx += get_guideline_context("spo2", k=3)

    narrative = generate_clinical_report(
        sleep_json=sleep_json,
        resp_json=resp_json,
        clinical_context=ctx,
        patient_id=pid,
        patient_data=patient_data,   # ✅ EN ÖNEMLİ
    )

    doc = Document()
    doc.add_heading(f"Patient {pid} – PSG Clinical Report", level=1)
    doc.add_paragraph(narrative)

    doc.add_page_break()
    doc.add_heading("Tables", level=1)
    add_tables(doc, sleep_json, resp_json, pid)

    out = OUT_DIR / f"hasta_{pid}_english_llm_report.docx"
    doc.save(out)
    print(f"[OK] {out.name}")


def run_all():
    if not APNEA_DIR.exists():
        raise FileNotFoundError(f"APNEA_DIR not found: {APNEA_DIR}")
    if not SUMMARY_DIR.exists():
        raise FileNotFoundError(f"SUMMARY_DIR not found: {SUMMARY_DIR}")

    ids = list_patient_ids()
    print(f"Found {len(ids)} patients.")

    # ✅ Tüm hastalar için döngüyü serbest bırakıyoruz
    print(f"Starting production for all {len(ids)} patients...")

    for pid in ids:  # Artık tüm hasta ID'leri sırayla işlenecek
        try:
            generate_one(pid)
        except Exception as e:
            print(f"[ERR] hasta_{pid}: {e}")


if __name__ == "__main__":
    run_all()

