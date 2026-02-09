import time
import os
import sys
import threading
import hashlib
import json
from dataclasses import dataclass
from typing import Iterable
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from langchain_core.documents import Document
import magic
import fnmatch
from langchain_chroma import Chroma as _Chroma
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from chunker import chunk_script, chunk_unknown
from indexer import SimpleRecordManager
from config import (
    COLLECTION_NAME,
    SOURCE_DIRECTORY,
    CHROMA_DB_PATH,
    IGNORED_DIRECTORIES,
    IGNORED_FILES,
    IGNORED_FILE_PATTERNS,
    MAGIC_MAP,
    INDEXER_PATH,
    GOOGLE_API_KEY
)



magic_detector = magic.Magic(mime=False)

def classify_file(path):
    try:
        desc = magic_detector.from_file(path)
    except Exception:
        desc = "Unknown"

    for key, (category, name) in MAGIC_MAP:
        if key in desc:
            return {
                "category": category,
                "type": name,
                "description": desc,
            }

    return {
        "category": "Unknown",
        "type": "Unknown",
        "description": desc,
    }


def is_binary_file(file_path: str, chunk_size: int = 1024) -> bool:
    """
    Returns True if the file is binary (should be ignored).
    Returns False if the file is readable text.
    """
    try:
        with open(file_path, 'rb') as f:
            chunk = f.read(chunk_size)
            
            # 1. Empty files -> Ignore or Keep? 
            # Usually better to ignore empty files in a RAG pipeline.
            if not chunk:
                return True 

            # 2. Null Byte Check (Catches .exe, .png, .class, .db, .xls)
            if b'\x00' in chunk:
                return True
            
            # 3. UTF-8 Validation (The Safety Net)
            # If it doesn't have nulls but is random binary garbage,
            # this decoding step will fail.
            try:
                chunk.decode('utf-8')
            except UnicodeDecodeError:
                return True
                
    except Exception:
        # If we can't open it (locked file, permissions), assume binary/ignore
        return True
        
    return False
def should_ignore(file_path: str) -> bool:
    """
    Check if a file path should be ignored during ingestion.
    
    Args:
        file_path: Absolute or relative path to check.
        
    Returns:
        True if the path should be ignored, False otherwise.
    """
    if is_binary_file(file_path):
        return True
    clean_path = os.path.normpath(file_path)
    dirname, filename = os.path.split(clean_path)
    path_parts = dirname.split(os.sep) if dirname else []


    
    # Check if any directory component is in the ignored list
    for part in path_parts:
        if part in IGNORED_DIRECTORIES:
            return True
        if part.startswith(".") and part != ".":
            return True
        for pattern in IGNORED_DIRECTORIES:
            if '*' in pattern and fnmatch.fnmatch(part, pattern):
                return True
    
    # A. Exact Filename
    if filename in IGNORED_FILES:
        return True
        
    # B. Hidden Files
    if filename.startswith("."):
        return True

    # C. Patterns & Extensions
    if any(fnmatch.fnmatch(filename, pattern) for pattern in IGNORED_FILE_PATTERNS):
        return True

    # D. SQLite Sidecars (Hardcoded safety)
    if filename.endswith(('-journal', '-wal', '-shm')):
        return True
    
    return False


@dataclass(frozen=True)
class IngestResult:
    files_seen: int
    files_indexed: int
    chunks_seen: int
    vectors_upserted: int
    errors: int


def _iter_files(source_dir: str) -> Iterable[str]:
    """Yield file paths under source_dir, pruning ignored directories."""
    for root, dirs, files in os.walk(source_dir, topdown=True):
        # Prune ignored directories early for performance
        pruned = []
        for d in dirs:
            if d in IGNORED_DIRECTORIES:
                continue
            skip = False
            for ignored in IGNORED_DIRECTORIES:
                if ignored.startswith('*') and d.endswith(ignored[1:]):
                    skip = True
                    break
            if not skip:
                pruned.append(d)
        dirs[:] = pruned

        for filename in files:
            full_path = os.path.join(root, filename)
            if should_ignore(full_path):
                continue
            yield full_path


