import re
import streamlit as st

from final import (
    APNEA_DIR,
    OUT_DIR,
    generate_one,
    list_patient_ids,
)

st.set_page_config(
    page_title="PSG Report Generator",
    layout="wide"
)

st.title("PSG Clinical Report Generator")

patient_ids = list_patient_ids()

if not patient_ids:
    st.error("Hasta dosyası bulunamadı.")
    st.stop()

pid = st.selectbox(
    "Rapor üretilecek hastayı seç",
    patient_ids,
    format_func=lambda x: f"Patient {x}"
)

if st.button("Seçili Hasta İçin Rapor Üret", type="primary"):
    with st.spinner(f"Patient {pid} raporu oluşturuluyor..."):
        generate_one(pid)

    out_path = OUT_DIR / f"{pid}_report.docx"

    if out_path.exists():
        st.success(f"Patient {pid} raporu oluşturuldu.")

        with open(out_path, "rb") as f:
            st.download_button(
                label="DOCX Raporu İndir",
                data=f,
                file_name=f"patient_{pid}_psg_report.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            )
    else:
        st.error("Rapor oluşturulamadı.")