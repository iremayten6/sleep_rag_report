# rag/prompt.py
from __future__ import annotations
from typing import Dict, Any, Optional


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


def _severity_from_ahi(ahi: Optional[float]) -> str:
    if ahi is None:
        return "Not available"
    if ahi < 5:
        return "No OSA (AHI < 5)"
    if ahi < 15:
        return "Mild OSA (AHI 5–15)"
    if ahi < 30:
        return "Moderate OSA (AHI 15–30)"
    return "Severe OSA (AHI ≥ 30)"


def _fmt(x: Any, nd: int = 1) -> str:
    try:
        if x is None:
            return ""
        if isinstance(x, (int, float)):
            return f"{x:.{nd}f}"
        s = str(x).strip()
        return "" if s.lower() in {"", "nan", "none"} else s
    except:
        return ""


def _line(label: str, value: Any, unit: str = "", nd: int = 1) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        v = _fmt(value, nd)
    else:
        v = _fmt(value, nd)
    if not v:
        return ""
    return f"- {label}: {v}{unit}".rstrip()


def _ratio_comment(rem_ahi: Optional[float], nrem_ahi: Optional[float]) -> str:
    """
    REM AHI belirgin yüksekse 'REM-related worsening' yorumu için yardımcı.
    """
    if rem_ahi is None or nrem_ahi is None:
        return ""
    if nrem_ahi <= 0:
        return ""
    if rem_ahi >= nrem_ahi * 1.5:
        return "REM-related worsening is present (REM AHI markedly higher than NREM AHI)."
    return ""


def _positional_comment(ahi_supine: Optional[float], ahi_left: Optional[float], ahi_right: Optional[float]) -> str:
    """
    Supine AHI belirgin yüksekse supine-predominant yorum.
    """
    sup = ahi_supine
    lat_vals = [v for v in [ahi_left, ahi_right] if v is not None and v > 0]
    if sup is None or not lat_vals:
        return ""
    lat = sum(lat_vals) / len(lat_vals)
    if lat > 0 and sup >= lat * 1.5:
        return "A supine-predominant pattern is suggested (events increase in the supine position)."
    return ""


def _desat_comment(spo2_min: Optional[float]) -> str:
    if spo2_min is None:
        return ""
    if spo2_min < 80:
        return "Marked oxygen desaturation was observed during sleep."
    if spo2_min < 90:
        return "Clinically relevant oxygen desaturation was observed during sleep."
    return ""


