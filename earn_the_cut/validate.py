"""Validation rules for the plan, generate, and deliver gates.

All validators collect and return every discoverable issue instead of
stopping at the first one. Each issue names the exact field to fix.
"""

from __future__ import annotations

import math
import re
from decimal import Context, Decimal, localcontext
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .mp4 import inspect_mp4_file

ALLOWED_BACKENDS = ("ai-video", "code-video", "live-action")
SCHEMA_VERSION = 1

DURATION_TOLERANCE_ABS = Decimal("0.5")  # seconds
DURATION_TOLERANCE_REL = Decimal("0.02")  # 2%

# Placeholder tokens matched case-insensitively. Anchored at the start of the
# stripped value so a genuine sentence that merely mentions a to-do list
# (for example "Today's todo: fix the lamp") is NOT treated as an unfinished
# marker, while "TODO", "TODO - add conflict", "TODO add scene", "TBD.",
# "[TBD]", "TBD : later" and the like are.
PLACEHOLDER_EXACT = {
    "todo",
    "tbd",
    "placeholder",
    "xxx",
    "…",
    "n/a",
    "na",
    "tba",
}
PLACEHOLDER_START = re.compile(
    r"^(todo|tbd|placeholder|xxx|tba|na|n/a)\b", re.IGNORECASE
)
PLACEHOLDER_BRACKETED = re.compile(
    # A bracketed placeholder token at the start of the value, optionally
    # followed by more to-do directive text (e.g. "[TBD] add scene").
    r"^\[\s*(todo|tbd|placeholder|xxx|tba|na|n/a)\s*\]", re.IGNORECASE
)


def is_placeholder(value: Any) -> bool:
    """True if value is empty/whitespace or a known placeholder token."""
    if not isinstance(value, str):
        return False
    s = value.strip()
    if not s:
        return True
    low = s.casefold()
    if low in PLACEHOLDER_EXACT:
        return True
    if PLACEHOLDER_START.match(low):
        return True
    if PLACEHOLDER_BRACKETED.match(low):
        return True
    return False


def is_finite_number(value: Any) -> bool:
    """True for int/float that is finite; booleans are not numbers.

    Huge integers (for example 10**400) cannot be converted to float and must
    fail as a gate error, not raise OverflowError.
    """
    if isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def parse_aspect_ratio(value: Any) -> Optional[tuple]:
    """Parse 'W:H' into positive integers, or None if invalid."""
    if not isinstance(value, str):
        return None
    parts = value.split(":")
    if len(parts) != 2:
        return None
    try:
        width = int(parts[0])
        height = int(parts[1])
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height


def _issue(field: str, message: str, stage: str = "plan") -> Dict[str, Any]:
    return {"field": field, "message": message, "stage": stage}


def _nonplaceholder_string(
    value: Any, field: str, stage: str = "plan"
) -> Optional[Dict[str, Any]]:
    if not isinstance(value, str) or is_placeholder(value):
        return _issue(field, "must be a non-placeholder string", stage=stage)
    return None


def check_intake(intake: Any) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    if not isinstance(intake, dict):
        return [_issue("intake", "must be an object")]
    issue = _nonplaceholder_string(intake.get("title"), "intake.title")
    if issue is not None:
        issues.append(issue)
    duration = intake.get("duration_seconds")
    if not is_finite_number(duration) or duration <= 0:
        issues.append(
            _issue(
                "intake.duration_seconds",
                "must be a positive finite number (booleans are not numbers)",
            )
        )
    if parse_aspect_ratio(intake.get("aspect_ratio")) is None:
        issues.append(
            _issue('intake.aspect_ratio', 'must be a positive integer ratio like "9:16"')
        )
    if intake.get("backend") not in ALLOWED_BACKENDS:
        issues.append(
            _issue(
                "intake.backend",
                f"must be one of {', '.join(ALLOWED_BACKENDS)}",
            )
        )
    issue = _nonplaceholder_string(intake.get("audio_policy"), "intake.audio_policy")
    if issue is not None:
        issues.append(issue)
    if not isinstance(intake.get("identity_lock"), bool):
        issues.append(_issue("intake.identity_lock", "must be a boolean (true/false)"))
    return issues


