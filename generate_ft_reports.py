import json
import re
from pathlib import Path
from typing import Dict, Any, List

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt

from mlx_lm import load, generate


BASE_DIR = Path(__file__).resolve().parent

SUMMARY_DIR = BASE_DIR / "TEST_OUTPUT_DOCTOR_MODE_AUTOPSGRESULTS"
APNEA_DIR = BASE_DIR / "APNEA_EVENTNET"
OUT_DIR = BASE_DIR / "ft_reports_produced"
OUT_DIR.mkdir(exist_ok=True)

MODEL_PATH = "mlx-community/Meta-Llama-3-8B-Instruct-4bit"
ADAPTER_PATH = BASE_DIR / "adapters"

print("🚀 Fine-tuned model yükleniyor...")
model, tokenizer = load(str(MODEL_PATH), adapter_path=str(ADAPTER_PATH))


def _read_json(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _fmt(x: Any, nd: int = 2) -> str:
    try:
        if x is None or str(x).lower() in {"nan", "none", ""}:
            return "Not available"
        if isinstance(x, (int, float)):
            return f"{x:.{nd}f}"
        return str(x)
    except Exception:
        return "Not available"


def _safe_float(x: Any, default: float = 0.0) -> float:
    try:
        if x is None or str(x).lower() in {"nan", "none", ""}:
            return default
        return float(x)
    except Exception:
        return default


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

    t.rows[0].cells[0].text = "Parameter"
    t.rows[0].cells[1].text = "Value"

    for k, v in rows:
        rr = t.add_row().cells
        rr[0].text = str(k)
        rr[1].text = str(v)


def add_df_table(doc, title: str, df: pd.DataFrame):
    add_title(doc, title)

    if df is None or df.empty:
        doc.add_paragraph("Not available")
        return

    t = doc.add_table(rows=1, cols=len(df.columns))
    style_table(t)

    for j, col in enumerate(df.columns):
        t.rows[0].cells[j].text = str(col)

    for _, row in df.iterrows():
        rr = t.add_row().cells
        for j, col in enumerate(df.columns):
            rr[j].text = _fmt(row[col], 2)


def list_patient_ids() -> List[str]:
    ids = set()

    if not APNEA_DIR.exists():
        return []

    for p in APNEA_DIR.glob("hasta_*_apnea_report.json"):
        m = re.search(r"hasta_(\d+)_apnea_report\.json", p.name)
        if m:
            ids.add(m.group(1))

    return sorted(list(ids), key=lambda x: int(x))


def clean_llm_report(text: str) -> str:
    text = re.sub(r"<\|.*?\|>", "", text)

    text = text.replace("assistant", "")
    text = text.replace("system", "")
    text = text.replace("user", "")
    text = text.replace("!", "")

    start = text.find("**Method:**")
    if start == -1:
        start = text.find("Method:")

    if start != -1:
        text = text[start:]

    method_positions = [m.start() for m in re.finditer(r"\*?\*?Method:\*?\*?", text)]
    if len(method_positions) > 1:
        text = text[:method_positions[1]]

    table_idx = text.find("Tables")
    if table_idx != -1:
        text = text[:table_idx]

    bad_starts = [
        "You're welcome",
        "I'd be happy",
        "Thank you",
        "Let me know",
        "I can help",
        "Here is",
        "Here’s",
        "Sure",
        "Of course"
    ]

    lines = []

    for line in text.splitlines():
        line = line.strip()

        if not line:
            continue

        if line in {"!", "!!", "!!!"}:
            continue

        if line.lower() in {"assistant", "system", "user"}:
            continue

        if any(line.startswith(bad) for bad in bad_starts):
            continue

        lines.append(line)

    return "\n".join(lines).strip()


def make_safe_conclusion(facts: dict) -> str:
    ahi = _safe_float(facts.get("ahi_raw"), 0.0)
    spo2_min = _safe_float(facts.get("spo2_min"), 0.0)
    t90 = _safe_float(facts.get("t90_min"), 0.0)
    t88 = _safe_float(facts.get("t88_min"), 0.0)

    if ahi < 5:
        ahi_text = f"The AHI of {facts['ahi']}/h is within the normal range and does not meet criteria for OSA."
    elif ahi < 15:
        ahi_text = f"The AHI of {facts['ahi']}/h is consistent with mild OSA."
    elif ahi < 30:
        ahi_text = f"The AHI of {facts['ahi']}/h is consistent with moderate OSA."
    else:
        ahi_text = f"The AHI of {facts['ahi']}/h is consistent with severe OSA."

    if spo2_min < 90 or t90 > 0 or t88 > 0:
        oxy_text = (
            f"Oxygen desaturation was observed, with minimum SpO2 of "
            f"{facts['spo2_min']}%, T90 of {facts['t90_min']} minutes, "
            f"and T88 of {facts['t88_min']} minutes."
        )
    else:
        oxy_text = "Oxygen saturation remained within an acceptable range during the study."

    return f"""**CONCLUSION / IMPRESSION:**
• {ahi_text}
• Sleep efficiency was {facts["se"]}%.
• {oxy_text}
• REM/NREM and positional findings should be interpreted together with the respiratory tables.
• Clinical correlation is recommended."""


def generate_narrative_with_ft_model(facts: dict) -> str:
    prompt_content = f"""
You are a clinical PSG report writer.

TASK:
Generate ONLY the narrative part of the final PSG clinical report.
Do NOT write the conclusion section.
Do NOT chat.
Do NOT explain.
Do NOT ask questions.
Do NOT add assistant/user/system messages.
Do NOT invent values.
Use ONLY the values provided in FACTS.
Follow the REQUIRED OUTPUT FORMAT exactly.

FACTS:
{json.dumps(facts, indent=2)}

REQUIRED OUTPUT FORMAT:

**Method:** Overnight spontaneous sleep polysomnography (PSG) with video monitoring, respiratory signals, and bilateral leg EMG. The study was manually scored according to the American Academy of Sleep Medicine (AASM) 2020 guidelines.

**Study Timing and Key Sleep Metrics:**
* Total recording time (TRT): {facts["trt"]} minutes
* Total sleep time (TST): {facts["tst"]} minutes
* Sleep onset latency (SOL): {facts["sol"]} minutes
* Sleep efficiency: {facts["se"]}%

**Sleep Architecture Summary:** Write one concise sentence based only on N1, N2, N3 and REM percentages.

**Respiratory Analysis:**
* Total respiratory events: {facts["events"]}
* Obstructive apnea: {facts["oa"]}
* Hypopnea: {facts["hypopnea"]}
* Apnea-hypopnea index (AHI): {facts["ahi"]}/h

**REM/NREM and Positional Patterns:** Write one concise sentence based only on the supplied REM/NREM and positional data.

**Oxygen Saturation Summary:** Write one concise sentence using mean SpO2, minimum SpO2, T90 and T88.

**Heart Rate Summary:** Write one concise sentence using heart rate values only.

STOP after Heart Rate Summary.
Do NOT write CONCLUSION / IMPRESSION.
Return only the report text.
"""

    messages = [
        {
            "role": "system",
            "content": "You generate concise, factual clinical PSG reports using only provided structured data."
        },
        {
            "role": "user",
            "content": prompt_content
        }
    ]

    prompt = tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True
    )

    response = generate(
        model,
        tokenizer,
        prompt=prompt,
        max_tokens=500,
        verbose=False,
        #temp= 0.1
    )

    response = clean_llm_report(response)

    idx = response.find("**CONCLUSION / IMPRESSION:**")
    if idx != -1:
        response = response[:idx].strip()

    idx = response.find("CONCLUSION / IMPRESSION:")
    if idx != -1:
        response = response[:idx].strip()

    response = response + "\n\n" + make_safe_conclusion(facts)

    return response.strip()


