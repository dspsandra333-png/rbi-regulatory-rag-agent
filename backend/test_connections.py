"""Verify Supabase and Gemini API connectivity using backend/.env."""

import os
from pathlib import Path
import sys

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from supabase import create_client


def main() -> None:
    env_path = Path(__file__).resolve().parent / ".env"
    load_dotenv(dotenv_path=env_path)

    supabase_url = os.environ["SUPABASE_URL"]
    supabase_key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    gemini_api_key = os.environ["GEMINI_API_KEY"]

    failed = False

    # 1. Verify Supabase connection
    try:
        supabase = create_client(supabase_url, supabase_key)
        buckets = supabase.storage.list_buckets()
        print(f"Supabase connected: {supabase_url} (storage buckets: {len(buckets)})")
    except Exception as exc:
        failed = True
        print(f"Supabase connection FAILED ({supabase_url}): {type(exc).__name__}: {exc}")

    # 2. Verify Gemini chat completion
    try:
        llm = ChatGoogleGenerativeAI(
            model="gemini-3.5-flash-lite",
            google_api_key=gemini_api_key,
        )
        chat_response = llm.invoke("Say OK")
        print(f"Gemini (gemini-3.5-flash-lite) response: {chat_response.c0ontent}")
    except Exception as exc:
        failed = True
        print(f"Gemini (gemini-3.5-flash-lite) FAILED: {type(exc).__name__}: {exc}")

    # 3. Verify Gemini embeddings
    try:
        embeddings = GoogleGenerativeAIEmbeddings(
            model="gemini-embedding-001",
            google_api_key=gemini_api_key,
            output_dimensionality=768,
        )
        vector = embeddings.embed_query("Say OK")
        dim = len(vector)
        print(f"Gemini (gemini-embedding-001) embedding dimension: {dim}")
        if dim != 768:
            failed = True
            print(f"Gemini (gemini-embedding-001) FAILED: expected dimension 768, got {dim}")
    except Exception as exc:
        failed = True
        print(f"Gemini (gemini-embedding-001) FAILED: {type(exc).__name__}: {exc}")

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
