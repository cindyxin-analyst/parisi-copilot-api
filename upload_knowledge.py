import os
import time
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from openai import OpenAI


# =========================
# Basic settings
# =========================

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError(
        "Missing OPENAI_API_KEY. Please add it to your .env file."
    )

client = OpenAI(api_key=OPENAI_API_KEY)

KNOWLEDGE_DIR = Path("knowledge")
VECTOR_STORE_NAME = "Parisi Copilot 1 Approved Knowledge Base"

SUPPORTED_EXTENSIONS = {
    ".txt",
    ".md",
    ".pdf",
    ".doc",
    ".docx",
    ".pptx",
    ".html",
    ".json",
}


# =========================
# Helper functions
# =========================

def get_knowledge_files() -> List[Path]:
    """
    Find supported files inside the knowledge folder.
    """
    if not KNOWLEDGE_DIR.exists():
        raise FileNotFoundError(
            "The 'knowledge' folder does not exist. "
            "Please create a folder named 'knowledge' and put your files inside it."
        )

    files = [
        file_path
        for file_path in KNOWLEDGE_DIR.iterdir()
        if file_path.is_file()
        and file_path.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not files:
        raise FileNotFoundError(
            "No supported files found in the 'knowledge' folder. "
            "Supported formats include txt, md, pdf, doc, docx, pptx, html, and json."
        )

    return files


def wait_for_vector_store_file(
    vector_store_id: str,
    file_id: str,
    filename: str,
    timeout_seconds: int = 300,
    poll_interval_seconds: int = 3,
) -> None:
    """
    Wait until a file added to the vector store is fully processed.
    """
    print(f"Waiting for processing: {filename}")

    start_time = time.time()

    while True:
        vector_store_file = client.vector_stores.files.retrieve(
            vector_store_id=vector_store_id,
            file_id=file_id,
        )

        status = getattr(vector_store_file, "status", None)

        print(f"  Status for {filename}: {status}")

        if status == "completed":
            print(f"  Completed: {filename}")
            return

        if status in {"failed", "cancelled", "expired"}:
            raise RuntimeError(
                f"File processing failed for {filename}. Status: {status}"
            )

        if time.time() - start_time > timeout_seconds:
            raise TimeoutError(
                f"Timed out while waiting for {filename} to process."
            )

        time.sleep(poll_interval_seconds)


def save_vector_store_id(vector_store_id: str) -> None:
    """
    Save the vector store ID to a local text file.
    """
    output_path = Path("vector_store_id.txt")
    output_path.write_text(vector_store_id, encoding="utf-8")
    print(f"\nVector store ID saved to: {output_path}")


# =========================
# Main upload process
# =========================

def main() -> None:
    print("Starting knowledge base upload...\n")

    files = get_knowledge_files()

    print("Files found:")
    for file_path in files:
        print(f" - {file_path}")

    print("\nCreating vector store...")

    vector_store = client.vector_stores.create(
        name=VECTOR_STORE_NAME
    )

    vector_store_id = vector_store.id

    print(f"Created vector store: {vector_store_id}\n")

    for file_path in files:
        print("=" * 60)
        print(f"Uploading file: {file_path.name}")

        with open(file_path, "rb") as file_content:
            uploaded_file = client.files.create(
                file=file_content,
                purpose="assistants",
            )

        print(f"Uploaded to OpenAI Files: {uploaded_file.id}")

        vector_store_file = client.vector_stores.files.create(
            vector_store_id=vector_store_id,
            file_id=uploaded_file.id,
        )

        print(f"Added to vector store: {vector_store_file.id}")

        wait_for_vector_store_file(
            vector_store_id=vector_store_id,
            file_id=uploaded_file.id,
            filename=file_path.name,
        )

    print("\n" + "=" * 60)
    print("Knowledge base upload completed successfully.")
    print("=" * 60)

    print("\nUse this vector store ID in your backend app:")
    print(f"PARISI_VECTOR_STORE_ID={vector_store_id}")

    save_vector_store_id(vector_store_id)


if __name__ == "__main__":
    main()