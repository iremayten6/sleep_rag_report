# rag/llm.py
from __future__ import annotations

from typing import Dict, List, Union, Any, Optional
from langchain_core.documents import Document
from langchain_ollama import OllamaLLM
from rag.prompt import get_report_prompts

_llm_instance: Optional[OllamaLLM] = None


def get_llm_instance() -> OllamaLLM:
    global _llm_instance
    if _llm_instance is None:
        _llm_instance = OllamaLLM(
            model="llama3",
            temperature=0.1,
            num_ctx=4096,
        )
    return _llm_instance


def _format_context(clinical_context: Union[Dict[str, List[Document]], List[Document]]) -> str:
    if isinstance(clinical_context, list):
        return "\n".join(
            d.page_content.strip() for d in clinical_context
            if hasattr(d, "page_content") and d.page_content
        )

    formatted_sections: List[str] = []
    for section, docs in clinical_context.items():
        section_text = "\n".join(
            d.page_content.strip() for d in docs
            if hasattr(d, "page_content") and d.page_content
        )
        if section_text.strip():
            formatted_sections.append(f"### {section.upper()} GUIDELINES:\n{section_text}")

    return "\n\n".join(formatted_sections)


def generate_clinical_report(
    sleep_json: Dict[str, Any],
    resp_json: Dict[str, Any],
    clinical_context: Union[Dict[str, List[Document]], List[Document]],
    *,
    patient_id: str = "",
    patient_data: Optional[Dict[str, Any]] = None,
) -> str:
    """
    report_generator.py ile uyumlu:
    - patient_data verilirse prompt.py facts üzerinden yazar
    - verilmezse minimum bir yapı kurar
    """
    llm = get_llm_instance()
    context_text = _format_context(clinical_context)

    if patient_data is None:
        patient_data = {
            "patient_id": str(patient_id),
            "sleep": sleep_json,
            "resp": resp_json,
            "facts": {},
        }

    prompts = get_report_prompts(patient_data, context_text)

    full_prompt = (
        f"<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\n"
        f"{prompts['system']}\n\n"
        f"<|eot_id|><|start_header_id|>user<|end_header_id|>\n\n"
        f"{prompts['user']}\n\n"
        f"<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n"
    )

    try:
        return llm.invoke(full_prompt)
    except Exception as e:
        return f"LLM Report Generation Error: {str(e)}"