def check_story(story: Any) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    if not isinstance(story, dict):
        return [_issue("story", "must be an object")]
    for key in ("event", "danger_or_turn", "ending_change"):
        issue = _nonplaceholder_string(story.get(key), f"story.{key}")
        if issue is not None:
            issues.append(issue)
    return issues


def check_shots(
    shots: Any, intake_duration: Any
) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    if not isinstance(shots, list) or len(shots) == 0:
        return [_issue("shots", "must be a non-empty list")]

    seen_ids: set = set()
    for idx, shot in enumerate(shots):
        prefix = f"shots[{idx}]"
        if not isinstance(shot, dict):
            issues.append(_issue(prefix, "must be an object"))
            continue

        shot_id = shot.get("id")
        if not isinstance(shot_id, str) or is_placeholder(shot_id):
            issues.append(_issue(f"{prefix}.id", "must be a non-placeholder string"))
        elif shot_id in seen_ids:
            issues.append(_issue(f"{prefix}.id", f"duplicate shot id '{shot_id}'"))
        else:
            seen_ids.add(shot_id)

        duration = shot.get("duration_seconds")
        if not is_finite_number(duration) or duration <= 0:
            issues.append(
                _issue(f"{prefix}.duration_seconds", "must be a positive finite number")
            )
        elif duration > 5:
            reason = shot.get("long_take_reason")
            if not isinstance(reason, str) or is_placeholder(reason):
                issues.append(
                    _issue(
                        f"{prefix}.long_take_reason",
                        "shots longer than 5 seconds need a non-placeholder "
                        "long_take_reason",
                    )
                )

        for key in ("shot_size", "action", "camera", "audio", "transition"):
            issue = _nonplaceholder_string(shot.get(key), f"{prefix}.{key}")
            if issue is not None:
                issues.append(issue)

        if idx == 0:
            issue = _nonplaceholder_string(
                shot.get("opening_motion_or_conflict"),
                f"{prefix}.opening_motion_or_conflict",
            )
            if issue is not None:
                issues.append(
                    _issue(
                        f"{prefix}.opening_motion_or_conflict",
                        "the first shot must establish motion or conflict",
                    )
                )

    # Total shot duration must match intake duration_seconds within tolerance.
    if is_finite_number(intake_duration) and intake_duration > 0:
        # Use round-trip decimal strings so binary rounding in the sum or
        # subtraction cannot move a decimal endpoint outside the budget.
        # Allow 309 integer digits, 324 fractional digits and room for carries.
        with localcontext(Context(prec=660)):
            total = Decimal(0)
            for shot in shots:
                if not isinstance(shot, dict) or not is_finite_number(
                    shot.get("duration_seconds")
                ):
                    return issues
                total += Decimal(str(shot["duration_seconds"]))

            target = Decimal(str(intake_duration))
            tolerance = max(DURATION_TOLERANCE_ABS, DURATION_TOLERANCE_REL * target)
            if abs(total - target) > tolerance:
                issues.append(
                    _issue(
                        "shots",
                        f"total shot duration {total.normalize():f}s does not match intake "
                        f"duration_seconds {target.normalize():f}s "
                        f"(tolerance +/-{tolerance.normalize():f}s)",
                    )
                )
    return issues


def check_plan(project: Any) -> List[Dict[str, Any]]:
    """Plan gate: structure, intake, story, shots, and shot-duration budget."""
    issues: List[Dict[str, Any]] = []
    if not isinstance(project, dict):
        return [_issue("root", "project root must be a JSON object")]
    schema_version = project.get("schema_version")
    if (
        not isinstance(schema_version, int)
        or isinstance(schema_version, bool)
        or schema_version != SCHEMA_VERSION
    ):
        issues.append(_issue("schema_version", f"must be the integer {SCHEMA_VERSION}"))
    issues.extend(check_intake(project.get("intake")))
    issues.extend(check_story(project.get("story")))

    intake = project.get("intake")
    intake_duration = (
        intake.get("duration_seconds") if isinstance(intake, dict) else None
    )
    issues.extend(check_shots(project.get("shots"), intake_duration))
    return issues


