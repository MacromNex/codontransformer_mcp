#!/usr/bin/env python3
"""Generate a pip requirements file with SHA-256 hashes for pinned wheels."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_pins(requirements_path: Path) -> list[Requirement]:
    requirements = []
    for line_number, raw in enumerate(
        requirements_path.read_text(encoding="utf-8").splitlines(), 1
    ):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        if requirement.extras or requirement.marker or requirement.url:
            raise ValueError(
                f"Unsupported requirement at line {line_number}: {line}"
            )
        if len(requirement.specifier) != 1:
            raise ValueError(
                f"Requirement must be exactly pinned at line {line_number}: "
                f"{line}"
            )
        specifier = next(iter(requirement.specifier))
        if specifier.operator != "==":
            raise ValueError(
                f"Requirement must be exactly pinned at line {line_number}: "
                f"{line}"
            )
        requirements.append(requirement)
    if not requirements:
        raise ValueError(f"No requirements found in {requirements_path}")
    return requirements


def download_wheels(
    requirements_path: Path,
    download_dir: Path,
    python_executable: str,
) -> None:
    download_dir.mkdir(parents=True, exist_ok=True)
    if any(download_dir.iterdir()):
        raise ValueError(f"Download directory must be empty: {download_dir}")
    temp_dir = download_dir / ".pip-tmp"
    cache_dir = download_dir / ".pip-cache"
    xdg_cache_dir = download_dir / ".xdg-cache"
    for path in (temp_dir, cache_dir, xdg_cache_dir):
        path.mkdir()
    command = [
        python_executable,
        "-m",
        "pip",
        "download",
        "--disable-pip-version-check",
        "--no-input",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--no-deps",
        "--dest",
        str(download_dir),
        "--requirement",
        str(requirements_path),
    ]
    environment = os.environ.copy()
    environment.update(
        {
            "TMPDIR": str(temp_dir),
            "PIP_CACHE_DIR": str(cache_dir),
            "XDG_CACHE_HOME": str(xdg_cache_dir),
        }
    )
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            env=environment,
        )
    finally:
        for path in (temp_dir, cache_dir, xdg_cache_dir):
            shutil.rmtree(path, ignore_errors=True)
    if result.returncode != 0:
        details = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"pip download failed:\n{details}")


def wheel_metadata(path: Path) -> tuple[str, Version]:
    if not zipfile.is_zipfile(path):
        raise ValueError(f"Not a valid wheel archive: {path}")
    with zipfile.ZipFile(path) as archive:
        metadata_files = [
            name
            for name in archive.namelist()
            if name.count("/") == 1
            and name.endswith(".dist-info/METADATA")
        ]
        if len(metadata_files) != 1:
            raise ValueError(
                f"Wheel must contain exactly one METADATA file: {path}"
            )
        metadata = BytesParser(policy=email_policy).parsebytes(
            archive.read(metadata_files[0])
        )
    name = metadata.get("Name")
    version = metadata.get("Version")
    if not name or not version:
        raise ValueError(f"Wheel METADATA lacks Name or Version: {path}")
    return canonicalize_name(name), Version(version)


def generate_hash_lock(
    requirements_path: Path,
    output_path: Path,
    download_dir: Path,
    python_executable: str | None = None,
) -> None:
    requirements_path = Path(requirements_path)
    output_path = Path(output_path)
    download_dir = Path(download_dir)
    requirements = parse_pins(requirements_path)
    download_wheels(
        requirements_path,
        download_dir,
        python_executable or sys.executable,
    )

    expected = {
        canonicalize_name(requirement.name): Version(
            next(iter(requirement.specifier)).version
        )
        for requirement in requirements
    }
    wheels: dict[str, list[Path]] = {}
    for wheel_path in sorted(download_dir.glob("*.whl")):
        filename_name, filename_version, _build, _tags = (
            parse_wheel_filename(wheel_path.name)
        )
        metadata_name, metadata_version = wheel_metadata(wheel_path)
        if (
            canonicalize_name(filename_name) != metadata_name
            or filename_version != metadata_version
        ):
            raise ValueError(
                f"Wheel filename and METADATA disagree: {wheel_path.name}"
            )
        if expected.get(filename_name) != filename_version:
            raise ValueError(
                f"Unexpected downloaded wheel: {wheel_path.name}"
            )
        wheels.setdefault(filename_name, []).append(wheel_path)

    lines = [
        f"# Generated from {requirements_path.name} with SHA-256 wheel hashes.",
        "# Regenerate with scripts/generate_hash_lock.py after lock updates.",
    ]
    for requirement in requirements:
        name = canonicalize_name(requirement.name)
        expected_version = expected[name]
        matches = wheels.get(name, [])
        if not matches:
            raise ValueError(
                f"No downloaded wheel for {requirement} "
                f"(expected {expected_version})"
            )
        hashes = [sha256_file(path) for path in matches]
        lines.append(f"{requirement} \\")
        for index, digest in enumerate(hashes, 1):
            suffix = " \\" if index < len(hashes) else ""
            lines.append(f"    --hash=sha256:{digest}{suffix}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(output_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--download-dir", required=True, type=Path)
    parser.add_argument("--python", default=sys.executable)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        generate_hash_lock(
            requirements_path=args.requirements,
            output_path=args.output,
            download_dir=args.download_dir,
            python_executable=args.python,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
