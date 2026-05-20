from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from rag.report_generator import ReportGenerator
from rag.vector_store import load_vector_store

app = FastAPI(title="Sleep RAG API")

# FAISS veritabanını uygulama başlarken bir kez yüklüyoruz (Hız için)
db = load_vector_store(store_path="rag\\faiss_index")
rg = ReportGenerator(vector_db=db)

@app.post("/generate-report/")
async def create_report(psg_data: dict, patient_name: str = "Patient_20"):
    try:
        # Senin hazırladığın o profesyonel fonksiyonu çağırıyoruz
        report_content, file_path = rg.generate_clinical_report(
            psg_data=psg_data, 
            patient_name=patient_name
        )
        
        return {
            "status": "success",
            "patient_name": patient_name,
            "report": report_content,
            "file_path": file_path
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