def add_narrative_to_doc(doc: Document, narrative: str):
    for line in narrative.split("\n"):
        line = line.strip()

        if not line:
            continue

        if line.startswith("**") and ":**" in line:
            title, rest = line.split(":**", 1)
            title = title.replace("**", "").strip() + ":"
            rest = rest.strip()

            p = doc.add_paragraph()
            run = p.add_run(title)
            run.bold = True

            if rest:
                p.add_run(" " + rest)

        elif line.startswith("**") and line.endswith("**"):
            p = doc.add_paragraph()
            p.add_run(line.replace("**", "")).bold = True

        elif line.startswith("* "):
            doc.add_paragraph(line[2:], style="List Bullet")

        elif line.startswith("• "):
            doc.add_paragraph(line[2:], style="List Bullet")

        else:
            doc.add_paragraph(line)


def generate_one(pid: str):
    sleep_p = SUMMARY_DIR / f"hasta_{pid}_summary.json"
    resp_p = APNEA_DIR / f"hasta_{pid}_apnea_report.json"

    if not sleep_p.exists() or not resp_p.exists():
        print(f"[SKIP] Hasta {pid}: JSON dosyaları eksik.")
        return

    sleep_json = _read_json(sleep_p)
    resp_json = _read_json(resp_p)

    dm = sleep_json.get("doctor_metrics", {}) or {}
    global_sig = (sleep_json.get("signal_summary_doctor", {}) or {}).get("global", {}) or {}
    counts = resp_json.get("counts_sleep_only", {}) or {}

    ahi_raw = resp_json.get("ahi_sleep_only", {}).get("total_per_h") or 0

    mins = dm.get("mins", {}) or {}
    tst_val = _safe_float(dm.get("TST_min"), 1.0)

    if tst_val <= 0:
        tst_val = 1.0

    facts = {
        "pid": pid,

        "trt": _fmt(dm.get("TRT_min"), 1),
        "tst": _fmt(dm.get("TST_min"), 1),
        "sol": _fmt(dm.get("SOL_min"), 1),
        "se": _fmt(dm.get("SE_pct"), 1),

        "n1_min": _fmt(mins.get("1"), 1),
        "n2_min": _fmt(mins.get("2"), 1),
        "n3_min": _fmt(mins.get("3"), 1),
        "rem_min": _fmt(mins.get("4"), 1),

        "n1_pct": _fmt((_safe_float(mins.get("1")) / tst_val) * 100, 1),
        "n2_pct": _fmt((_safe_float(mins.get("2")) / tst_val) * 100, 1),
        "n3_pct": _fmt((_safe_float(mins.get("3")) / tst_val) * 100, 1),
        "rem_pct": _fmt((_safe_float(mins.get("4")) / tst_val) * 100, 1),

        "ahi_raw": ahi_raw,
        "ahi": _fmt(ahi_raw, 2),

        "events": _fmt(counts.get("apnea_plus_hyp"), 0),
        "oa": _fmt(counts.get("obstructive_apnea") or counts.get("apnea"), 0),
        "hypopnea": _fmt(counts.get("hypopnea"), 0),

        "spo2_mean": _fmt(global_sig.get("spo2_mean"), 1),
        "spo2_min": _fmt(global_sig.get("spo2_min"), 0),
        "t92_min": _fmt(global_sig.get("t92_min"), 2),
        "t90_min": _fmt(global_sig.get("t90_min"), 2),
        "t88_min": _fmt(global_sig.get("t88_min"), 2),
        "t85_min": _fmt(global_sig.get("t85_min"), 2),

        "hr_mean": _fmt(global_sig.get("hr_mean"), 0),
        "hr_min": _fmt(global_sig.get("hr_min"), 0),
        "hr_max": _fmt(global_sig.get("hr_max"), 0),
    }

    print(f"✍️ Hasta {pid} için fine-tuned model rapor yazıyor...")

    narrative = generate_narrative_with_ft_model(facts)

    doc = Document()
    doc.add_heading(f"Patient {pid} – PSG Clinical Report", level=1)

    add_narrative_to_doc(doc, narrative)

    doc.add_page_break()
    doc.add_heading("Tables", level=1)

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

    add_title(doc, "Sleep Stages")

    t = doc.add_table(rows=1, cols=3)
    style_table(t)

    t.rows[0].cells[0].text = "Stage"
    t.rows[0].cells[1].text = "Minutes"
    t.rows[0].cells[2].text = "Percent of TST (%)"

    for stage, key in [
        ("Wake", "0"),
        ("N1", "1"),
        ("N2", "2"),
        ("N3", "3"),
        ("REM", "4")
    ]:
        mv = _safe_float(mins.get(key), 0.0)

        rr = t.add_row().cells
        rr[0].text = stage
        rr[1].text = _fmt(mv, 1)

        if stage == "Wake":
            rr[2].text = ""
        else:
            rr[2].text = _fmt((mv / tst_val) * 100, 1)

    add_kv_table(doc, "SpO₂ Summary", [
        ("Mean SpO₂ (%)", _fmt(global_sig.get("spo2_mean"), 1)),
        ("Minimum SpO₂ (%)", _fmt(global_sig.get("spo2_min"), 0)),
        ("Time <92% (min)", _fmt(global_sig.get("t92_min"), 2)),
        ("Time <90% (min)", _fmt(global_sig.get("t90_min"), 2)),
        ("Time <88% (min)", _fmt(global_sig.get("t88_min"), 2)),
        ("Time <85% (min)", _fmt(global_sig.get("t85_min"), 2)),
        ("ODI3 event count", _fmt(global_sig.get("odi3_event_count"), 0)),
        ("ODI4 event count", _fmt(global_sig.get("odi4_event_count"), 0)),
    ])

    add_kv_table(doc, "Respiratory Events (Sleep-only)", [
        ("AHI Total (events/hour)", _fmt(resp_json.get("ahi_sleep_only", {}).get("total_per_h"), 2)),
        ("AHI REM (events/hour)", _fmt(resp_json.get("ahi_sleep_only", {}).get("rem_per_h"), 2)),
        ("AHI NREM (events/hour)", _fmt(resp_json.get("ahi_sleep_only", {}).get("nrem_per_h"), 2)),
        ("Apnea count", _fmt(counts.get("apnea"), 0)),
        ("Hypopnea count", _fmt(counts.get("hypopnea"), 0)),
        ("Total events (Apnea+Hypopnea)", _fmt(counts.get("apnea_plus_hyp"), 0)),
        ("Apnea max duration (sec)", _fmt(resp_json.get("duration_stats", {}).get("apnea_max_sec"), 1)),
    ])

    csv_map = {
        "Respiratory Summary Table": APNEA_DIR / f"hasta_{pid}_resp_summary_table.csv",
        "REM / NREM Respiratory Table": APNEA_DIR / f"hasta_{pid}_resp_rem_nrem_table.csv",
        "Positional Respiratory Table": APNEA_DIR / f"hasta_{pid}_resp_position_table.csv",
    }

    for title, csv_path in csv_map.items():
        if csv_path.exists():
            add_df_table(doc, title, pd.read_csv(csv_path))
        else:
            print(f"[WARN] CSV bulunamadı: {csv_path.name}")

    out_path = OUT_DIR / f"{pid}_report.docx"
    doc.save(out_path)

    print(f"[OK] {out_path}")


def run_all():
    ids = list_patient_ids()
    print(f"📊 {len(ids)} hasta bulundu. Üretim başlıyor...")

    for pid in ids:
        try:
            generate_one(pid)
        except Exception as e:
            print(f"[ERR] Hasta {pid}: {e}")


if __name__ == "__main__":
    run_all()