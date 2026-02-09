import os
import subprocess
import shutil
import json
from pathlib import Path
from itertools import islice

from .config import IGNORED_DIRECTORIES, MAX_READ_FILE_LINES_CHARS, MAX_READ_FILE_LINES_SPAN, MAX_TREE_LINES


def is_binary_file(file_path: str, chunk_size: int = 1024) -> bool:
    """Check if file is binary using null bytes and UTF-8 validation."""
    try:
        if not os.path.exists(file_path):
            return False 
            
        with open(file_path, 'rb') as f:
            chunk = f.read(chunk_size)
            
            if not chunk:
                return True 

            if b'\x00' in chunk:
                return True
            
            try:
                chunk.decode('utf-8')
            except UnicodeDecodeError:
                return True
                
    except Exception:
        return True
        
    return False


def read_file_lines(file_path: str, start_line: int, end_line: int) -> dict:
    """Read specific line range from a file (1-indexed, memory-efficient)."""
    try:
        path = Path(file_path).resolve()
        
        if not path.exists():
            return {"status": "error", "error_message": f"File not found: {file_path}"}
            
        if is_binary_file(str(path)):
            return {
                "status": "error",
                "error_message": "File is binary. Use get_file_info() instead."
            }

        if start_line < 1: start_line = 1
        if end_line < start_line:
            return {"status": "error", "error_message": f"Invalid range: {start_line}-{end_line}"}

        requested_span = end_line - start_line + 1
        span_truncated = False
        if requested_span > MAX_READ_FILE_LINES_SPAN:
            end_line = start_line + MAX_READ_FILE_LINES_SPAN - 1
            span_truncated = True

        start_index = start_line - 1
        stop_index = end_line
        
        selected_lines = []
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                selected_lines = list(islice(f, start_index, stop_index))
        except Exception as e:
            return {"status": "error", "error_message": f"Read error: {str(e)}"}
        
        numbered_parts = []
        emitted_chars = 0
        output_truncated = False
        
        for i, line in enumerate(selected_lines, start=start_line):
            line_content = line.rstrip('\n')
            part = f"{i:6d} | {line_content}\n"
            
            if emitted_chars + len(part) > MAX_READ_FILE_LINES_CHARS:
                output_truncated = True
                break
            
            numbered_parts.append(part)
            emitted_chars += len(part)

        return {
            "status": "success",
            "path": str(path),
            "content": "".join(numbered_parts),
            "start_line": start_line,
            "end_line": end_line,
            "count": len(selected_lines),
            "truncated": span_truncated or output_truncated
        }
        
    except Exception as e:
        return {"status": "error", "error_message": f"Error: {str(e)}"}


def find_files(pattern: str, directory: str = ".", max_results: int = 100) -> dict:
    """Find files matching glob pattern using ripgrep or python glob fallback."""
    try:
        base_path = Path(directory).resolve()
        if not base_path.exists():
            return {"status": "error", "error_message": f"Directory not found: {directory}"}

        matches = []
        method = "python_glob"

        # try ripgrep first if available
        if shutil.which("rg"):
            try:
                cmd = ["rg", "--files", "--glob", pattern, str(base_path)]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
                
                if result.returncode == 0:
                    raw_files = result.stdout.splitlines()
                    matches = raw_files[:max_results]
                    return {
                        "status": "success",
                        "directory": str(base_path),
                        "pattern": pattern,
                        "files": matches,
                        "count": len(matches),
                        "truncated": len(raw_files) > max_results,
                        "method": "ripgrep"
                    }
            except Exception:
                pass

        # fallback to python glob
        for match in base_path.glob(pattern):
            if match.is_file():
                matches.append(str(match))
                if len(matches) >= max_results:
                    break
                    
        return {
            "status": "success",
            "directory": str(base_path),
            "pattern": pattern,
            "files": matches,
            "count": len(matches),
            "truncated": len(matches) >= max_results,
            "method": method
        }
        
    except Exception as e:
        return {"status": "error", "error_message": f"Error finding files: {str(e)}"}


