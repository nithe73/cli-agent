import os
from pathlib import Path
from dotenv import load_dotenv

env_path = Path(__file__).parent.parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

COLLECTION_NAME = os.getenv("COLLECTION_NAME", "code_chunks")
CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", str(Path(__file__).parent.parent.parent / "rag_modules" / "chroma_db"))
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
SOURCE_DIRECTORY = os.getenv("SOURCE_DIRECTORY", ".")
MODEL_NAME = os.getenv("MODEL_NAME", "gemini-2.5-flash-lite")


DANGEROUS_PATTERNS = [
        r'\brm\s+-[rR]*f\s+/',
        r'\bmkfs\b',
        r'\bdd\s+.*of=/',
        r'>\s*/dev/sd',
        r'\b(shutdown|reboot|halt|poweroff)\b', 
        r':\(\)\{\s*:\|:&',
    ]

MAX_READ_FILE_BYTES = 1_000_000
MAX_READ_FILE_CHARS = 200_000
MAX_READ_FILE_LINES_SPAN = 800
MAX_READ_FILE_LINES_CHARS = 200_000
MAX_TREE_LINES = 2_000


IGNORED_DIRECTORIES = {
    '.venv',
    'venv',
    '.env',
    'env',
    '__pycache__',
    '.git',
    '.svn',
    '.hg',
    'node_modules',
    '.tox',
    '.nox',
    '.pytest_cache',
    '.mypy_cache',
    '.ruff_cache',
    '.coverage',
    'htmlcov',
    'dist',
    'build',
    'eggs',
    '*.egg-info',
    '.eggs',
    'site-packages',
    '.idea',
    '.vscode',
    '.vs',
    'chroma_db',
    '.chroma_db',
}
