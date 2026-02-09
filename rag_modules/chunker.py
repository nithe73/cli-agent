"""Code chunking module with tree-sitter based parsing.

This module chunks source code files into logical units (functions, classes)
with context injection for better semantic understanding.
"""

import hashlib
import tiktoken
from pathlib import Path
from tree_sitter_language_pack import get_parser

from config import LANGUAGE_CONFIG, MODEL_NAME


_encoder = tiktoken.get_encoding("cl100k_base")


def get_max_tokens(model_name: str) -> int:
    """Determine max chunk size based on model capabilities."""
    if "flash" in model_name.lower():
        return 8000
    elif "pro" in model_name.lower():
        return 16000
    return 1000


MAX_TOKENS = get_max_tokens(MODEL_NAME)


def count_tokens(text: str) -> int:
    """Count the number of tokens in a text string.
    
    Args:
        text: The text to count tokens for
        
    Returns:
        Number of tokens in the text
    """
    return len(_encoder.encode(text))


def split_by_tokens(text: str, max_tokens: int = MAX_TOKENS, start_line: int = 1) -> list:
    """Split source code into token-limited chunks.
    
    Groups lines together such that each chunk has at most max_tokens tokens.
    
    Args:
        text: Source code text to split
        max_tokens: Maximum tokens per chunk (default: MAX_TOKENS)
        start_line: Starting line number for chunks (default: 1)
        
    Returns:
        List of dicts with 'text', 'start_line', and 'end_line' keys
    """
    if not text.strip():
        return []
    
    lines = text.splitlines(keepends=True)
    splits = []
    current_split = []
    current_tokens = 0
    split_start_line = start_line
    
    for idx, line in enumerate(lines):
        line_tokens = len(_encoder.encode(line))
        if current_tokens + line_tokens > max_tokens and len(current_split) > 0:
            if current_split:
                end_line = split_start_line + len(current_split) - 1
                splits.append({
                    "text": ''.join(current_split),
                    "start_line": split_start_line,
                    "end_line": end_line
                })
            current_split = [line]
            current_tokens = line_tokens
            split_start_line = start_line + idx
        else:
            current_split.append(line)
            current_tokens += line_tokens
    
    if current_split:
        end_line = split_start_line + len(current_split) - 1
        splits.append({
            "text": ''.join(current_split),
            "start_line": split_start_line,
            "end_line": end_line
        })
    
    return splits


def generate_id(file_path, idx1 = 0, idx2 = 0):
    """Generate a deterministic ID based on location."""
    unique_string = f"{file_path}:{idx1}:{idx2}"
    return hashlib.md5(unique_string.encode()).hexdigest()

