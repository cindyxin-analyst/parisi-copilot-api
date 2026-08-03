import os

from openai import OpenAI

from prompts import SYSTEM_INSTRUCTIONS


OPENAI_VECTOR_STORE_ID = os.getenv("PARISI_VECTOR_STORE_ID")


client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)


def generate_openai_response(message: str) -> str:
    """
    Generate one chatbot response using GPT-4.1 Nano.
    """

    if not OPENAI_VECTOR_STORE_ID:
        raise RuntimeError(
            "PARISI_VECTOR_STORE_ID is missing from environment variables."
        )

    response = client.responses.create(
        model="gpt-4.1-nano",
        instructions=SYSTEM_INSTRUCTIONS,
        input=message,
        tools=[
            {
                "type": "file_search",
                "vector_store_ids": [
                    OPENAI_VECTOR_STORE_ID
                ],
                "max_num_results": 5,
            }
        ],
    )

    return response.output_text