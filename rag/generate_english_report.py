# rag/generate_english_report.py

import json
import re
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt


# ============================================================
#  PATH RESOLUTION (ROBUST)
# ============================================================

BASE_DIR = Path(".").resolve()
OUT_DIR = BASE_DIR / "reports"
OUT_DIR.mkdir(exist_ok=True)

def _count_hits(root: Path, pattern: str, limit: int = 5) -> int:
    if not root.exists():
        return 0
    return len(list(root.rglob(pattern))[:limit])

def _pick_best_dir_for(pattern: str, candidates: list[Path]) -> Path | None:
    """
    pattern'e göre en çok hit veren klasörü seçer.
    """
    scored = []
    for c in candidates:
        n = _count_hits(c, pattern)
        scored.append((n, c))
    scored.sort(reverse=True, key=lambda x: x[0])
    best_n, best_dir = scored[0]
    return best_dir if best_n > 0 else None

def resolve_dirs() -> tuple[Path, Path, Path | None]:
    """
    SUMMARY_DIR: hasta_*_summary.json ve report.txt'nin bulunduğu ana klasör
    APNEA_DIR  : hasta_*_apnea_report.json ve resp_* csv'lerin bulunduğu klasör
    REPORTTXT_DIR: hasta_*_report.txt varsa (opsiyonel)
    """
    # 1) Senin tipik yapın (öncelikli)
    default_summary = BASE_DIR / "TEST_OUTPUT_DOCTOR_MODE_AUTOPSGRESULTS"
    default_apnea = default_summary / "APNEA_EVENTNET"

    # 2) Adaylar (projeye göre)
    candidates = [
        default_summary,
        default_apnea,
        BASE_DIR / "TEST_OUTPUT_DOCTOR_MODE_AUTOPS",
        BASE_DIR / "TEST_OUTPUT_DOCTOR_MODE",
        BASE_DIR / "APNEA_EVENTNET",
        BASE_DIR,
        BASE_DIR / "rag",
    ]

    # Summary için en iyi aday: summary json'ları çok olan yer
    summary_dir = _pick_best_dir_for("hasta_*_summary.json", candidates) or default_summary

    # Apnea için en iyi aday: apnea_report json'ları çok olan yer
    apnea_dir = _pick_best_dir_for("hasta_*_apnea_report.json", [default_apnea] + candidates) or default_apnea

    # report.txt için en iyi aday
    reporttxt_dir = _pick_best_dir_for("hasta_*_report.txt", [summary_dir] + candidates)

    # Guard: apnea_dir proje kökü olmasın (genelde yanlış seçim)
    # Eğer kökte 1 dosya varsa ama default_apnea'da çok dosya varsa default'u seç
    if apnea_dir == BASE_DIR:
        if _count_hits(default_apnea, "hasta_*_apnea_report.json", limit=9999) > _count_hits(BASE_DIR, "hasta_*_apnea_report.json", limit=9999):
            apnea_dir = default_apnea

    return summary_dir, apnea_dir, reporttxt_dir

SUMMARY_DIR, APNEA_DIR, REPORTTXT_DIR = resolve_dirs()

print(f"[PATH] BASE_DIR      = {BASE_DIR}")
print(f"[PATH] SUMMARY_DIR   = {SUMMARY_DIR}")
print(f"[PATH] APNEA_DIR     = {APNEA_DIR}")
print(f"[PATH] REPORTTXT_DIR = {REPORTTXT_DIR if REPORTTXT_DIR else '(not found)'}")
print(f"[PATH] OUT_DIR       = {OUT_DIR}")


# ============================================================
#  UTIL
# ============================================================

def list_patient_ids():
    """APNEA_DIR içinden hasta id listesi çıkarır."""
    ids = set()
    for p in APNEA_DIR.glob("hasta_*_apnea_report.json"):
        m = re.match(r"hasta_(\d+)_apnea_report\.json$", p.name)
        if m:
            ids.add(m.group(1))
    return sorted(ids, key=lambda x: int(x))

def read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))

def safe_get(d, path, default="Not available"):
    """path: 'a.b.c'"""
    cur = d
    for key in path.split("."):
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return default
    return cur

def fmt(x, nd=2):
    try:
        if x is None:
            return "Not available"
        if isinstance(x, (int, float)):
            return f"{x:.{nd}f}"
        return str(x)
    except:
        return "Not available"

def style_table(table):
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

def add_title(doc, text):
    p = doc.add_paragraph(text)
    run = p.runs[0]
    run.bold = True
    run.font.size = Pt(12)

