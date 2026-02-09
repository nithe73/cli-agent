import subprocess
import os
import re
from pathlib import Path
from typing import Optional
from collections import deque

from .config import DANGEROUS_PATTERNS

def run_command(
    command: str,
    working_directory: str = ".",
    timeout: int = 30,
    capture_stderr: bool = True,
    env_vars: Optional[dict] = None
) -> dict:
    """Execute shell commands safely with timeout and environment control."""
    # block dangerous commands
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return {
                "status": "error",
                "error_message": "Command blocked: potentially destructive operation."
            }
    
    try:
        cwd = Path(working_directory).resolve()
        
        if not cwd.exists():
            return {
                "status": "error",
                "error_message": f"Working directory not found: {working_directory}"
            }

        run_env = os.environ.copy()
        if env_vars:
            run_env.update(env_vars)
            
        result = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=run_env,
            stdin=subprocess.DEVNULL
        )
        
        return {
            "status": "success",
            "command": command,
            "stdout": result.stdout,
            "stderr": result.stderr if capture_stderr else "",
            "return_code": result.returncode
        }
        
    except subprocess.TimeoutExpired:
        return {"status": "error", "error_message": f"Command timed out ({timeout}s)"}
    except Exception as e:
        return {"status": "error", "error_message": f"Execution error: {str(e)}"}


def get_shell_history(n: int = 10) -> dict:
    """Retrieve the last n commands from shell history (bash/zsh)."""
    try:
        home_dir = Path.home()
        
        history_files = [
            home_dir / ".zsh_history",
            home_dir / ".bash_history",
            home_dir / ".sh_history",
            home_dir / ".history",
        ]
        
        history_file = None
        for hf in history_files:
            if hf.exists() and hf.is_file():
                history_file = hf
                break
        
        if history_file is None:
            return {
                "status": "error",
                "error_message": "No shell history file found."
            }
        
        # use deque to grab just the last n lines
        raw_lines = []
        try:
            with open(history_file, 'r', encoding='utf-8', errors='replace') as f:
                raw_lines = list(deque(f, maxlen=n))
        except Exception:
             return {"status": "error", "error_message": "Failed to read history file."}
        
        commands = []
        zsh_pattern = re.compile(r'^:\s*\d+:\d+;')

        for line in raw_lines:
            line = line.strip()
            if not line:
                continue
            
            # zsh format has timestamps, strip them
            if zsh_pattern.match(line):
                parts = line.split(';', 1)
                if len(parts) > 1:
                    line = parts[1]
            
            commands.append(line)
        
        formatted_lines = [f"{i+1:3d} | {cmd}" for i, cmd in enumerate(commands)]
        
        return {
            "status": "success",
            "history_file": str(history_file),
            "commands": commands,
            "count": len(commands),
            "formatted": "\n".join(formatted_lines)
        }
        
    except Exception as e:
        return {"status": "error", "error_message": f"History error: {str(e)}"}
