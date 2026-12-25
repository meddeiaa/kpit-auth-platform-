"""Helpers for safely resolving user-provided filesystem paths."""
from pathlib import Path
from typing import Iterable


class UnsafePathError(ValueError):
    """Raised when a user-provided path escapes its allowed directory."""


def resolve_within(base_dir: Path, user_path: str, *, suffixes: Iterable[str] = ()) -> Path:
    """Resolve ``user_path`` and ensure it remains inside ``base_dir``.

    The helper rejects null bytes, absolute paths and Windows-style separators
    so that validation is consistent on Linux and Windows hosts.
    """
    if not isinstance(user_path, str) or not user_path.strip():
        raise UnsafePathError("Path must be a non-empty string")
    if "\x00" in user_path or "\\" in user_path:
        raise UnsafePathError("Invalid path")

    base = Path(base_dir).resolve()
    candidate = (base / user_path).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise UnsafePathError("Path escapes the allowed directory") from exc

    allowed_suffixes = tuple(suffixes)
    if allowed_suffixes and candidate.suffix.lower() not in allowed_suffixes:
        raise UnsafePathError("Invalid file type")
    return candidate


def resolve_filename(base_dir: Path, filename: str, *, suffix: str) -> Path:
    """Resolve a single file name directly under ``base_dir``."""
    if not isinstance(filename, str) or Path(filename).name != filename:
        raise UnsafePathError("Only a file name is allowed")
    return resolve_within(base_dir, filename, suffixes=(suffix.lower(),))


def resolve_suite(base_dir: Path, suite_name: str) -> Path:
    """Resolve an existing Robot Framework suite below the suites directory."""
    return resolve_filename(base_dir, suite_name, suffix=".robot")


def resolve_report_file(results_dir: Path, subpath: str) -> Path:
    """Resolve an allowed report artifact below the results directory."""
    target = resolve_within(
        results_dir,
        subpath,
        suffixes=(".html", ".xml", ".png"),
    )
    if target.name not in {"report.html", "log.html", "output.xml"} and target.suffix.lower() != ".png":
        raise UnsafePathError("Report file is not allowed")
    return target


def resolve_report_folder(results_dir: Path, folder: str) -> Path:
    """Resolve ``latest`` or a single report job directory."""
    if folder == "latest":
        return results_dir.resolve()
    if not isinstance(folder, str) or Path(folder).name != folder:
        raise UnsafePathError("Invalid report folder")
    return resolve_within(results_dir, folder)
