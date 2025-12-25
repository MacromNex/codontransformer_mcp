"""
I/O utilities for CodonTransformer MCP scripts.

These functions handle file operations with proper error handling
and directory management.
"""

import json
from pathlib import Path
from typing import Union, Dict, Any


def load_json(file_path: Union[str, Path]) -> Dict[str, Any]:
    """Load JSON file with error handling."""
    try:
        with open(file_path, 'r') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        raise ValueError(f"Error loading JSON file {file_path}: {e}")


def save_json(data: Dict[str, Any], file_path: Union[str, Path], indent: int = 2) -> None:
    """Save data to JSON file."""
    file_path = Path(file_path)
    ensure_directory(file_path.parent)

    try:
        with open(file_path, 'w') as f:
            json.dump(data, f, indent=indent, ensure_ascii=False)
    except Exception as e:
        raise ValueError(f"Error saving JSON file {file_path}: {e}")


def save_text(content: str, file_path: Union[str, Path]) -> None:
    """Save text content to file."""
    file_path = Path(file_path)
    ensure_directory(file_path.parent)

    try:
        with open(file_path, 'w') as f:
            f.write(content)
    except Exception as e:
        raise ValueError(f"Error saving text file {file_path}: {e}")


def load_text(file_path: Union[str, Path]) -> str:
    """Load text content from file."""
    try:
        with open(file_path, 'r') as f:
            return f.read()
    except FileNotFoundError as e:
        raise ValueError(f"File not found: {file_path}")
    except Exception as e:
        raise ValueError(f"Error loading text file {file_path}: {e}")


def ensure_directory(dir_path: Union[str, Path]) -> None:
    """Ensure directory exists, create if not."""
    Path(dir_path).mkdir(parents=True, exist_ok=True)