def get_file_info(file_path: str) -> dict:
    """Get detailed file metadata (size, type, permissions, timestamps)."""
    try:
        path = Path(file_path).resolve()
        
        if not path.exists():
            return {"status": "error", "error_message": f"Path not found: {file_path}"}
            
        stat = path.stat()
        
        if path.is_file():
            file_type = "file"
        elif path.is_dir():
            file_type = "directory"
        elif path.is_symlink():
            file_type = "symlink"
        else:
            file_type = "other"
            
        return {
            "status": "success",
            "path": str(path),
            "name": path.name,
            "type": file_type,
            "size_bytes": stat.st_size,
            "permissions": oct(stat.st_mode)[-3:],
            "modified_time": stat.st_mtime,
            "is_executable": os.access(path, os.X_OK)
        }
        
    except Exception as e:
        return {"status": "error", "error_message": f"Error getting info: {str(e)}"}


def search_with_ripgrep(pattern: str, directory: str = ".") -> dict:
    """Fast text search across files using ripgrep with JSON output."""
    try:
        if not os.path.exists(directory):
             return {"status": "error", "message": f"Directory not found: {directory}"}

        cmd = [
            "rg", 
            pattern, 
            directory, 
            "--json", 
            "--context", "2"
        ]
        
        # Run command
        result = subprocess.run(cmd, capture_output=True, text=True)
        matches = []
        
        for line in result.stdout.splitlines():
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue

            if data.get("type") == "match":
                file_path = data["data"]["path"]["text"]
                line_num = data["data"]["line_number"]
                content = data["data"]["lines"]["text"].strip()
                
                matches.append({
                    "file": file_path,
                    "line": line_num,
                    "content": content
                })
        
        if not matches and result.returncode == 1:
             return {"status": "success", "matches": [], "message": "No matches found."}
        
        return {"status": "success", "matches": matches}
        
    except FileNotFoundError:
        return {"status": "error", "message": "ripgrep (rg) not found in PATH."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_directory_tree(
    directory: str = ".",
    max_depth: int = 3,
    include_hidden: bool = False
) -> dict:
    """Generate visual directory tree with configurable depth and filtering."""
    try:
        base_path = os.path.abspath(directory)
        if not os.path.exists(base_path):
            return {"status": "error", "error_message": f"Directory not found: {directory}"}

        tree_lines = [base_path]
        stats = {"file_count": 0, "dir_count": 0}
        
        def _build_tree(current_path, prefix, depth):
            if depth > max_depth or len(tree_lines) >= MAX_TREE_LINES:
                return

            try:
                with os.scandir(current_path) as it:
                    entries = sorted(list(it), key=lambda e: e.name)
            except PermissionError:
                tree_lines.append(f"{prefix}[Permission Denied]")
                return

            if not include_hidden:
                entries = [e for e in entries if not e.name.startswith('.')]

            count = len(entries)
            for i, entry in enumerate(entries):
                if len(tree_lines) >= MAX_TREE_LINES:
                    if len(tree_lines) == MAX_TREE_LINES:
                        tree_lines.append(f"{prefix}... [Truncated]")
                    return

                is_last = (i == count - 1)
                current_prefix = "└── " if is_last else "├── "
                next_prefix = "    " if is_last else "│   "

                if entry.is_dir(follow_symlinks=False):
                    stats["dir_count"] += 1
                    tree_lines.append(f"{prefix}{current_prefix}{entry.name}/")
                    _build_tree(entry.path, prefix + next_prefix, depth + 1)
                else:
                    stats["file_count"] += 1
                    tree_lines.append(f"{prefix}{current_prefix}{entry.name}")

        _build_tree(base_path, "", 0)
        
        return {
            "status": "success",
            "directory": base_path,
            "tree": "\n".join(tree_lines),
            "file_count": stats["file_count"],
            "dir_count": stats["dir_count"],
            "truncated": len(tree_lines) >= MAX_TREE_LINES
        }

    except Exception as e:
        return {"status": "error", "error_message": f"Tree error: {str(e)}"}