def chunk_script(file_path, code_bytes, lang_name):
    try:
        parser = get_parser(lang_name)
    except Exception as e:
        print(f"Error loading language {lang_name}: {e}")
        return []

    config = LANGUAGE_CONFIG.get(lang_name, LANGUAGE_CONFIG["python"])

    # Nodes we look INSIDE (to find methods)
    CONTAINER_NODES = config["container_nodes"]
    
    # Nodes we CAPTURE (methods/functions)
    LEAF_NODES = config["leaf_nodes"]

    tree = parser.parse(code_bytes)
    
    # B. Identify Logical Nodes (Drill down approach)
    logical_nodes = []
    
    def recursive_capture(node):
        # 1. If it is a Method/Function -> Capture  and STOP recursing
        if node.type in LEAF_NODES:
            logical_nodes.append(node)
            return
        
        # 2. If it is a Class -> Keep recursing to find methods
        # 3. If it is random code -> Keep recursing
        for child in node.children:
            recursive_capture(child)

    recursive_capture(tree.root_node)
    logical_nodes.sort(key=lambda n: n.start_byte)
    
    chunks = []
    last_end_byte = 0
    last_end_line = 1 
    
    for node in logical_nodes:
        
        parent_context_meta = ""
        
        # Walk up the tree to see if this function belongs to a class
        parent = node.parent
        while parent:
            if parent.type in CONTAINER_NODES:
                # Extract class name using the config's name field
                name_node = parent.child_by_field_name(config["name_field"])
                if name_node:
                    class_name = name_node.text.decode("utf-8", errors='replace')
                    context_header = f"# Belongs to Class: {class_name}\n"
                    parent_context_meta = f"Class: {class_name}"
                break
            parent = parent.parent

        # --- 2. Capture Glue Code ---
        if node.start_byte > last_end_byte:
            gap_text = code_bytes[last_end_byte:node.start_byte].decode("utf-8", errors='replace')
            # Gap starts at the last emitted end line and extends by newline count
            gap_start_line = last_end_line
            gap_end_line = gap_start_line + gap_text.count('\n')
            
            if gap_text.strip():
                # For glue code (like class definitions), we can also optionally 
                # inject the file path, but usually keeping it clean is better for 'imports'.
                chunks.append({
                    "text": gap_text, 
                    "metadata": {
                        "id": generate_id(file_path, gap_start_line, gap_end_line),
                        "type": "glue_code",
                        "symbol": "gap",
                        "start_line": gap_start_line,
                        "end_line": gap_end_line,
                        "parent_context": "module_level"
                    }
                })

        # --- 3. Capture Logical Node (The Method) ---
        node_text = code_bytes[node.start_byte:node.end_byte].decode("utf-8", errors='replace')
        
        
        final_text = node_text

        symbol_name = "unknown"
        name_node = node.child_by_field_name(config["name_field"])
        if name_node:
            symbol_name = name_node.text.decode("utf-8", errors='replace')

        node_start_line = node.start_point[0] + 1
        node_end_line = node.end_point[0] + 1
            
        # Check token limit on the FINAL text (including injection)
        if count_tokens(final_text) > MAX_TOKENS:
            # We split the raw node_text, then prepend header to the first chunk
            # (or all chunks, depending on preference. Here we prepend to all for safety)
            splits = split_by_tokens(node_text, max_tokens=MAX_TOKENS, start_line=node_start_line)
            for split in splits:
                chunks.append({
                    "text": split["text"], # Inject into every split
                    "metadata": {
                        "id": generate_id(file_path, split["start_line"], split["end_line"]),
                        "type": node.type,
                        "symbol": symbol_name,
                        "start_line": split["start_line"],
                        "end_line": split["end_line"],
                        "parent_context": parent_context_meta
                    }
                })
        else:
            chunks.append({
                "text": final_text, # <--- The Context Injected Text
                "metadata": {
                    "id": generate_id(file_path, node_start_line, node_end_line),
                    "type": node.type,
                    "symbol": symbol_name,
                    "start_line": node_start_line,
                    "end_line": node_end_line,
                    "parent_context": parent_context_meta
                }
            })
        
        last_end_byte = node.end_byte
        last_end_line = node_end_line 

    # --- 4. Capture Tail Code ---
    if last_end_byte < len(code_bytes):
        tail_text = code_bytes[last_end_byte:].decode("utf-8", errors='replace')
        if tail_text.strip():
            tail_end_line = last_end_line + tail_text.count('\n')
            chunks.append({
                "text": tail_text,
                "metadata": {
                    "id": generate_id(file_path, last_end_line, tail_end_line),
                    "type": "glue_code",
                    "symbol": "tail",
                    "start_line": last_end_line,
                    "end_line": tail_end_line,
                    "parent_context": "module_level"
                }
            })

    chunks.sort(key=lambda x: x["metadata"]["start_line"])
    return chunks

def chunk_unknown(file_path, content, text_splitter):
    """Chunk unknown file types using a simple text splitter."""
    text = content.decode("utf-8", errors='replace')
    splits = text_splitter.split_text(text)
    
    chunks = []
    for i, split in enumerate(splits):
        chunk_metadata = {
            "id": generate_id(file_path, i, 0),
        }
        chunks.append({
            "text": split,
            "metadata": chunk_metadata
        })
    return chunks