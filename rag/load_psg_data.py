# rag/load_psg_data.py
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List


# ---------------------------
# Helpers
# ---------------------------

def _read_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _project_root() -> Path:
    """
    Assumes this file is located at: <root>/rag/load_psg_data.py
    So project root is parent of 'rag'.
    """
    return Path(__file__).resolve().parent.parent


def _resolve_base(base_dir: Optional[str]) -> Path:
    return Path(base_dir) if base_dir else _project_root()


# ---------------------------
# New: folder-aware discovery
# ---------------------------

def _default_data_dirs(root: Path) -> Dict[str, Path]:
    """
    Project structure in your screenshots:
      - APNEA_EVENTNET/  (apnea_report.json + csv tables)
      - TEST_OUTPUT_DOCTOR_MODE_AUTOPS.../ (summary.json + report.txt + ece/epochs csv)
    """
    return {
        "apnea_dir": root / "APNEA_EVENTNET",
        "test_dir": root / "TEST_OUTPUT_DOCTOR_MODE_AUTOPS",  # adjust if exact name differs
        "root": root,
        "data": root / "data",
        "data2": root / "data2",
    }


def list_patient_ids(base_dir: Optional[str] = None) -> List[str]:
    """
    Returns patient IDs discovered from APNEA_EVENTNET/hasta_<id>_apnea_report.json.
    This is the safest canonical list in your structure.
    """
    root = _resolve_base(base_dir)
    dirs = _default_data_dirs(root)
    apnea_dir = dirs["apnea_dir"]

    if not apnea_dir.exists():
        # fallback: try legacy root/data/data2
        # (still returns empty if not found)
        apnea_dir = root

    ids = set()
    for p in apnea_dir.glob("hasta_*_apnea_report.json"):
        m = re.match(r"hasta_(\d+)_apnea_report\.json$", p.name)
        if m:
            ids.add(m.group(1))
    return sorted(ids, key=lambda x: int(x))


def _first_existing(paths: List[Path]) -> Optional[Path]:
    return next((p for p in paths if p.exists()), None)


# ---------------------------
# Legacy: your original logic (kept)
# ---------------------------

def _candidate_paths(patient_id: str, base_dir: Optional[Path] = None) -> Tuple[Path, Path]:
    """
    Legacy candidates for (sleep_summary_json, resp_apnea_json).
    Search order: root -> data -> data2
    """
    root = base_dir or _project_root()

    sleep_name = f"hasta_{patient_id}_summary.json"
    resp_name = f"hasta_{patient_id}_apnea_report.json"

    # 1) root
    p1_sleep = root / sleep_name
    p1_resp = root / resp_name

    # 2) data folders
    p2_sleep = root / "data" / sleep_name
    p2_resp = root / "data" / resp_name

    p3_sleep = root / "data2" / sleep_name
    p3_resp = root / "data2" / resp_name

    sleep_candidates = [p1_sleep, p2_sleep, p3_sleep]
    resp_candidates = [p1_resp, p2_resp, p3_resp]

    sleep_path = next((p for p in sleep_candidates if p.exists()), p1_sleep)
    resp_path = next((p for p in resp_candidates if p.exists()), p1_resp)

    return sleep_path, resp_path


# ---------------------------
# Updated: correct folder search for YOUR project
# ---------------------------

def _candidate_paths_project(patient_id: str, base_dir: Optional[str] = None) -> Tuple[Path, Path]:
    """
    Returns candidate paths for (sleep_summary_json, resp_apnea_json)
    using your actual folders first:
      - sleep_summary_json: TEST_OUTPUT.../hasta_<id>_summary.json  (preferred)
      - resp_apnea_json:    APNEA_EVENTNET/hasta_<id>_apnea_report.json (preferred)
    then fallback to legacy root/data/data2.
    """
    root = _resolve_base(base_dir)
    dirs = _default_data_dirs(root)

    sleep_name = f"hasta_{patient_id}_summary.json"
    resp_name = f"hasta_{patient_id}_apnea_report.json"

    # preferred
    preferred_sleep = [
        dirs["test_dir"] / sleep_name,
        dirs["root"] / sleep_name,
        dirs["data"] / sleep_name,
        dirs["data2"] / sleep_name,
    ]
    preferred_resp = [
        dirs["apnea_dir"] / resp_name,
        dirs["root"] / resp_name,
        dirs["data"] / resp_name,
        dirs["data2"] / resp_name,
    ]

    sleep_path = _first_existing(preferred_sleep) or preferred_sleep[0]
    resp_path = _first_existing(preferred_resp) or preferred_resp[0]
    return sleep_path, resp_path


def load_sleep_json(patient_id: str, base_dir: Optional[str] = None) -> Dict[str, Any]:
    """
    Load sleep summary JSON.
    Expected filename: hasta_<id>_summary.json
    Preferred location: TEST_OUTPUT.../
    """
    sleep_path, _ = _candidate_paths_project(patient_id, base_dir)

    if not sleep_path.exists():
        raise FileNotFoundError(
            f"Sleep summary JSON not found for patient_id={patient_id}. "
            f"Expected: {sleep_path}"
        )

    return _read_json(sleep_path)