def check_ai_video_approvals(
    project: Dict[str, Any], issues: List[Dict[str, Any]]
) -> None:
    """Generate-gate additions required for the ai-video backend.

    Every discoverable failure is reported: a missing or non-object
    ``approvals`` block does not skip shot-prompt validation, and a failed
    ``approved`` flag does not suppress a missing ``reference`` diagnostic.
    All issues here belong to the generate stage.
    """
    approvals = project.get("approvals")
    if not isinstance(approvals, dict):
        issues.append(
            _issue(
                "approvals",
                "required for the ai-video backend",
                stage="generate",
            )
        )

    first_frame = approvals.get("first_frame") if isinstance(approvals, dict) else None
    if not isinstance(first_frame, dict):
        issues.append(
            _issue(
                "approvals.first_frame",
                "must be an object with approved and reference",
                stage="generate",
            )
        )
    else:
        if first_frame.get("approved") is not True:
            issues.append(
                _issue(
                    "approvals.first_frame",
                    "approved must be true for the ai-video backend",
                    stage="generate",
                )
            )
        issue = _nonplaceholder_string(
            first_frame.get("reference"),
            "approvals.first_frame.reference",
            stage="generate",
        )
        if issue is not None:
            issues.append(issue)

    intake = project.get("intake")
    if isinstance(intake, dict) and intake.get("identity_lock") is True:
        identity_ref = (
            approvals.get("identity_reference") if isinstance(approvals, dict) else None
        )
        if not isinstance(identity_ref, dict):
            issues.append(
                _issue(
                    "approvals.identity_reference",
                    "must be an object with approved and reference",
                    stage="generate",
                )
            )
        else:
            if identity_ref.get("approved") is not True:
                issues.append(
                    _issue(
                        "approvals.identity_reference",
                        "approved must be true when identity_lock is true",
                        stage="generate",
                    )
                )
            issue = _nonplaceholder_string(
                identity_ref.get("reference"),
                "approvals.identity_reference.reference",
                stage="generate",
            )
            if issue is not None:
                issues.append(issue)

    shots = project.get("shots")
    if isinstance(shots, list):
        for idx, shot in enumerate(shots):
            prefix = f"shots[{idx}]"
            if not isinstance(shot, dict):
                continue
            prompt = shot.get("prompt")
            if not isinstance(prompt, dict):
                issues.append(
                    _issue(
                        f"{prefix}.prompt",
                        "must be an object with text, approved, and locked",
                        stage="generate",
                    )
                )
                continue
            issue = _nonplaceholder_string(
                prompt.get("text"), f"{prefix}.prompt.text", stage="generate"
            )
            if issue is not None:
                issues.append(issue)
            if prompt.get("approved") is not True:
                issues.append(
                    _issue(f"{prefix}.prompt.approved", "must be true", stage="generate")
                )
            if prompt.get("locked") is not True:
                issues.append(
                    _issue(f"{prefix}.prompt.locked", "must be true", stage="generate")
                )


def check_generate(project: Any) -> List[Dict[str, Any]]:
    """Generate gate: everything in plan, plus ai-video approvals and prompts."""
    issues = check_plan(project)
    if not isinstance(project, dict):
        return issues
    intake = project.get("intake")
    backend = intake.get("backend") if isinstance(intake, dict) else None
    if backend == "ai-video":
        check_ai_video_approvals(project, issues)
    # code-video / live-action: backend-specific approvals are experimental in
    # v0.1 and are not enforced; the generic plan gate still applies.
    return issues