def add_kv_table(doc, title, rows):
    add_title(doc, title)
    t = doc.add_table(rows=1, cols=2)
    style_table(t)
    t.rows[0].cells[0].text = "Parameter"
    t.rows[0].cells[1].text = "Value"
    for k, v in rows:
        r = t.add_row().cells
        r[0].text = str(k)
        r[1].text = str(v)

def add_df_table(doc, title, df: pd.DataFrame, max_rows=60):
    """CSV tablolarını Word tablosuna çevirir."""
    add_title(doc, title)
    if df is None or df.empty:
        doc.add_paragraph("Not available")
        return

    df2 = df.head(max_rows)
    t = doc.add_table(rows=1, cols=len(df2.columns))
    style_table(t)

    for j, col in enumerate(df2.columns):
        t.rows[0].cells[j].text = str(col)

    for _, row in df2.iterrows():
        rr = t.add_row().cells
        for j, col in enumerate(df2.columns):
            rr[j].text = str(row[col])


# ============================================================
#  LOAD ONE PATIENT FILES
# ============================================================

def load_patient_files(pid: str):
    paths = {
        "summary": SUMMARY_DIR / f"hasta_{pid}_summary.json",
        "apnea":   APNEA_DIR / f"hasta_{pid}_apnea_report.json",
        "resp_summary_csv":   APNEA_DIR / f"hasta_{pid}_resp_summary_table.csv",
        "resp_position_csv":  APNEA_DIR / f"hasta_{pid}_resp_position_table.csv",
        "resp_remnrem_csv":   APNEA_DIR / f"hasta_{pid}_resp_rem_nrem_table.csv",
    }

    if REPORTTXT_DIR:
        paths["report_txt"] = REPORTTXT_DIR / f"hasta_{pid}_report.txt"
    else:
        paths["report_txt"] = SUMMARY_DIR / f"hasta_{pid}_report.txt"  # fallback

    missing = [k for k, p in paths.items() if not p.exists()]
    return paths, missing


# ============================================================
#  MAIN REPORT BUILDER
# ============================================================