def get_report_prompts(patient_data: Dict[str, Any], context_text: str) -> Dict[str, str]:
    """
    report_generator.py -> patient_data:
      {
        "patient_id": pid,
        "sleep": summary_json,
        "resp": apnea_report_json,
        "facts": extracted_facts
      }
    """
    pid = str(patient_data.get("patient_id", "")).strip()
    facts = patient_data.get("facts", {}) or {}

    # Pull numeric facts for analysis (optional)
    ahi_total = _as_float(facts.get("ahi_total"))
    ahi_rem = _as_float(facts.get("ahi_rem"))
    ahi_nrem = _as_float(facts.get("ahi_nrem"))
    ahi_supine = _as_float(facts.get("ahi_supine"))
    ahi_left = _as_float(facts.get("ahi_left"))
    ahi_right = _as_float(facts.get("ahi_right"))
    spo2_min = _as_float(facts.get("spo2_min"))

    severity_label = _severity_from_ahi(ahi_total)

    # Build FACTS block (only non-empty lines)
    lines = []

    # Timing & sleep metrics
    lines.append(_line("Test start", facts.get("test_start")))
    lines.append(_line("Test end", facts.get("test_end")))
    lines.append(_line("Total recording time (TRT)", facts.get("trt_min"), " min", nd=1))
    lines.append(_line("Total sleep time (TST)", facts.get("tst_min"), " min", nd=1))
    lines.append(_line("Sleep onset latency (SOL)", facts.get("sol_min"), " min", nd=1))
    lines.append(_line("Sleep efficiency", facts.get("se_pct"), " %", nd=1))
    lines.append(_line("REM latency", facts.get("rem_latency_min"), " min", nd=1))
    lines.append(_line("WASO", facts.get("waso_min"), " min", nd=1))

    # Sleep stages (mins + %)
    for st in ["N1", "N2", "N3", "REM"]:
        m = facts.get(f"{st.lower()}_min")
        p = facts.get(f"{st.lower()}_pct")
        mm = _fmt(m, 1)
        pp = _fmt(p, 1)
        if mm and pp:
            lines.append(f"- {st}: {mm} min ({pp}%)")
        elif mm:
            lines.append(f"- {st}: {mm} min")
        elif pp:
            lines.append(f"- {st}: {pp}%")

    # Respiratory
    lines.append(_line("Total respiratory events", facts.get("resp_events_total"), "", nd=0))
    lines.append(_line("Obstructive apnea", facts.get("oa_count"), "", nd=0))
    lines.append(_line("Central apnea", facts.get("ca_count"), "", nd=0))
    lines.append(_line("Mixed apnea", facts.get("ma_count"), "", nd=0))
    lines.append(_line("Hypopnea", facts.get("hypopnea_count"), "", nd=0))
    lines.append(_line("AHI (total)", facts.get("ahi_total"), " /h", nd=2))
    lines.append(_line("AHI (REM)", facts.get("ahi_rem"), " /h", nd=2))
    lines.append(_line("AHI (NREM)", facts.get("ahi_nrem"), " /h", nd=2))
    lines.append(_line("Longest apnea", facts.get("longest_apnea_sec"), " sec", nd=1))

    # Positional AHI
    lines.append(_line("Supine AHI", facts.get("ahi_supine"), " /h", nd=2))
    lines.append(_line("Left lateral AHI", facts.get("ahi_left"), " /h", nd=2))
    lines.append(_line("Right lateral AHI", facts.get("ahi_right"), " /h", nd=2))

    # Oxygen & HR
    lines.append(_line("Wake SpO₂", facts.get("spo2_wake"), " %", nd=0))
    lines.append(_line("Mean SpO₂", facts.get("spo2_mean"), " %", nd=1))
    lines.append(_line("Minimum SpO₂", facts.get("spo2_min"), " %", nd=0))
    lines.append(_line("Time <90% SpO₂", facts.get("t90_min"), " min", nd=2))
    lines.append(_line("Time <88% SpO₂", facts.get("t88_min"), " min", nd=2))
    lines.append(_line("Heart rate mean", facts.get("hr_mean"), " bpm", nd=0))
    lines.append(_line("Heart rate min", facts.get("hr_min"), " bpm", nd=0))
    lines.append(_line("Heart rate max", facts.get("hr_max"), " bpm", nd=0))

    facts_block = "\n".join([ln for ln in lines if ln])

    # Comments (computed, not invented)
    rem_comment = _ratio_comment(ahi_rem, ahi_nrem)
    pos_comment = _positional_comment(ahi_supine, ahi_left, ahi_right)
    desat_comment = _desat_comment(spo2_min)

    system = (
        "You are a board-certified sleep medicine physician.\n"
        "Write a formal overnight polysomnography (PSG) report in professional medical English.\n"
        "CRITICAL RULES:\n"
        "- Use ONLY the provided FACTS and guideline context.\n"
        "- Do NOT invent any values or times.\n"
        "- Do NOT write placeholders like 'Not available'. If something is missing, OMIT that sentence.\n"
        "- Always end with a 'CONCLUSION / IMPRESSION' section with bullet points.\n"
        "- Keep the report concise and clinically specific.\n"
    )

    user = f"""
Write the PSG narrative report for Patient {pid}.

Required structure:
1) Method: Overnight spontaneous sleep PSG with video monitoring, respiratory signals, and bilateral leg EMG.
   The study was manually scored according to AASM 2020 (AASM Manual v2.6).
2) Study timing + key sleep metrics (include only those present in FACTS).
3) Sleep architecture summary (objective). If N3 is low relative to typical distribution, you may mention reduced deep NREM.
4) Respiratory analysis: event counts + AHI + severity label.
5) REM/NREM and positional patterns only if supported by FACTS.
6) Oxygen saturation summary and clinical relevance if supported by FACTS.
7) Heart rate summary only if supported by FACTS.
8) CONCLUSION / IMPRESSION: 2–6 bullet points, clinically specific, no generic filler.

OSA severity label MUST match AHI:
- {severity_label}

FACTS (authoritative):
{facts_block}

Computed interpretation hints (use only if consistent with FACTS):
- {rem_comment}
- {pos_comment}
- {desat_comment}

Guideline context (phrasing only):
{context_text}

Output rules:
- Plain English paragraphs (no JSON)
- End with:
  CONCLUSION / IMPRESSION:
  - bullet points
""".strip()

    return {"system": system, "user": user}