def check_delivery_media(
    base_dir: Path, path: Any
) -> Dict[str, Any]:
    """Inspect delivery.path relative to the project file's directory.

    Keep the supplied spelling through inspection so the OS checks every
    component, including directory traversal and trailing separators.
    """
    import os

    media: Dict[str, Any] = {
        "supplied": True,
        "path": str(path) if isinstance(path, str) else None,
        "verified": False,
        "reason": "delivery.path is not a string",
        "exists": False,
        "non_empty": False,
        "moov_before_mdat": False,
        "has_ftyp": False,
        "brand_accepted": False,
        "parse_error": None,
        "boxes": [],
        "ftyp": None,
    }
    if not isinstance(path, str) or not path.strip():
        if not isinstance(path, str):
            media["reason"] = f"delivery.path must be a string, got type {type(path).__name__}"
            return media
        # Empty/whitespace string
        media = {
            "supplied": False,
            "path": None,
            "verified": False,
            "reason": None,
            "exists": False,
            "non_empty": False,
            "moov_before_mdat": False,
            "has_ftyp": False,
            "brand_accepted": False,
            "parse_error": None,
            "boxes": [],
            "ftyp": None,
        }
        return media
    try:
        media = inspect_mp4_file(os.path.join(base_dir, path))
        media["path"] = path
        if not media["exists"]:
            media.pop("resolved", None)
    except (OSError, ValueError, RuntimeError) as exc:
        media["reason"] = f"cannot inspect media file: {exc}"
    return media


def check_deliver(
    project: Any, base_dir: Path
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Deliver gate: generate gate, plus review evidence and delivery media."""
    issues = check_generate(project)
    media: Optional[Dict[str, Any]] = None
    if not isinstance(project, dict):
        return issues, media

    review = project.get("review")
    if not isinstance(review, dict):
        issues.append(_issue("review", "must be an object", stage="deliver"))
    else:
        frames_checked = review.get("frames_checked")
        if (
            not isinstance(frames_checked, int)
            or isinstance(frames_checked, bool)
            or frames_checked <= 0
        ):
            issues.append(
                _issue(
                    "review.frames_checked",
                    "must be a positive integer (booleans are rejected)",
                    stage="deliver",
                )
            )
        if review.get("verdict") != "pass":
            issues.append(
                _issue('review.verdict', 'must be exactly "pass"', stage="deliver")
            )

        defects = review.get("defects")
        if not isinstance(defects, list):
            issues.append(_issue("review.defects", "must be a list", stage="deliver"))
        else:
            for idx, defect in enumerate(defects):
                prefix = f"review.defects[{idx}]"
                if not isinstance(defect, dict):
                    issues.append(_issue(prefix, "must be an object", stage="deliver"))
                    continue
                description = defect.get("description")
                if not isinstance(description, str) or is_placeholder(description):
                    issues.append(
                        _issue(
                            f"{prefix}.description",
                            "must be a non-placeholder string",
                            stage="deliver",
                        )
                    )
                if not isinstance(defect.get("resolved"), bool):
                    issues.append(
                        _issue(
                            f"{prefix}.resolved",
                            "must be a boolean (true/false)",
                            stage="deliver",
                        )
                    )
                elif defect.get("resolved") is False:
                    issues.append(
                        _issue(
                            f"{prefix}.description",
                            "unresolved defect: "
                            + (
                                description
                                if isinstance(description, str) and description.strip()
                                else "defect"
                            ),
                            stage="deliver",
                        )
                    )

    delivery = project.get("delivery")
    if not isinstance(delivery, dict):
        issues.append(_issue("delivery", "must be an object", stage="deliver"))
    else:
        if delivery.get("ready") is not True:
            issues.append(_issue("delivery.ready", "must be true", stage="deliver"))
        fmt = delivery.get("format")
        if not isinstance(fmt, str) or is_placeholder(fmt):
            issues.append(
                _issue("delivery.format", "must be a non-placeholder string", stage="deliver")
            )
        path = delivery.get("path", "")
        if isinstance(path, str) and not path.strip():
            media = {
                "supplied": False,
                "path": None,
                "verified": False,
                "reason": "delivery.path not supplied; media was not verified",
            }
        else:
            media = check_delivery_media(base_dir, path)
            if not media.get("verified"):
                issues.append(
                    _issue(
                        "delivery.path",
                        media.get("reason") or "media could not be verified",
                        stage="deliver",
                    )
                )
    return issues, media
