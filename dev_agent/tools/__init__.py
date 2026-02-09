"""Tools package for Developer Assistant Agent - clean exports."""

from .filesystem import (
    is_binary_file,
    read_file_lines,
    find_files,
    get_file_info,
    search_with_ripgrep,
    get_directory_tree,
)

from .process import (
    run_command,
    get_shell_history,
)

from .code_parser import (
    get_symbol_definition,
    search_code_semantically,
    search_code_by_text,
    search_code_by_regex,
)

__all__ = [
    # Filesystem
    "is_binary_file",
    "read_file_lines",
    "find_files",
    "get_file_info",
    "search_with_ripgrep",
    "get_directory_tree",
    # Process
    "run_command",
    "get_shell_history",
    # Code Parser (RAG-based)
    "get_symbol_definition",
    "search_code_semantically",
    "search_code_by_text",
    "search_code_by_regex",
]
