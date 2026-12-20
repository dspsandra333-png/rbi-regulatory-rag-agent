"""PDF ingestion pipeline: extract pages via PyMuPDF, chunk, embed, and store in Supabase."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sys
import time

import httpx
import pymupdf
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from supabase import Client, ClientOptions, create_client

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import BACKEND_DIR, Settings, get_settings  # noqa: E402

DATA_DIR = BACKEND_DIR / "data"
CHUNK_SIZE = 900
CHUNK_OVERLAP = 150
EMBED_BATCH_SIZE = 50
INSERT_BATCH_SIZE = 10


@dataclass(frozen=True)
class DocumentChunk:
    """A single text chunk with source and 1-indexed page metadata."""

    content: str
    metadata: dict[str, str | int]


def split_text(
    text: str,
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> list[str]:
    """Split text into ~chunk_size character chunks with ~chunk_overlap overlap."""
    cleaned = text.replace("\x00", "").strip()
    if not cleaned:
        return []

    chunks: list[str] = []
    start = 0
    text_len = len(cleaned)

    while start < text_len:
        if start + chunk_size >= text_len:
            tail = cleaned[start:].strip()
            if tail:
                chunks.append(tail)
            break

        window_end = start + chunk_size
        min_break = start + chunk_size // 2
        split_at = -1

        for sep in ("\n\n", "\n", ". ", " "):
            idx = cleaned.rfind(sep, min_break, window_end)
            if idx != -1:
                split_at = idx + len(sep)
                break

        if split_at <= start:
            split_at = window_end

        chunk = cleaned[start:split_at].strip()
        if chunk:
            chunks.append(chunk)

        if split_at >= text_len:
            break

        next_start = max(split_at - chunk_overlap, start + 1)
        if next_start > start and not cleaned[next_start - 1].isspace():
            space_idx = cleaned.find(" ", next_start, split_at)
            if space_idx != -1:
                next_start = space_idx + 1
        start = next_start

    return chunks


def extract_pdf_chunks(pdf_path: Path) -> list[DocumentChunk]:
    """Extract and chunk text page-by-page from a single PDF file."""
    chunks: list[DocumentChunk] = []
    filename = pdf_path.name

    with pymupdf.open(pdf_path) as doc:
        for page_index in range(len(doc)):
            page_number = page_index + 1
            page_text = doc[page_index].get_text("text")
            for piece in split_text(page_text):
                chunks.append(
                    DocumentChunk(
                        content=piece,
                        metadata={"source": filename, "page": page_number},
                    )
                )

    return chunks


def _parse_retry_delay_seconds(message: str, default: float = 60.0) -> float:
    """Extract retry delay seconds from a Gemini 429 error message if present."""
    match = re.search(r"retry in (\d+(?:\.\d+)?)s", message, re.IGNORECASE)
    if match:
        return float(match.group(1)) + 2.0
    return default


def embed_in_batches(
    texts: list[str],
    embeddings_client: GoogleGenerativeAIEmbeddings,
    batch_size: int = EMBED_BATCH_SIZE,
    max_retries: int = 5,
) -> list[list[float]]:
    """Generate 768-dim embeddings in batches, retrying cleanly on 429 rate limits."""
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        for attempt in range(max_retries + 1):
            try:
                vectors.extend(embeddings_client.embed_documents(batch))
                break
            except Exception as exc:
                msg = str(exc)
                is_rate_limit = "429" in msg or "RESOURCE_EXHAUSTED" in msg
                if not is_rate_limit or attempt == max_retries:
                    raise
                wait_s = _parse_retry_delay_seconds(msg)
                print(
                    f"Rate limited by Gemini embeddings API; retrying batch in {wait_s:.1f}s "
                    f"(attempt {attempt + 1}/{max_retries})...",
                    flush=True,
                )
                time.sleep(wait_s)
    return vectors


def _create_supabase_client(cfg: Settings) -> Client:
    options = ClientOptions(
        httpx_client=httpx.Client(
            http2=False,
            timeout=httpx.Timeout(60.0, connect=15.0),
        ),
        postgrest_client_timeout=60,
    )
    return create_client(cfg.SUPABASE_URL, cfg.SUPABASE_SERVICE_ROLE_KEY, options=options)


def _execute_with_retry(op_name: str, fn, max_attempts: int = 4):
    """Execute a Supabase operation up to max_attempts with 2s/4s/8s backoff."""
    for attempt in range(max_attempts):
        try:
            return fn()
        except (httpx.TimeoutException, httpx.TransportError, Exception) as exc:
            if attempt == max_attempts - 1:
                raise
            wait_s = 2 ** (attempt + 1)
            print(
                f"  {op_name} failed ({type(exc).__name__}: {exc}); retrying in {wait_s}s "
                f"(attempt {attempt + 2}/{max_attempts})...",
                flush=True,
            )
            time.sleep(wait_s)


def get_existing_source_counts(supabase: Client) -> dict[str, int]:
    """Fetch existing chunk counts grouped by metadata->>source from Supabase documents."""
    counts: dict[str, int] = {}
    page_size = 1000
    offset = 0
    while True:
        res = (
            supabase.table("documents")
            .select("metadata")
            .range(offset, offset + page_size - 1)
            .execute()
        )
        rows = res.data or []
        for row in rows:
            src = str((row.get("metadata") or {}).get("source", ""))
            if src:
                counts[src] = counts.get(src, 0) + 1
        if len(rows) < page_size:
            break
        offset += page_size
    return counts


def upsert_pdf_chunks(
    supabase: Client,
    filename: str,
    chunks: list[DocumentChunk],
    vectors: list[list[float]],
    batch_size: int = INSERT_BATCH_SIZE,
) -> int:
    """Clear existing rows for filename and insert new chunks + embeddings in small batches."""
    _execute_with_retry(
        f"delete {filename}",
        lambda: supabase.table("documents").delete().eq("metadata->>source", filename).execute(),
    )

    rows = [
        {
            "content": chunk.content,
            "metadata": chunk.metadata,
            "embedding": vector,
        }
        for chunk, vector in zip(chunks, vectors)
    ]

    total_batches = (len(rows) + batch_size - 1) // batch_size
    for batch_idx, i in enumerate(range(0, len(rows), batch_size), start=1):
        batch = rows[i : i + batch_size]
        _execute_with_retry(
            f"insert {filename} batch {batch_idx}/{total_batches}",
            lambda b=batch: supabase.table("documents").insert(b).execute(),
        )
        print(
            f"  [{filename}] Inserted batch {batch_idx}/{total_batches} ({min(i + batch_size, len(rows))}/{len(rows)} rows)",
            flush=True,
        )

    return len(rows)


def ingest_all(
    data_dir: Path = DATA_DIR,
    settings: Settings | None = None,
    force: bool = False,
) -> dict[str, int]:
    """Ingest PDFs in data_dir into Supabase documents, skipping already-indexed files unless force=True."""
    cfg = settings or get_settings()
    supabase = _create_supabase_client(cfg)
    embeddings_client = GoogleGenerativeAIEmbeddings(
        model=cfg.EMBEDDING_MODEL,
        google_api_key=cfg.GEMINI_API_KEY,
        output_dimensionality=cfg.EMBEDDING_DIM,
    )

    pdf_files = sorted(data_dir.glob("*.pdf"))
    if not pdf_files:
        print(f"No PDF files found in {data_dir}")
        return {}

    existing_counts = {} if force else get_existing_source_counts(supabase)
    counts: dict[str, int] = {}

    for pdf_path in pdf_files:
        if not force and existing_counts.get(pdf_path.name, 0) > 0:
            existing = existing_counts[pdf_path.name]
            counts[pdf_path.name] = existing
            print(f"Skipped {pdf_path.name}: already indexed ({existing} chunks)", flush=True)
            continue

        chunks = extract_pdf_chunks(pdf_path)
        if not chunks:
            print(f"{pdf_path.name}: 0 chunks (empty PDF)", flush=True)
            counts[pdf_path.name] = 0
            continue

        print(f"Processing {pdf_path.name} ({len(chunks)} chunks)...", flush=True)
        vectors = embed_in_batches(
            [chunk.content for chunk in chunks],
            embeddings_client,
        )
        inserted = upsert_pdf_chunks(supabase, pdf_path.name, chunks, vectors)
        counts[pdf_path.name] = inserted
        print(f"Indexed {pdf_path.name}: {inserted} chunks", flush=True)

    print(
        f"Total chunks across {len(counts)} PDF(s): {sum(counts.values())}",
        flush=True,
    )
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest RBI PDFs into Supabase documents.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-embed and replace chunks even for PDFs already present in Supabase.",
    )
    args = parser.parse_args()
    ingest_all(force=args.force)