def load_resp_json(patient_id: str, base_dir: Optional[str] = None) -> Dict[str, Any]:
    """
    Load respiratory analysis JSON.
    Expected filename: hasta_<id>_apnea_report.json
    Preferred location: APNEA_EVENTNET/
    """
    _, resp_path = _candidate_paths_project(patient_id, base_dir)

    if not resp_path.exists():
        raise FileNotFoundError(
            f"Respiratory JSON not found for patient_id={patient_id}. "
            f"Expected: {resp_path}"
        )

    return _read_json(resp_path)


def load_patient_jsons(
    patient_id: str,
    base_dir: Optional[str] = None,
    *,
    debug: bool = True,
    strict_patient_id_check: bool = True,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Convenience loader: returns (sleep_json, resp_json).
    """
    sleep_path, resp_path = _candidate_paths_project(patient_id, base_dir)

    if debug:
        print(f"[load_psg_data] patient_id = {patient_id}")
        print(f"[load_psg_data] sleep_path = {sleep_path}")
        print(f"[load_psg_data] resp_path  = {resp_path}")

    if not sleep_path.exists():
        raise FileNotFoundError(
            f"Sleep summary JSON not found for patient_id={patient_id}. "
            f"Expected: {sleep_path}"
        )
    if not resp_path.exists():
        raise FileNotFoundError(
            f"Respiratory JSON not found for patient_id={patient_id}. "
            f"Expected: {resp_path}"
        )

    sleep_json = _read_json(sleep_path)
    resp_json = _read_json(resp_path)

    if strict_patient_id_check:
        req = str(patient_id).strip()

        sleep_pid = str(sleep_json.get("patient_id", "")).strip()
        resp_pid = str(resp_json.get("patient_id", "")).strip()

        if sleep_pid and sleep_pid != req:
            raise ValueError(
                f"Sleep JSON patient_id mismatch: expected {req}, got {sleep_pid}. File: {sleep_path}"
            )
        if resp_pid and resp_pid != req:
            raise ValueError(
                f"Resp JSON patient_id mismatch: expected {req}, got {resp_pid}. File: {resp_path}"
            )

    return sleep_json, resp_json


# ---------------------------
# New: Bundle loader for RAG (JSON + CSV + TXT paths)
# ---------------------------

def load_patient_bundle(
    patient_id: str,
    base_dir: Optional[str] = None,
    *,
    debug: bool = False,
) -> Dict[str, Any]:
    """
    Loads all patient-related artifacts as text/json for chunking & RAG indexing.

    Returns:
      {
        "patient_id": "...",
        "paths": {...},
        "sleep_json": {...} or None,
        "resp_json": {...} or None,
        "test_report_txt": "..." or None,
        "tables": {filename: "raw text preview"}  # OPTIONAL: keep as text; chunker can handle
      }
    """
    root = _resolve_base(base_dir)
    dirs = _default_data_dirs(root)

    # Main JSONs
    sleep_path, resp_path = _candidate_paths_project(patient_id, base_dir)

    # Extra files in your screenshots
    test_report_path = dirs["test_dir"] / f"hasta_{patient_id}_report.txt"

    # APNEA_EVENTNET tables
    apnea_table_names = [
        f"hasta_{patient_id}_resp_summary_table.csv",
        f"hasta_{patient_id}_resp_rem_nrem_table.csv",
        f"hasta_{patient_id}_resp_position_table.csv",
        f"hasta_{patient_id}_apnea_predicted_segments.csv",
    ]
    apnea_table_paths = [dirs["apnea_dir"] / n for n in apnea_table_names]

    # TEST_OUTPUT extras
    test_csv_names = [
        f"hasta_{patient_id}_ece_bins_model.csv",
        f"hasta_{patient_id}_epochs_full.csv",
    ]
    test_csv_paths = [dirs["test_dir"] / n for n in test_csv_names]

    bundle = {
        "patient_id": str(patient_id),
        "paths": {
            "sleep_summary_json": sleep_path,
            "resp_apnea_json": resp_path,
            "test_report_txt": test_report_path,
            "apnea_tables": apnea_table_paths,
            "test_csvs": test_csv_paths,
        },
        "sleep_json": None,
        "resp_json": None,
        "test_report_txt": None,
        "tables_text": {},  # key=filename, value=text
    }

    if debug:
        print(f"[bundle] patient_id={patient_id}")
        for k, v in bundle["paths"].items():
            print(f"  - {k}: {v}")

    if sleep_path.exists():
        bundle["sleep_json"] = _read_json(sleep_path)
    if resp_path.exists():
        bundle["resp_json"] = _read_json(resp_path)
    if test_report_path.exists():
        bundle["test_report_txt"] = _read_text(test_report_path)

    # Keep tables as raw text (simple & robust for RAG)
    for p in apnea_table_paths + test_csv_paths:
        if p.exists():
            bundle["tables_text"][p.name] = _read_text(p)

    return bundle