def _ingest_one_file(
    file_path: str,
    *,
    vectorstore,
    record_manager,
    splitter,
    quiet: bool = False,
) -> IngestResult:
    """Ingest a single file (idempotent via record_manager content hashes)."""
    try:
        with open(file_path, 'rb') as f:
            raw_bytes = f.read()

        file_type_info = classify_file(file_path)
        type_category = file_type_info.get("category", "Unknown")
        description = file_type_info.get("description", "No description")

        if type_category == "Unknown":
            chunks = chunk_unknown(file_path, raw_bytes, splitter)
        else:
            lang = file_type_info.get("type", "Unknown").lower()
            chunks = chunk_script(file_path, raw_bytes, lang_name=lang)

        if not chunks:
            return IngestResult(files_seen=1, files_indexed=0, chunks_seen=0, vectors_upserted=0, errors=0)

        docs_to_add = []
        ids_to_add = []
        chunks_seen = 0
        vectors_upserted = 0

        for i, chunk in enumerate(chunks):
            chunks_seen += 1
            unique_id = chunk['metadata']['id']

            # IMPORTANT: Hash both content and relevant metadata.
            # Otherwise, metadata-only improvements (e.g., corrected end_line) will never be upserted
            # because the chunk text stays identical.
            relevant_meta = {
                "symbol": chunk.get("metadata", {}).get("symbol"),
                "type": chunk.get("metadata", {}).get("type"),
                "start_line": chunk.get("metadata", {}).get("start_line"),
                "end_line": chunk.get("metadata", {}).get("end_line"),
                "parent_context": chunk.get("metadata", {}).get("parent_context"),
            }
            hash_payload = {
                "text": chunk.get("text", ""),
                "meta": relevant_meta,
            }
            content_hash = hashlib.sha256(
                json.dumps(hash_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest()
            stored_hash = record_manager.get_hash(unique_id)
            if stored_hash == content_hash:
                continue

            if type_category == "Unknown":
                metadata = {
                    "id": unique_id,
                    "source": file_path,
                    "file": file_path,
                    "file_path": file_path,
                    "type": description,
                }
            else:
                start_line = chunk['metadata'].get('start_line', 0)
                # Prefer chunker's end_line; otherwise compute from text length.
                end_line = chunk['metadata'].get('end_line')
                metadata = {
                    "id": unique_id,
                    "source": file_path,
                    "file": file_path,
                    "file_path": file_path,
                    "symbol": chunk['metadata'].get('symbol', f"chunk_{i}"),
                    "start_line": start_line,
                    "end_line": end_line,
                    "type": description + ' - ' + chunk['metadata'].get('type', ''),
                    "parent_context": chunk['metadata'].get('parent_context', ''),
                }

            docs_to_add.append(Document(page_content=chunk['text'], metadata=metadata))
            ids_to_add.append(unique_id)
            record_manager.update_record(unique_id, content_hash)
            vectors_upserted += 1

        if docs_to_add:
            vectorstore.add_documents(docs_to_add, ids=ids_to_add)

        if not quiet:
            try:
                display = os.path.relpath(file_path, start=os.getcwd())
            except Exception:
                display = file_path
            status = f"{vectors_upserted} vectors" if vectors_upserted else "skipped (no changes)"
            print(f"[Bulk] {display}: {status}")

        return IngestResult(
            files_seen=1,
            files_indexed=1,
            chunks_seen=chunks_seen,
            vectors_upserted=vectors_upserted,
            errors=0,
        )
    except Exception as e:
        if not quiet:
            print(f"[Bulk] {file_path}: error: {e}")
        return IngestResult(files_seen=1, files_indexed=0, chunks_seen=0, vectors_upserted=0, errors=1)

class CodeEventHandler(FileSystemEventHandler):
    """Handles file system events and triggers incremental updates."""
    
    def __init__(self, vectorstore, record_manager, splitter):
        self.vectorstore = vectorstore
        self.record_manager = record_manager
        self.splitter = splitter
        # Debounce tracking to prevent double-firing on some editors
        self._last_event_time = {} 

    def _process_single_file(self, file_path):
        """Worker function: Re-indexes ONE specific file."""
        print(f"\n[RealTime] ⚡ Detected change: {os.path.basename(file_path)}", end="", flush=True)

        result = _ingest_one_file(
            file_path,
            vectorstore=self.vectorstore,
            record_manager=self.record_manager,
            splitter=self.splitter,
            quiet=True,
        )

        if result.errors:
            print(" -> Error")
        elif result.vectors_upserted:
            print(f" -> Updated {result.vectors_upserted} vectors.")
        else:
            print(" -> Content identical (Skipped).")

    def on_modified(self, event):
        if event.is_directory: return
        
        # Filter out ignored directories and files
        if should_ignore(event.src_path):
            return
        
        # Debounce logic (VS Code often saves twice)
        current_time = time.time()
        if current_time - self._last_event_time.get(event.src_path, 0) < 1.0:
            return
        self._last_event_time[event.src_path] = current_time
        
        self._process_single_file(event.src_path)

    def on_created(self, event):
        self.on_modified(event)


class BackgroundSyncer:
    """Manages the background thread for file watching."""
    
    def __init__(self, source_dir: str = SOURCE_DIRECTORY):
        self.observer = Observer()
        self.source_dir = source_dir
        self.vectorstore = _Chroma(
            collection_name=COLLECTION_NAME,
            persist_directory=CHROMA_DB_PATH,
            embedding_function=GoogleGenerativeAIEmbeddings(
                model="models/text-embedding-004",
                google_api_key=GOOGLE_API_KEY,
            )
        )

        
    def start(self):
        """Performs initial bulk ingest, then starts real-time file watcher."""
        print("=" * 60)
        print("CODE INGESTION - Starting")
        print("=" * 60)
        print(f"Source: {self.source_dir}")
        print("Filtering: ignored dirs + binary/assets + lock/db/cache + .env*")
        print("=" * 60)

        os.makedirs(INDEXER_PATH, exist_ok=True)
        record_manager = SimpleRecordManager(f"{INDEXER_PATH}/state_{COLLECTION_NAME}.sql")
        splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)

        source_dir = os.path.abspath(self.source_dir)

        # 1. Initial bulk ingest
        print(f"\nInitial bulk ingest from {source_dir}...")

        totals = IngestResult(files_seen=0, files_indexed=0, chunks_seen=0, vectors_upserted=0, errors=0)
        for file_path in _iter_files(source_dir):
            r = _ingest_one_file(
                file_path,
                vectorstore=self.vectorstore,
                record_manager=record_manager,
                splitter=splitter,
                quiet=False,
            )
            totals = IngestResult(
                files_seen=totals.files_seen + r.files_seen,
                files_indexed=totals.files_indexed + r.files_indexed,
                chunks_seen=totals.chunks_seen + r.chunks_seen,
                vectors_upserted=totals.vectors_upserted + r.vectors_upserted,
                errors=totals.errors + r.errors,
            )

        print(
            "[Bulk] Summary: "
            f"files_seen={totals.files_seen}, "
            f"files_indexed={totals.files_indexed}, "
            f"chunks_seen={totals.chunks_seen}, "
            f"vectors_upserted={totals.vectors_upserted}, "
            f"errors={totals.errors}"
        )

        # 2. Start real-time watcher
        print(f"\nStarting real-time watcher on {source_dir}...")

        event_handler = CodeEventHandler(self.vectorstore, record_manager, splitter)

        self.observer.schedule(event_handler, source_dir, recursive=True)
        self.observer.start()
        print("[System] Watching for changes. Press Ctrl+C to stop.\n")

    def stop(self):
        self.observer.stop()
        self.observer.join()


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Code Ingestion - Real-time watcher with initial bulk index")
    parser.add_argument(
        '--dir', '-d',
        default=SOURCE_DIRECTORY,
        help=f"Source directory to watch (default: {SOURCE_DIRECTORY})"
    )
    
    args = parser.parse_args()
    
    syncer = BackgroundSyncer(source_dir=args.dir)
    try:
        syncer.start()
        # Keep running indefinitely
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[System] Shutting down...")
        syncer.stop()