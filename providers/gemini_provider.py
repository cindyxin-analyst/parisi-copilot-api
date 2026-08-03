import os
from pathlib import Path

from google import genai
from google.genai import types

from prompts import SYSTEM_INSTRUCTIONS


client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)


KNOWLEDGE_FILE = Path(
    "knowledge/Parisi_Copilot1_Approved_Knowledge_v1.txt"
)


def load_knowledge() -> str:
    """
    Load the curated Parisi knowledge file.
    """

    if not KNOWLEDGE_FILE.exists():
        raise FileNotFoundError(
            f"Knowledge file not found: {KNOWLEDGE_FILE}"
        )

    return KNOWLEDGE_FILE.read_text(
        encoding="utf-8"
    )


PARISI_KNOWLEDGE = load_knowledge()


def generate_gemini_response(message: str) -> str:
    """
    Generate one chatbot response using Gemini 2.5 Flash-Lite.
    """

    prompt = f"""
PARISI COURSE INFORMATION

{PARISI_KNOWLEDGE}

USER QUESTION

{message}
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTIONS,
            temperature=0.2,
        ),
    )

    return response.text