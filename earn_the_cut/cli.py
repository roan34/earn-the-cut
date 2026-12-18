"""Command line interface for Earn the Cut."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .template import DEFAULT_TEMPLATE
from .validate import check_deliver, check_generate, check_plan

PROG = "earn-the-cut"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        allow_abbrev=False,
        description=(
            "Evidence gates for AI-generated short videos. Validates a project "
            "JSON through the plan, generate, or deliver gate."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser(
        "init", allow_abbrev=False, help="create a JSON project template"
    )
    p_init.add_argument("path", nargs="?", default="video-project.json")
    p_init.add_argument(
        "--force",
        action="store_true",
        help="overwrite the file if it already exists",
    )

    p_check = sub.add_parser(
        "check", allow_abbrev=False, help="run a gate against a project JSON file"
    )
    p_check.add_argument("project", help="path to the project JSON file")
    p_check.add_argument(
        "--stage",
        choices=("plan", "generate", "deliver"),
        default="plan",
        help="gate to run (default: plan)",
    )
    p_check.add_argument(
        "--json",
        action="store_true",
        help="emit machine-readable JSON instead of human-readable output",
    )
    return parser


def _result(
    gate: str,
    project: str,
    issues: List[Dict[str, Any]],
    notes: Optional[List[str]] = None,
    media: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "tool": PROG,
        "version": __version__,
        "gate": gate,
        "project": str(project),
        "passed": len(issues) == 0,
        "issue_count": len(issues),
        "issues": issues,
        "notes": notes or [],
        "media": media,
    }


def format_human(result: Dict[str, Any]) -> str:
    lines = [
        f"{PROG} {result['version']} — gate: {result['gate']}",
        f"project: {result['project']}",
        f"result: {'PASS' if result['passed'] else 'FAIL'} — {result['issue_count']} issue(s)",
    ]
    for note in result.get("notes") or []:
        lines.append(f"note: {note}")
    for issue in result["issues"]:
        lines.append(f"  [{issue['stage']}] {issue['field']}: {issue['message']}")
    media = result.get("media")
    if media:
        lines.append("media:")
        lines.append(
            f"  supplied: {media.get('supplied')}  "
            f"exists: {media.get('exists')}  "
            f"non_empty: {media.get('non_empty')}  "
            f"verified: {media.get('verified')}"
        )
        if media.get("reason"):
            lines.append(f"  reason: {media.get('reason')}")
        if media.get("moov_before_mdat") is not None:
            lines.append(f"  moov_before_mdat: {media.get('moov_before_mdat')}")
    return "\n".join(lines)


def cmd_init(path: str, force: bool) -> int:
    # Keep the original spelling through open, including trailing / and /.
    try:
        existed = force and os.path.exists(path)
        with open(path, "w" if force else "x", encoding="utf-8") as handle:
            handle.write(json.dumps(DEFAULT_TEMPLATE, indent=2) + "\n")
    except (OSError, ValueError) as exc:
        if isinstance(exc, FileExistsError) and not force and os.path.isfile(path):
            print(
                _sanitize(f"error: {path} already exists (use --force to overwrite)"),
                file=sys.stderr,
            )
            return 1
        print(_sanitize(f"error: cannot write {path}: {exc}"), file=sys.stderr)
        return 2
    action = "overwrote" if existed else "created"
    print(_sanitize(f"{action} {path}"))
    return 0


def _sanitize(obj):
    """Recursively sanitize strings for safe UTF-8 output.
    Replaces unpaired surrogates and any invalid sequences.
    """
    if isinstance(obj, str):
        return obj.encode("utf-8", "surrogatepass").decode("utf-8", "replace")
    if isinstance(obj, dict):
        return {_sanitize(k): _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj


def _error_result(gate: str, project: str, message: str, as_json: bool) -> int:
    """Emit a structured error result for JSON mode, or plain error for human mode."""
    message = _sanitize(message)
    project = _sanitize(project)
    result = _result(gate, project, [{"field": "input", "message": message, "stage": "input"}])
    if as_json:
        print(json.dumps(_sanitize(result), indent=2, ensure_ascii=False))
    else:
        print(f"error: {message}", file=sys.stderr)
    return 2


def cmd_check(project: str, stage: str, as_json: bool) -> int:
    # Handle filesystem errors (ENAMETOOLONG, ENOENT, etc.) cleanly.
    # Use os.path.isfile to preserve literal path spelling (pathlib strips
    # trailing slashes and "." segments).
    try:
        is_file = os.path.isfile(project)
    except (OSError, ValueError) as exc:
        return _error_result(stage, project, f"cannot access project file: {exc}", as_json)
    if not is_file:
        return _error_result(stage, project, f"project file not found: {project}", as_json)
    try:
        with open(project, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        return _error_result(stage, project, f"cannot read project file: {exc}", as_json)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        # json.JSONDecodeError: malformed JSON.
        # ValueError: int exceeds sys.get_int_max_str_digits() limit.
        # RecursionError: deeply nested structure (e.g., 10000 '[').
        return _error_result(stage, project, f"invalid JSON: {exc}", as_json)

    # Resolve base_dir safely (can fail on symlink loops).
    try:
        base_dir = Path(project).parent.resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        return _error_result(stage, project, f"cannot resolve project directory: {exc}", as_json)

    notes: List[str] = []
    if stage == "plan":
        issues = check_plan(data)
        result = _result("plan", project, issues)
    elif stage == "generate":
        issues = check_generate(data)
        if isinstance(data, dict):
            intake = data.get("intake")
            backend = intake.get("backend") if isinstance(intake, dict) else None
            if backend in ("code-video", "live-action"):
                notes.append(
                    f"{backend} backend-specific approvals are experimental in v0.1 "
                    "and are not enforced"
                )
        result = _result("generate", project, issues, notes=notes)
    else:
        issues, media = check_deliver(data, base_dir)
        result = _result("deliver", project, issues, media=media)

    if as_json:
        # Sanitize all strings in the result to ensure valid UTF-8 output.
        safe_result = _sanitize(result)
        print(json.dumps(safe_result, indent=2, ensure_ascii=False))
    else:
        # Sanitize human output too (surrogate-safe).
        print(format_human(_sanitize(result)))
    return 0 if result["passed"] else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "init":
        return cmd_init(args.path, args.force)
    return cmd_check(args.project, args.stage, args.json)
