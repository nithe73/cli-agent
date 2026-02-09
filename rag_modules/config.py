import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from parent directory's .env
env_path = Path(__file__).parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

COLLECTION_NAME = os.getenv("COLLECTION_NAME", "code_chunks")
# Default Chroma DB path to the repo's rag_modules/chroma_db directory
CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", str(Path(__file__).parent / "chroma_db"))
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
SOURCE_DIRECTORY = os.getenv("SOURCE_DIRECTORY", Path(__file__).parent.parent)
MODEL_NAME = os.getenv("MODEL_NAME", "gemini-2.5-flash-lite")
# Default indexer state to rag_modules/indexer
INDEXER_PATH = os.getenv("INDEXER_PATH", str(Path(__file__).parent / "indexer"))


LANGUAGE_CONFIG = {
    "python": {
        "wanted_nodes": {"class_definition", "function_definition"},
        "name_field": "name",
        "container_nodes": {"class_definition"},
        "leaf_nodes": {"function_definition"}
    },
    "javascript": {
        "wanted_nodes": {"function_declaration", "class_declaration", "method_definition"},
        "name_field": "name",
        "container_nodes": {"class_declaration"},
        "leaf_nodes": {"function_declaration", "method_definition"}
    },
    "go": {
        "wanted_nodes": {"function_declaration", "type_declaration", "method_declaration"},
        "name_field": "name",
        "container_nodes": {"type_declaration"},
        "leaf_nodes": {"function_declaration", "method_declaration"}
    },
    "rust": {
        "wanted_nodes": {"function_item", "struct_item", "impl_item"},
        "name_field": "name",
        "container_nodes": {"impl_item"},
        "leaf_nodes": {"function_item"}
    }
}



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

# File patterns to ignore
IGNORED_FILE_PATTERNS = {
    '.pyc',
    '.pyo',
    '.pyd',
    '.so',
    '.dll',
    '.dylib',
    '.class',
    '.o',
    '.a',
    '.exe',
    '.bin',
    '.log',
    '.lock',
    '.sqlite',
    '.sqlite3',
    '.db',
    '.pkl',
    '.pickle',
    '.cache',
    '.sql',
    '.sql-journal',
    '.sqlite-journal',
    '.sqlite3-journal',
    '.db-journal',

    # Archives / compressed
    '.zip',
    '.tar',
    '.gz',
    '.tgz',
    '.bz2',
    '.xz',
    '.7z',
    '.rar',

    # Common images
    '.png',
    '.jpg',
    '.jpeg',
    '.gif',
    '.webp',
    '.bmp',
    '.ico',
    '.tif',
    '.tiff',

    # Common audio/video
    '.mp3',
    '.wav',
    '.flac',
    '.ogg',
    '.mp4',
    '.mkv',
    '.avi',
    '.mov',
    '.webm',

    # Office/PDF (typically binary)
    '.pdf',
    '.doc',
    '.docx',
    '.ppt',
    '.pptx',
    '.xls',
    '.xlsx',

    # Fonts
    '.ttf',
    '.otf',
    '.woff',
    '.woff2',
    '.eot',
}

# Specific files to ignore
IGNORED_FILES = {
    '.DS_Store',
    'Thumbs.db',
    '.env',
    '.gitignore',
    '.dockerignore',
    '.npmrc',
    '.pypirc',
    '.python-version',
    'package-lock.json',
    'yarn.lock',
    'poetry.lock',
    'Pipfile.lock',
}

MAGIC_MAP = [
    ("Python script",        ("Script", "Python")),
    ("Bourne-Again shell",   ("Script", "Shell")),
    ("POSIX shell script",   ("Script", "Shell")),
    ("Perl script",          ("Script", "Perl")),
    ("Ruby script",          ("Script", "Ruby")),
    ("JavaScript",           ("Script", "JavaScript"))
]