def generate_one_report(pid: str):
    paths, missing = load_patient_files(pid)

    if not paths["summary"].exists() or not paths["apnea"].exists():
        miss = []
        if not paths["summary"].exists():
            miss.append("summary")
        if not paths["apnea"].exists():
            miss.append("apnea")
        print(f"[SKIP] hasta_{pid}: missing -> {', '.join(miss)}")
        return

    summary = read_json(paths["summary"])
    apnea   = read_json(paths["apnea"])

    intro_en = (
        "This report summarizes the overnight polysomnography (PSG) findings, including sleep architecture, "
        "oxygen saturation trends, and respiratory event analysis. Results should be interpreted in the context "
        "of the patient’s clinical presentation. If clinically indicated, correlation with symptoms and follow-up "
        "evaluation is recommended."
    )

    doc = Document()
    doc.add_heading(f"Patient {pid} – PSG Clinical Report", level=1)
    doc.add_paragraph(intro_en)

    # Sleep Summary
    dm = summary.get("doctor_metrics", {})
    add_kv_table(doc, "Sleep Summary", [
        ("Total Recording Time (TRT, min)", fmt(dm.get("TRT_min"), 1)),
        ("Sleep Period Time (SPT, min)", fmt(dm.get("SPT_min"), 1)),
        ("Total Sleep Time (TST, min)", fmt(dm.get("TST_min"), 1)),
        ("Sleep Efficiency (%)", fmt(dm.get("SE_pct"), 1)),
        ("Sleep Onset Latency (SOL, min)", fmt(dm.get("SOL_min"), 1)),
        ("REM Latency (min)", fmt(dm.get("REM_latency_min"), 1)),
        ("WASO (min)", fmt(dm.get("WASO_min"), 1)),
        ("Total Wake Time (TWT, min)", fmt(dm.get("TWT_min"), 1)),
    ])

    # Sleep Stages
    mins = dm.get("mins", {})
    TST = dm.get("TST_min") or 0

    add_title(doc, "Sleep Stages")
    t = doc.add_table(rows=1, cols=3)
    style_table(t)
    t.rows[0].cells[0].text = "Stage"
    t.rows[0].cells[1].text = "Minutes"
    t.rows[0].cells[2].text = "Percent of TST (%)"

    stage_rows = [
        ("Wake", mins.get("0", "Not available"), ""),
        ("N1",   mins.get("1", "Not available"), ""),
        ("N2",   mins.get("2", "Not available"), ""),
        ("N3",   mins.get("3", "Not available"), ""),
        ("REM",  mins.get("4", "Not available"), ""),
    ]
    for stage, minute_val, _ in stage_rows:
        rr = t.add_row().cells
        rr[0].text = stage
        rr[1].text = str(minute_val)
        if stage == "Wake":
            rr[2].text = ""
        else:
            try:
                mv = float(minute_val)
                rr[2].text = fmt((mv / TST) * 100, 1) if TST else "Not available"
            except:
                rr[2].text = "Not available"

    # SpO2 Summary
    sg = safe_get(summary, "signal_summary_doctor.global", {})
    add_kv_table(doc, "SpO₂ Summary", [
        ("Mean SpO₂ (%)", fmt(sg.get("spo2_mean"), 1)),
        ("Minimum SpO₂ (%)", fmt(sg.get("spo2_min"), 0)),
        ("Time <92% (min)", fmt(sg.get("t92_min"), 2)),
        ("Time <90% (min)", fmt(sg.get("t90_min"), 2)),
        ("Time <88% (min)", fmt(sg.get("t88_min"), 2)),
        ("Time <85% (min)", fmt(sg.get("t85_min"), 2)),
        ("ODI3 event count", fmt(sg.get("odi3_event_count"), 0)),
        ("ODI4 event count", fmt(sg.get("odi4_event_count"), 0)),
    ])

    # Respiratory Events (AHI + counts)
    ahi = apnea.get("ahi_sleep_only", {})
    counts = apnea.get("counts_sleep_only", {})
    dur_apnea = safe_get(apnea, "durations_sleep_only.apnea", {})

    add_kv_table(doc, "Respiratory Events (Sleep-only)", [
        ("AHI Total (events/hour)", fmt(ahi.get("total_per_h"), 2)),
        ("AHI REM (events/hour)", fmt(ahi.get("rem_ahi"), 2)),
        ("AHI NREM (events/hour)", fmt(ahi.get("nrem_ahi"), 2)),
        ("Apnea count", fmt(counts.get("apnea"), 0)),
        ("Hypopnea count", fmt(counts.get("hypopnea"), 0)),
        ("Total events (Apnea+Hypopnea)", fmt(counts.get("apnea_plus_hyp"), 0)),
        ("Apnea mean duration (sec)", fmt(dur_apnea.get("mean_sec"), 1)),
        ("Apnea max duration (sec)", fmt(dur_apnea.get("max_sec"), 1)),
        ("Apnea total duration (min)", fmt(dur_apnea.get("total_min"), 2)),
    ])

    # CSV tables (optional)
    if paths["resp_summary_csv"].exists():
        add_df_table(doc, "Respiratory Summary Table", pd.read_csv(paths["resp_summary_csv"]))
    else:
        add_title(doc, "Respiratory Summary Table")
        doc.add_paragraph("Not available")

    if paths["resp_remnrem_csv"].exists():
        add_df_table(doc, "REM / NREM Respiratory Table", pd.read_csv(paths["resp_remnrem_csv"]))
    else:
        add_title(doc, "REM / NREM Respiratory Table")
        doc.add_paragraph("Not available")

    if paths["resp_position_csv"].exists():
        add_df_table(doc, "Positional Respiratory Table", pd.read_csv(paths["resp_position_csv"]))
    else:
        add_title(doc, "Positional Respiratory Table")
        doc.add_paragraph("Not available")

    # Optional raw txt
    if paths["report_txt"].exists():
        add_title(doc, "Model Output (Raw Text)")
        raw = paths["report_txt"].read_text(encoding="utf-8", errors="ignore")
        doc.add_paragraph(raw[:8000])

    out_path = OUT_DIR / f"hasta_{pid}_english_report.docx"
    doc.save(out_path)

    if missing:
        print(f"[OK] {out_path.name} | Missing (non-critical): {missing}")
    else:
        print(f"[OK] {out_path.name}")

def run_all():
    ids = list_patient_ids()
    print(f"Found {len(ids)} patients.")
    for pid in ids:
        generate_one_report(pid)

if __name__ == "__main__":
    run_all()
    if not APNEA_DIR.exists():
        raise FileNotFoundError(f"APNEA_DIR not found: {APNEA_DIR}")
    if not SUMMARY_DIR.exists():
        raise FileNotFoundError(f"SUMMARY_DIR not found: {SUMMARY_DIR}")

    ids = list_patient_ids()
    print(f"Found {len(ids)} patients.")

    ids = ids[:5]  # ✅ sadece ilk 50
    print(f"Running only first {len(ids)} patients...")

 