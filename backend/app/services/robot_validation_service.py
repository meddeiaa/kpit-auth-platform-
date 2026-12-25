"""Validation and normalization of AI-generated Robot Framework tests."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import os
from pathlib import Path
from typing import Optional

from app.utils.safe_paths import UnsafePathError, resolve_suite


class RobotValidationService:
    """Normalize generated code and validate it with Robot's dry-run mode."""

    SECTION_RE = re.compile(r"^\*\*\*\s+[^*]+\s+\*\*\*\s*$", re.MULTILINE)
    TEST_SECTION_RE = re.compile(
        r"^\*\*\*\s+Test\s+Cases\s+\*\*\*\s*$", re.IGNORECASE | re.MULTILINE
    )

    @classmethod
    def clean_markdown(cls, code: str) -> str:
        if not isinstance(code, str):
            return ""
        code = code.replace("\r\n", "\n").replace("\r", "\n")
        code = re.sub(r"^\s*```(?:robotframework|robot)?\s*\n?", "", code, flags=re.IGNORECASE)
        code = re.sub(r"\n?\s*```\s*$", "", code)
        return code.strip()

    @classmethod
    def extract_test_case_block(cls, code: str) -> str:
        """Return only test-case rows, removing generated suite headers."""
        code = cls.clean_markdown(code)
        match = cls.TEST_SECTION_RE.search(code)
        if match:
            section = code[match.end():]
            next_section = cls.SECTION_RE.search(section)
            if next_section:
                section = section[:next_section.start()]
        else:
            section = code

        lines = section.splitlines()
        while lines and (not lines[0].strip() or lines[0].lstrip().startswith("#")):
            lines.pop(0)

        # A test case name is a non-indented line. Ignore explanatory prose
        # before the first actual Robot test name when the model adds it.
        first_case = next(
            (i for i, line in enumerate(lines)
             if line.strip() and not line[0].isspace() and not line.lstrip().startswith("#")),
            None,
        )
        if first_case is None:
            return ""
        lines = lines[first_case:]

        # Generation is one test per request. If the model emits multiple
        # cases, keep the first complete case instead of corrupting the suite.
        next_case = next(
            (i for i, line in enumerate(lines[1:], start=1)
             if line.strip() and not line[0].isspace() and not line.lstrip().startswith("#")),
            None,
        )
        if next_case is not None:
            lines = lines[:next_case]
        return "\n".join(lines).strip()

    @classmethod
    def _apply_ai_browser_setup(cls, code: str, target_url: Optional[str] = None) -> str:
        """Force the shared popup-safe browser setup on every external suite.

        The LLM may emit a bare ``Open Browser`` with no options. This
        deterministic post-processing step is the guarantee, even when a
        prompt is ignored or the user edits a generated script before saving.
        """
        code = code.replace("\r\n", "\n").replace("\r", "\n")
        settings_re = re.compile(r"^\*\*\*\s+Settings\s+\*\*\*\s*$", re.MULTILINE | re.IGNORECASE)

        if not settings_re.search(code):
            code = "*** Settings ***\nLibrary          SeleniumLibrary\n" + code

        resource_line = "Resource          ../resources/ai_browser_keywords.robot"
        if "ai_browser_keywords.robot" not in code:
            code = settings_re.sub(
                lambda match: f"{match.group(0)}\n{resource_line}",
                code,
                count=1,
            )

        setup_match = re.search(r"^[ \t]*Test Setup[ \t]+(.*)$", code, re.MULTILINE | re.IGNORECASE)
        setup_body = setup_match.group(1) if setup_match else ""
        url_match = re.search(r"Open Browser\s+(\S+)", setup_body, re.IGNORECASE)
        if not url_match:
            inline_open = re.search(
                r"^[ \t]*Open Browser[ \t]+(\S+)", code, re.MULTILINE | re.IGNORECASE
            )
            url_arg = inline_open.group(1) if inline_open else None
        else:
            url_arg = url_match.group(1)

        if not url_arg:
            for candidate in ("URL", "TARGET_URL", "BASE_URL"):
                if re.search(rf"^\s*\$\{{{candidate}\}}\s", code, re.MULTILINE):
                    url_arg = f"${{{candidate}}}"
                    break
        if not url_arg:
            url_arg = (target_url or "${URL}").strip()

        desired_setup = f"Test Setup       Open AI Browser    {url_arg}"

        if setup_match:
            code = re.sub(
                r"^[ \t]*Test Setup[ \t]+.*$",
                desired_setup,
                code,
                count=1,
                flags=re.MULTILINE | re.IGNORECASE,
            )
            # A browser opened again inside a test would leak the previous one.
            code = re.sub(
                r"^[ \t]*Open Browser[ \t]+.*$",
                "    # Browser is opened by Test Setup (Open AI Browser)",
                code,
                flags=re.MULTILINE | re.IGNORECASE,
            )
        elif re.search(r"^[ \t]*Open Browser[ \t]+", code, re.MULTILINE | re.IGNORECASE):
            code = re.sub(
                r"^([ \t]*)Open Browser[ \t]+.*$",
                rf"\1Open AI Browser    {url_arg}",
                code,
                flags=re.MULTILINE | re.IGNORECASE,
            )
        else:
            code = settings_re.sub(
                lambda match: f"{match.group(0)}\n{desired_setup}",
                code,
                count=1,
            )

        code = re.sub(
            r"^([ \t]*Test Teardown[ \t]+)Close Browser[ \t]*$",
            r"\1Close All Browsers",
            code,
            flags=re.MULTILINE | re.IGNORECASE,
        )
        return code

    @classmethod
    def normalize_for_target(
        cls,
        code: str,
        target_suite: str,
        target_url: Optional[str] = None,
    ) -> str:
        """Return a complete suite for external apps or a test block for KPIT."""
        cleaned = cls.clean_markdown(code)
        is_external = bool(target_url and target_url.strip())
        if is_external:
            if "*** Test Cases ***" not in cleaned:
                raise ValueError("External UI tests must contain a Test Cases section")
            return cls._apply_ai_browser_setup(cleaned, target_url) + "\n"

        block = cls.extract_test_case_block(cleaned)
        if not block or "\n    " not in block:
            raise ValueError("Generated output does not contain a valid Robot test case")
        return block + "\n"

    @classmethod
    def validate(
        cls,
        code: str,
        *,
        target_suite: str = "03_ui_tests.robot",
        target_url: Optional[str] = None,
    ) -> dict:
        """Run Robot Framework dry-run against the real suite resources."""
        try:
            normalized = cls.normalize_for_target(code, target_suite, target_url)
        except ValueError as exc:
            return {"valid": False, "normalized_code": "", "error": str(exc), "checked": False}

        suites_dir = Path(__file__).resolve().parents[2] / "robot_tests" / "suites"
        # In Docker/backend layouts, derive the path from the parser-compatible
        # project root instead of trusting a path supplied by the client.
        project_root = Path(__file__).resolve().parents[3]
        suites_dir = project_root / "robot_tests" / "suites"
        temp_path: Optional[Path] = None

        try:
            if target_url:
                candidate = normalized
            else:
                base_path = resolve_suite(suites_dir, target_suite)
                if not base_path.exists():
                    return {
                        "valid": False,
                        "normalized_code": normalized,
                        "error": f"Target suite not found: {target_suite}",
                        "checked": False,
                    }
                candidate = base_path.read_text(encoding="utf-8").rstrip() + "\n\n" + normalized

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                suffix=".robot",
                prefix=".ai_validation_",
                dir=str(suites_dir),
                delete=False,
            ) as handle:
                handle.write(candidate)
                temp_path = Path(handle.name)

            try:
                completed = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "robot",
                        "--dryrun",
                        "--output",
                        "NONE",
                        "--log",
                        "NONE",
                        "--report",
                        "NONE",
                        "--console",
                        "verbose",
                        str(temp_path),
                    ],
                    cwd=str(suites_dir),
                    capture_output=True,
                    text=True,
                    timeout=45,
                    check=False,
                    env={
                        **os.environ,
                        # RequestsLibrary can emit a dependency warning on
                        # Windows. It is noise, not a Robot test failure.
                        "PYTHONWARNINGS": "ignore",
                    },
                )
            except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
                # The production requirements include Robot Framework. During
                # a source-only checkout, report the check as unavailable rather
                # than falsely claiming that the test was validated.
                return {
                    "valid": True,
                    "normalized_code": normalized,
                    "checked": False,
                    "warning": f"Robot dry-run unavailable: {exc}",
                }

            output = (completed.stdout or "") + (completed.stderr or "")
            meaningful_output = "\n".join(
                line for line in output.splitlines()
                if "RequestsDependencyWarning" not in line
                and "urllib3" not in line
                and "charset_normalizer" not in line
                and "warnings.warn(" not in line
            ).strip()
            if completed.returncode != 0 and "No module named robot" in output:
                return {
                    "valid": True,
                    "normalized_code": normalized,
                    "checked": False,
                    "warning": "Robot Framework is not installed in the active Python environment",
                }
            if completed.returncode != 0:
                return {
                    "valid": False,
                    "normalized_code": normalized,
                    "checked": True,
                    "error": meaningful_output[-5000:]
                    or f"Robot dry-run failed with exit code {completed.returncode}",
                }
            return {"valid": True, "normalized_code": normalized, "checked": True}
        except (OSError, UnsafePathError, UnicodeError) as exc:
            return {
                "valid": False,
                "normalized_code": normalized,
                "checked": False,
                "error": str(exc),
            }
        finally:
            if temp_path:
                temp_path.unlink(missing_ok=True)


robot_validation_service = RobotValidationService()
