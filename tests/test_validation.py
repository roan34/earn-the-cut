"""Unit tests for the validation rules (standard library only)."""

import copy
import json
import math
import struct
import unittest
from pathlib import Path

from earn_the_cut.validate import (
    check_deliver,
    check_generate,
    check_plan,
)
from earn_the_cut.mp4 import inspect_mp4_bytes

ROOT = Path(__file__).resolve().parents[1]


def load(filename):
    with open(ROOT / filename, encoding="utf-8") as handle:
        return json.load(handle)


def ftyp_box(major=b"isom"):
    """Well-formed ftyp: size, type, major brand (4), minor version (4)."""
    body = major + struct.pack(">I", 0)
    return struct.pack(">I", 8 + len(body)) + b"ftyp" + body


LIGHTHOUSE = load("examples/lighthouse-keeper/plan.json")
MOVING_WALLPAPER = load("examples/moving-wallpaper/plan.json")


class ExampleTests(unittest.TestCase):
    def test_valid_example_passes_plan_and_generate(self):
        self.assertEqual(check_plan(LIGHTHOUSE), [])
        self.assertEqual(check_generate(LIGHTHOUSE), [])

    def test_moving_wallpaper_fails_plan_with_multiple_issues(self):
        issues = check_plan(MOVING_WALLPAPER)
        self.assertGreaterEqual(len(issues), 8)
        fields = {issue["field"] for issue in issues}
        self.assertIn("intake.title", fields)
        self.assertIn("story.event", fields)
        self.assertIn("shots[0].opening_motion_or_conflict", fields)
        self.assertIn("shots[1].id", fields)  # duplicate id
        self.assertIn("shots", fields)  # duration mismatch
        stages = {issue["stage"] for issue in issues}
        self.assertEqual(stages, {"plan"})
        for issue in issues:
            self.assertIn("field", issue)
            self.assertIn("message", issue)
            self.assertIn("stage", issue)

    def test_template_fails_plan_and_generate(self):
        # Untouched scaffolding carries placeholder creative evidence and
        # unapproved locks: it must not grant clearance.
        template = load("templates/video-project.json")
        self.assertNotEqual(check_plan(template), [])
        self.assertNotEqual(check_generate(template), [])


