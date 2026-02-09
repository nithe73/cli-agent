# CLI Agent

A developer assistant using LangChain + LangGraph with local ChromaDB for code-aware tooling and RAG.

## Setup

Create a virtual environment and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file with:

```
GOOGLE_API_KEY=your_api_key_here
COLLECTION_NAME=code_chunks
CHROMA_DB_PATH=rag_modules/chroma_db
SOURCE_DIRECTORY=.
MODEL_NAME=gemini-2.0-flash-exp
INDEXER_PATH=rag_modules/indexer
```

Build the code index (optional but recommended):

```bash
python rag_modules/ingest.py --dir .
```

Run the chat interface:

```bash
python ask.py
```

**Controls:**
- `Enter` - Submit message
- `Alt+Enter` - New line
- `Ctrl+D` - Exit

## Notes

- ChromaDB data persists under `rag_modules/chroma_db`
- Requires `watchdog` for real-time indexing
- Binary files are automatically ignored

## Troubleshooting

- Make sure `GOOGLE_API_KEY` is set in `.env`
- If ChromaDB has issues, delete `rag_modules/chroma_db` and re-ingest
