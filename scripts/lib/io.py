"""
I/O utilities for CodonTransformer MCP scripts.

These functions handle file operations with proper error handling
and directory management.
"""

import csv
import json
import os
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, Sequence, Union


class UnsafeOutputPath(ValueError):
    """Raised when an output path crosses a symlink or unsafe file type."""


def escape_csv_cell(value: Any) -> Any:
    """Prefix spreadsheet formulas so CSV readers do not execute them."""
    if not isinstance(value, str):
        return value
    probe = value.lstrip("\t\r\n ")
    if probe.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _open_parent_dir(path: Path) -> int:
    if any(part == ".." for part in path.parent.parts):
        raise UnsafeOutputPath(
            f"Refusing parent traversal in output path: {path}"
        )
    absolute_parent = Path(os.path.abspath(path.parent))
    if not absolute_parent.is_absolute():
        raise UnsafeOutputPath(
            f"Output parent must be absolute after normalization: {path.parent}"
        )
    flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    current_fd = os.open(absolute_parent.anchor or os.sep, flags)
    try:
        for part in absolute_parent.parts[1:]:
            try:
                next_fd = os.open(part, flags, dir_fd=current_fd)
            except FileNotFoundError:
                os.mkdir(part, 0o777, dir_fd=current_fd)
                next_fd = os.open(part, flags, dir_fd=current_fd)
            except OSError as exc:
                raise UnsafeOutputPath(
                    "Refusing symlink or non-directory output path component: "
                    f"{absolute_parent}: {exc}"
                ) from exc
            os.close(current_fd)
            current_fd = next_fd
        return current_fd
    except OSError as exc:
        os.close(current_fd)
        raise UnsafeOutputPath(
            f"Refusing unsafe output parent: {path.parent}: {exc}"
        ) from exc
    except Exception:
        os.close(current_fd)
        raise


def validate_no_symlink_components(
    file_path: Union[str, Path],
    *,
    include_leaf: bool = False,
) -> None:
    """Reject symlinks in existing path components without creating anything."""
    if any(part == ".." for part in Path(file_path).parts):
        raise UnsafeOutputPath(
            f"Refusing parent traversal in output path: {file_path}"
        )
    absolute = Path(os.path.abspath(file_path))
    parts = absolute.parts[1:]
    if not include_leaf:
        parts = parts[:-1]
    current = Path(absolute.anchor or os.sep)
    for part in parts:
        current /= part
        try:
            component_stat = current.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(component_stat.st_mode):
            raise UnsafeOutputPath(
                f"Refusing symlink output path component: {current}"
            )


def validate_output_path(file_path: Union[str, Path]) -> Path:
    """Reject symlink and non-regular output targets before multi-file writes."""
    path = Path(file_path)
    if not path.name:
        raise UnsafeOutputPath(f"Invalid output path: {path}")
    dir_fd = _open_parent_dir(path)
    try:
        try:
            target_stat = os.stat(
                path.name,
                dir_fd=dir_fd,
                follow_symlinks=False,
            )
        except FileNotFoundError:
            return path
        if stat.S_ISLNK(target_stat.st_mode):
            raise UnsafeOutputPath(f"Refusing symlink output path: {path}")
        if not stat.S_ISREG(target_stat.st_mode):
            raise UnsafeOutputPath(
                f"Output target must be a regular file: {path}"
            )
        return path
    finally:
        os.close(dir_fd)


@contextmanager
def atomic_output(
    file_path: Union[str, Path],
    mode: str = "w",
    encoding: str = "utf-8",
    newline: Union[str, None] = None,
) -> Iterator[Any]:
    """Write through an exclusive temporary file and atomically replace target."""
    path = Path(file_path)
    if not path.name:
        raise UnsafeOutputPath(f"Invalid output path: {path}")
    dir_fd = _open_parent_dir(path)
    temporary_name = f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        try:
            target_stat = os.stat(
                path.name,
                dir_fd=dir_fd,
                follow_symlinks=False,
            )
        except FileNotFoundError:
            target_stat = None
        existing_mode = None
        if target_stat is not None:
            if stat.S_ISLNK(target_stat.st_mode):
                raise UnsafeOutputPath(f"Refusing symlink output path: {path}")
            if not stat.S_ISREG(target_stat.st_mode):
                raise UnsafeOutputPath(
                    f"Output target must be a regular file: {path}"
                )
            existing_mode = stat.S_IMODE(target_stat.st_mode)

        fd = os.open(temporary_name, flags, 0o600, dir_fd=dir_fd)
        if "b" in mode:
            handle = os.fdopen(fd, mode)
        else:
            handle = os.fdopen(fd, mode, encoding=encoding, newline=newline)
        try:
            yield handle
            handle.flush()
            os.fsync(handle.fileno())
            if existing_mode is not None:
                os.fchmod(handle.fileno(), existing_mode)
        finally:
            handle.close()
        os.replace(
            temporary_name,
            path.name,
            src_dir_fd=dir_fd,
            dst_dir_fd=dir_fd,
        )
        temporary_name = ""
        try:
            os.fsync(dir_fd)
        except OSError:
            pass
    finally:
        if temporary_name:
            try:
                os.unlink(temporary_name, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
        os.close(dir_fd)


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
    try:
        with atomic_output(file_path, "w") as f:
            json.dump(data, f, indent=indent, ensure_ascii=False)
    except UnsafeOutputPath:
        raise
    except Exception as e:
        raise ValueError(f"Error saving JSON file {file_path}: {e}")


def save_text(content: str, file_path: Union[str, Path]) -> None:
    """Save text content to file."""
    file_path = Path(file_path)
    try:
        with atomic_output(file_path, "w") as f:
            f.write(content)
    except UnsafeOutputPath:
        raise
    except Exception as e:
        raise ValueError(f"Error saving text file {file_path}: {e}")


def save_dataframe_csv(
    dataframe: Any,
    file_path: Union[str, Path],
) -> None:
    """Write a DataFrame as CSV with formula escaping and atomic replacement."""
    safe_rows = dataframe.copy()
    safe_rows.columns = [
        escape_csv_cell(column) for column in safe_rows.columns
    ]
    for column in safe_rows.columns:
        safe_rows[column] = safe_rows[column].map(escape_csv_cell)
    try:
        with atomic_output(file_path, "w", newline="") as handle:
            safe_rows.to_csv(handle, index=False)
    except UnsafeOutputPath:
        raise
    except Exception as e:
        raise ValueError(f"Error saving CSV file {file_path}: {e}") from e


def save_csv_rows(
    rows: Iterable[Dict[str, Any]],
    fieldnames: Sequence[str],
    file_path: Union[str, Path],
) -> None:
    """Write dictionary rows as CSV with formula escaping."""
    try:
        with atomic_output(file_path, "w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [escape_csv_cell(field) for field in fieldnames]
            )
            for row in rows:
                writer.writerow(
                    [escape_csv_cell(row.get(key, "")) for key in fieldnames]
                )
    except UnsafeOutputPath:
        raise
    except Exception as e:
        raise ValueError(f"Error saving CSV file {file_path}: {e}") from e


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