class PlaceholderTests(unittest.TestCase):
    def test_placeholder_and_empty_values(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["title"] = "TODO"
        project["intake"]["audio_policy"] = "   "
        project["story"]["event"] = "tbd"
        project["story"]["danger_or_turn"] = ""
        project["shots"][0]["action"] = "XXX"
        project["shots"][0]["camera"] = "…"
        issues = check_plan(project)
        fields = {issue["field"] for issue in issues}
        self.assertIn("intake.title", fields)
        self.assertIn("intake.audio_policy", fields)
        self.assertIn("story.event", fields)
        self.assertIn("story.danger_or_turn", fields)
        self.assertIn("shots[0].action", fields)
        self.assertIn("shots[0].camera", fields)

    def test_real_text_containing_todo_is_not_flagged(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["title"] = "Today's todo: fix the lamp"
        issues = check_plan(project)
        self.assertNotIn(
            "intake.title", {issue["field"] for issue in issues}
        )

    def test_tbd_add_scene_placeholder_fails(self):
        # "[TBD] add scene" is a placeholder (bracketed TBD prefix).
        project = copy.deepcopy(LIGHTHOUSE)
        project["story"]["event"] = "[TBD] add scene"
        issues = check_plan(project)
        self.assertIn("story.event", {i["field"] for i in issues})

    def test_legit_todo_sentence_accepted(self):
        # Legitimate prose mentioning todo remains accepted.
        project = copy.deepcopy(LIGHTHOUSE)
        project["story"]["event"] = "The todo list on the desk is ignored; the event is the storm"
        self.assertEqual(check_plan(project), [])


class DurationTests(unittest.TestCase):
    def test_duration_mismatch_fails(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["duration_seconds"] = 6.0  # total 11.5 vs 10
        issues = check_plan(project)
        self.assertIn("shots", {issue["field"] for issue in issues})

    def test_within_tolerance_passes(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["duration_seconds"] = 2.6  # total 10.1, tol 0.5
        self.assertEqual(check_plan(project), [])

    def test_relative_tolerance(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["duration_seconds"] = 100
        project["shots"] = [
            {**shot, "duration_seconds": 25.0, "long_take_reason": "a continuous long take"}
            for shot in project["shots"]
        ]  # total 100.0, tol max(0.5, 2.0) = 2.0
        self.assertEqual(check_plan(project), [])

    def test_nonfinite_durations_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                project = copy.deepcopy(LIGHTHOUSE)
                project["intake"]["duration_seconds"] = value
                project["shots"][0]["duration_seconds"] = value
                fields = {issue["field"] for issue in check_plan(project)}
                self.assertIn("intake.duration_seconds", fields)
                self.assertIn("shots[0].duration_seconds", fields)

    def test_boolean_duration_rejected(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["duration_seconds"] = True
        issues = check_plan(project)
        self.assertIn("intake.duration_seconds", {issue["field"] for issue in issues})

    def test_shot_duration_boolean_rejected(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["duration_seconds"] = False
        issues = check_plan(project)
        self.assertIn("shots[0].duration_seconds", {issue["field"] for issue in issues})


class ShotIDTests(unittest.TestCase):
    def test_duplicate_shot_ids_fail(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][1]["id"] = "S01"
        issues = check_plan(project)
        self.assertIn("shots[1].id", {issue["field"] for issue in issues})

    def test_placeholder_shot_id_fails(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["id"] = "TBD"
        issues = check_plan(project)
        self.assertIn("shots[0].id", {issue["field"] for issue in issues})


class LongTakeTests(unittest.TestCase):
    def test_reason_required_strictly_above_five_seconds(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"] = project["shots"][:1]
        project["intake"]["duration_seconds"] = 5
        shot = project["shots"][0]
        shot.pop("long_take_reason", None)
        shot["duration_seconds"] = 5.0
        self.assertEqual(check_plan(project), [])
        shot["duration_seconds"] = math.nextafter(5, math.inf)
        self.assertEqual([i["field"] for i in check_plan(project)], ["shots[0].long_take_reason"])

    def test_long_shot_without_reason_fails(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["duration_seconds"] = 6.0
        project["intake"]["duration_seconds"] = 6
        project["shots"] = project["shots"][:1]
        issues = check_plan(project)
        self.assertIn("shots[0].long_take_reason", {issue["field"] for issue in issues})

    def test_long_shot_with_reason_passes(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["duration_seconds"] = 6.0
        project["shots"][0]["long_take_reason"] = "continuous take through the storm"
        project["intake"]["duration_seconds"] = 6
        project["shots"] = project["shots"][:1]
        self.assertEqual(check_plan(project), [])

    def test_under_five_seconds_needs_no_reason(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["duration_seconds"] = 5.0
        project["shots"][0]["long_take_reason"] = ""
        project["intake"]["duration_seconds"] = 5
        project["shots"] = project["shots"][:1]
        self.assertEqual(check_plan(project), [])


class OpeningShotTests(unittest.TestCase):
    def test_first_shot_opening_required(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["opening_motion_or_conflict"] = ""
        issues = check_plan(project)
        self.assertIn("shots[0].opening_motion_or_conflict", {issue["field"] for issue in issues})

    def test_first_shot_opening_missing_key_fails(self):
        project = copy.deepcopy(LIGHTHOUSE)
        del project["shots"][0]["opening_motion_or_conflict"]
        issues = check_plan(project)
        self.assertIn("shots[0].opening_motion_or_conflict", {issue["field"] for issue in issues})

    def test_non_first_shots_do_not_require_opening(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][1].pop("opening_motion_or_conflict")
        issues = check_plan(project)
        self.assertNotIn(
            "shots[1].opening_motion_or_conflict",
            {issue["field"] for issue in issues},
        )


class GenerateTests(unittest.TestCase):
    def test_first_frame_approval_required(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["approvals"]["first_frame"]["approved"] = False
        issues = check_generate(project)
        self.assertIn("approvals.first_frame", {issue["field"] for issue in issues})

    def test_first_frame_reference_required(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["approvals"]["first_frame"]["reference"] = ""
        issues = check_generate(project)
        self.assertIn("approvals.first_frame.reference", {issue["field"] for issue in issues})

    def test_identity_reference_required_when_locked(self):
        project = copy.deepcopy(LIGHTHOUSE)
        del project["approvals"]["identity_reference"]
        issues = check_generate(project)
        self.assertTrue(any("identity_reference" in issue["field"] for issue in issues))

    def test_identity_not_required_when_unlocked(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["identity_lock"] = False
        del project["approvals"]["identity_reference"]
        issues = check_generate(project)
        self.assertFalse(any("identity_reference" in issue["field"] for issue in issues))

    def test_prompt_approval_and_locking(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["shots"][0]["prompt"]["approved"] = False
        project["shots"][1]["prompt"]["locked"] = False
        project["shots"][2]["prompt"]["text"] = "TBD"
        del project["shots"][3]["prompt"]
        issues = check_generate(project)
        fields = {issue["field"] for issue in issues}
        self.assertIn("shots[0].prompt.approved", fields)
        self.assertIn("shots[1].prompt.locked", fields)
        self.assertIn("shots[2].prompt.text", fields)
        self.assertIn("shots[3].prompt", fields)

    def test_code_video_does_not_enforce_prompt_approvals(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["backend"] = "code-video"
        for shot in project["shots"]:
            del shot["prompt"]
        del project["approvals"]
        issues = check_generate(project)
        self.assertFalse(any("prompt" in issue["field"] for issue in issues))


class DeliverTests(unittest.TestCase):
    def base_deliver_project(self):
        return copy.deepcopy(LIGHTHOUSE)

    def test_frames_checked_validations(self):
        project = self.base_deliver_project()
        project["review"]["frames_checked"] = 0
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("review.frames_checked", {issue["field"] for issue in issues})

        project = self.base_deliver_project()
        project["review"]["frames_checked"] = True
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("review.frames_checked", {issue["field"] for issue in issues})

        project = self.base_deliver_project()
        project["review"]["frames_checked"] = "12"
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("review.frames_checked", {issue["field"] for issue in issues})

        project = self.base_deliver_project()
        project["review"]["frames_checked"] = 12
        issues, _ = check_deliver(project, ROOT)
        self.assertNotIn("review.frames_checked", {issue["field"] for issue in issues})

    def test_verdict_must_be_pass(self):
        project = self.base_deliver_project()
        project["review"]["verdict"] = "PASS"
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("review.verdict", {issue["field"] for issue in issues})

        project = self.base_deliver_project()
        project["review"]["verdict"] = "pass"
        issues, _ = check_deliver(project, ROOT)
        self.assertNotIn("review.verdict", {issue["field"] for issue in issues})

    def test_defects(self):
        project = self.base_deliver_project()
        project["review"]["defects"] = [{"description": "flicker", "resolved": False}]
        issues, _ = check_deliver(project, ROOT)
        self.assertTrue(any("unresolved defect" in issue["message"] for issue in issues))

        project = self.base_deliver_project()
        project["review"]["defects"] = [{"description": "flicker", "resolved": True}]
        issues, _ = check_deliver(project, ROOT)
        self.assertFalse(any("unresolved defect" in issue["message"] for issue in issues))

        project = self.base_deliver_project()
        project["review"]["defects"] = [{"description": "flicker"}]
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("review.defects[0].resolved", {issue["field"] for issue in issues})

        project = self.base_deliver_project()
        project["review"]["defects"] = [{"resolved": True}]
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("review.defects[0].description", {issue["field"] for issue in issues})

    def test_delivery_declaration(self):
        project = self.base_deliver_project()
        project["delivery"]["ready"] = False
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("delivery.ready", {issue["field"] for issue in issues})

        project = self.base_deliver_project()
        project["delivery"]["format"] = ""
        issues, _ = check_deliver(project, ROOT)
        self.assertIn("delivery.format", {issue["field"] for issue in issues})

    def test_deliver_omitted_or_blank_path_does_not_claim_media(self):
        for fields in ({}, {"path": ""}, {"path": "  "}):
            with self.subTest(fields=fields):
                project = self.base_deliver_project()
                project["delivery"].pop("path", None)
                project["delivery"].update(fields)
                issues, media = check_deliver(project, ROOT)
                self.assertEqual(issues, [])
                self.assertFalse(media["supplied"])
                self.assertFalse(media["verified"])
                self.assertIn("not supplied", media["reason"])

    def test_deliver_null_path_is_supplied_and_invalid(self):
        project = self.base_deliver_project()
        project["delivery"]["path"] = None
        issues, media = check_deliver(project, ROOT)
        self.assertEqual([issue["field"] for issue in issues], ["delivery.path"])
        self.assertTrue(media["supplied"])
        self.assertFalse(media["verified"])
        self.assertIn("must be a string", media["reason"])


class MP4BytesTests(unittest.TestCase):
    def test_moov_before_mdat_verifies(self):
        data = ftyp_box() + b"\x00\x00\x00\x08moov" + b"\x00\x00\x00\x08mdat"
        result = inspect_mp4_bytes(data)
        self.assertIsNone(result["parse_error"])
        self.assertTrue(result["moov_before_mdat"])
        self.assertTrue(result["verified"])

    def test_mdat_before_moov_fails(self):
        data = ftyp_box() + b"\x00\x00\x00\x08mdat" + b"\x00\x00\x00\x08moov"
        result = inspect_mp4_bytes(data)
        self.assertFalse(result["verified"])
        self.assertIn("before moov", result["parse_error"])

    def test_missing_moov_fails(self):
        data = ftyp_box() + b"\x00\x00\x00\x08mdat"
        result = inspect_mp4_bytes(data)
        self.assertFalse(result["verified"])
        self.assertEqual(result["parse_error"], "no moov box found")

    def test_missing_mdat_fails(self):
        data = ftyp_box() + b"\x00\x00\x00\x08moov"
        result = inspect_mp4_bytes(data)
        self.assertFalse(result["verified"])
        self.assertEqual(result["parse_error"], "no mdat box found")

    def test_truncated_header_is_unparseable(self):
        result = inspect_mp4_bytes(b"\x00\x00\x00\x05moo")
        self.assertFalse(result["verified"])
        self.assertIsNotNone(result["parse_error"])
        self.assertIn("truncated", result["parse_error"])

    def test_empty_file_is_unparseable(self):
        result = inspect_mp4_bytes(b"")
        self.assertFalse(result["verified"])
        self.assertEqual(result["parse_error"], "file is empty")

    def test_non_mp4_text_fails(self):
        result = inspect_mp4_bytes(b"this is not an mp4 file")
        self.assertFalse(result["verified"])

    def test_largesize_box_parses(self):
        body = b"\x00" * 20
        data = (
            ftyp_box()
            + b"\x00\x00\x00\x01moov"
            + (16 + len(body)).to_bytes(8, "big")
            + body
            + b"\x00\x00\x00\x08mdat"
        )
        result = inspect_mp4_bytes(data)
        self.assertIsNone(result["parse_error"])
        self.assertTrue(result["verified"])

    def test_size_zero_box_extends_to_eof(self):
        data = (
            ftyp_box()
            + b"\x00\x00\x00\x08mdat"
            + b"\x00\x00\x00\x14moov"
            + b"\x00\x00\x00\x00mdat"
            + b"trailing bytes"
        )
        result = inspect_mp4_bytes(data)
        self.assertFalse(result["verified"])  # mdat before moov


if __name__ == "__main__":
    unittest.main()
