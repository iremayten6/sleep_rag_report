# rag/diagnosis_rules.py

from typing import Any, Dict, Optional


def _to_float(x: Any, default: Optional[float] = None) -> Optional[float]:
    """Güvenli float dönüşümü."""
    if x is None:
        return default
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _get_ahi(psg: Dict[str, Any]) -> Optional[float]:
    """
    AHI değerini olası alanlardan çekmeye çalış.
    Projendeki JSON yapısı zamanla değişirse kırılmasın.
    """
    candidates = [
        psg.get("doctor_metrics", {}).get("ahi_proxy"),
        psg.get("doctor_metrics", {}).get("ahi"),
        psg.get("respiratory", {}).get("ahi"),
        psg.get("solunum", {}).get("ahi"),
        psg.get("ahi"),
    ]
    for c in candidates:
        v = _to_float(c)
        if v is not None:
            return v
    return None


def _get_positional_ahi(psg: Dict[str, Any]) -> Dict[str, Optional[float]]:
    pm = psg.get("positional_metrics", {}) or {}
    supine = _to_float(pm.get("Supine"))
    left = _to_float(pm.get("Left"))
    right = _to_float(pm.get("Right"))

    # Non-supine için: varsa left/right ortalaması, yoksa mevcut olan.
    non_sup_vals = [v for v in [left, right] if v is not None and v > 0]
    if len(non_sup_vals) == 0:
        non_supine = None
    elif len(non_sup_vals) == 1:
        non_supine = non_sup_vals[0]
    else:
        non_supine = sum(non_sup_vals) / len(non_sup_vals)

    return {
        "supine": supine,
        "left": left,
        "right": right,
        "non_supine": non_supine,
    }


def _severity_from_ahi(ahi: float) -> Optional[str]:
    """
    AASM yaygın kullanılan sınıflama:
    <5 normal, 5-14.9 hafif, 15-29.9 orta, >=30 ağır
    """
    if ahi >= 30:
        return "ağır derecede"
    if ahi >= 15:
        return "orta derecede"
    if ahi >= 5:
        return "hafif derecede"
    return None


def generate_diagnosis(psg: Dict[str, Any]) -> str:
    ahi = _get_ahi(psg)
    if ahi is None:
        return "Mevcut verilerle AHİ değeri hesaplanamadığından tanısal yorum sınırlıdır."

    severity = _severity_from_ahi(ahi)
    if severity is None:
        return (
            "Tüm gece boyunca elde edilen verilerin analizi sonucunda "
            "obstrüktif uyku apne sendromu lehine (AHİ < 5/saat) bulgu saptanmamıştır."
        )

    pos = _get_positional_ahi(psg)
    supine = pos["supine"]
    non_supine = pos["non_supine"]

    # Pozisyonel yorum: veri varsa ve oran anlamlıysa ekle.
    positional_note = ""
    if supine is not None and non_supine is not None and non_supine > 0:
        ratio = supine / non_supine
        # “>=2” eşiği kullanıyoruz; çok borderline ise note eklemeyelim.
        if ratio >= 2.0:
            positional_note = " (supin pozisyonda belirginleşen/pozisyonel özellik gösteren)"

    return (
        f"Bu bulgular hastada AHİ: {ahi:.1f}/saat ile uyumlu"
        f"{positional_note} {severity} obstrüktif uyku apne sendromu varlığını düşündürmektedir."
    )
