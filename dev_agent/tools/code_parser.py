import subprocess
import shutil
import json
from collections import defaultdict
from pathlib import Path
from langchain_chroma import Chroma as _Chroma
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from dev_agent.tools.config import CHROMA_DB_PATH, COLLECTION_NAME, IGNORED_DIRECTORIES, SOURCE_DIRECTORY, GOOGLE_API_KEY

def _get_vectorstore(collection_name: str, db_path: str):
    embedding_function = GoogleGenerativeAIEmbeddings(
        model="models/text-embedding-004",
        google_api_key=GOOGLE_API_KEY,
    )

    vectorstore = _Chroma(
        collection_name=collection_name,
        persist_directory=db_path,
        embedding_function=embedding_function,
    )
    return vectorstore


def _flatten_if_nested(value):
    if not value:
        return value
    if isinstance(value, list) and value and isinstance(value[0], list):
        flattened = []
        for inner in value:
            flattened.extend(inner)
        return flattened
    return value


def get_symbol_definition(
    symbol_name: str,
    n_results: int = 5,
) -> dict:
    """Find function/class/variable definition by name from vector DB."""
    try:
        vectorstore = _get_vectorstore(COLLECTION_NAME, CHROMA_DB_PATH)
        collection = vectorstore._collection

        results = collection.get(
            where={"symbol": symbol_name}, 
            include=["documents", "metadatas"]
        )

        if not results["ids"]:
            return {
                "status": "not_found",
                "symbol": symbol_name,
                "message": f"No symbol found named '{symbol_name}'."
            }

        documents = _flatten_if_nested(results.get("documents") or [])
        metadatas = _flatten_if_nested(results.get("metadatas") or [])

        # group by file to avoid mixing definitions from different files
        file_groups = defaultdict(list)
        for doc, meta in zip(documents, metadatas):
            file_path = meta.get("file") or meta.get("source", "unknown")
            file_groups[file_path].append((doc, meta))

        # pick the file with earliest line number
        best_file = None
        best_start_line = float('inf')
        
        for f_path, hits in file_groups.items():
            min_line = min(h[1].get("start_line", 0) for h in hits)
            if min_line < best_start_line:
                best_start_line = min_line
                best_file = f_path

        target_hits = file_groups[best_file]
        target_hits.sort(key=lambda x: x[1].get("start_line", 0))

        full_code = "\n".join([doc for doc, meta in target_hits])
        start_line = target_hits[0][1].get("start_line", 0)
        end_line = target_hits[-1][1].get("end_line", 0)

        multiple_files_note = ""
        if len(file_groups) > 1:
            other_files = [f for f in file_groups.keys() if f != best_file]
            multiple_files_note = f" (Also found in: {', '.join(other_files[:3])})"

        return {
            "status": "success",
            "symbol": symbol_name,
            "file": best_file,
            "start_line": start_line,
            "end_line": end_line,
            "code": full_code,
            "note": multiple_files_note,
            "matches": len(target_hits)
        }

    except Exception as e:
        return {
            "status": "error",
            "error_message": f"Error searching for symbol '{symbol_name}': {str(e)}"
        }


def search_code_semantically(
    query_text: str,
    n_results: int = 5,
) -> dict:
    """Semantic code search using embeddings for natural language queries."""
    try:
        vectorstore = _get_vectorstore(COLLECTION_NAME, CHROMA_DB_PATH)
        results = vectorstore.similarity_search(query_text, k=n_results)

        if not results:
            return {
                "status": "not_found",
                "query": query_text,
                "message": "No results found.",
                "results": [],
                "count": 0
            }

        matches = []
        for doc in results:
            matches.append({
                "file": doc.metadata.get("file", doc.metadata.get("source", "unknown")),
                "symbol": doc.metadata.get("symbol", "N/A"),
                "start_line": doc.metadata.get("start_line", 0),
                "end_line": doc.metadata.get("end_line", 0),
                "code": doc.page_content
            })

        return {
            "status": "success",
            "query": query_text,
            "results": matches,
            "count": len(matches)
        }
    except Exception as e:
        return {"status": "error", "error_message": str(e)}


def search_code_by_text(exact_term: str) -> dict:
    """Exact substring search in indexed code chunks."""
    try:
        vectorstore = _get_vectorstore(COLLECTION_NAME, CHROMA_DB_PATH)
        collection = vectorstore._collection

        results = collection.get(
            where_document={"$contains": exact_term},
            include=["documents", "metadatas"],
            limit=10,
        )

        if not results["ids"]:
            return {
                "status": "not_found",
                "term": exact_term,
                "message": "No exact matches found.",
                "results": [],
                "count": 0
            }

        documents = _flatten_if_nested(results.get("documents") or [])
        metadatas = _flatten_if_nested(results.get("metadatas") or [])

        matches = []
        for doc, meta in zip(documents, metadatas):
            matches.append({
                "file": meta.get("file", "unknown"),
                "symbol": meta.get("symbol", "N/A"),
                "start_line": meta.get("start_line", 0),
                "end_line": meta.get("end_line", 0),
                "code": doc
            })

        return {
            "status": "success",
            "term": exact_term,
            "results": matches,
            "count": len(matches)
        }
    except Exception as e:
        return {"status": "error", "error_message": str(e)}


def search_code_by_regex(pattern: str, max_results: int = 50) -> dict:
    """Regex pattern search using ripgrep or grep fallback."""
    search_root = str(Path(SOURCE_DIRECTORY).resolve())
    
    # try ripgrep first
    if shutil.which("rg"):
        try:
            cmd = ["rg", pattern, search_root, "--json", "--pcre2"]
            
            for d in IGNORED_DIRECTORIES:
                cmd.extend(["--glob", f"!{d}/*"])

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
            matches = []
            for line in result.stdout.splitlines():
                try:
                    data = json.loads(line)
                    if data["type"] == "match":
                        matches.append({
                            "file": data["data"]["path"]["text"],
                            "line": data["data"]["line_number"],
                            "content": data["data"]["lines"]["text"].strip()
                        })
                        if len(matches) >= max_results:
                            break
                except (json.JSONDecodeError, KeyError):
                    continue

            return {
                "status": "success",
                "pattern": pattern,
                "matches": matches,
                "count": len(matches),
                "engine": "ripgrep"
            }
        except Exception as e:
            print(f"Ripgrep failed ({e}), falling back to grep...")

    # fallback to grep
    try:
        cmd = ["grep", "-rn", "-E", "--binary-files=without-match"]
        for d in IGNORED_DIRECTORIES:
            cmd.extend(["--exclude-dir", d])
            
        cmd.extend([pattern, search_root])
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        
        lines = result.stdout.strip().split('\n') if result.stdout.strip() else []
        matches = []
        
        for line in lines[:max_results]:
            if ':' in line:
                parts = line.split(':', 2)
                if len(parts) >= 3 and parts[1].isdigit():
                    matches.append({
                        "file": parts[0],
                        "line": int(parts[1]),
                        "content": parts[2]
                    })

        return {
            "status": "success",
            "pattern": pattern,
            "matches": matches,
            "count": len(matches),
            "engine": "grep"
        }

    except Exception as e:
        return {
            "status": "error",
            "error_message": f"Regex search error: {str(e)}"
        }
