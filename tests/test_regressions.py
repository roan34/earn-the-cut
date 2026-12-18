"""Regression tests for the independent final review findings.

Covers: untouched template must not pass, placeholder variants, boolean
schema_version, actual stage labels (generate/deliver) on issues, continued
independent validation (missing approvals + bad prompts; false approval +
missing reference), malformed-input handling without tracebacks, and the
relative-duration tolerance boundary.
"""

import copy
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(filename):
    with open(ROOT / filename, encoding="utf-8") as handle:
        return json.load(handle)


LIGHTHOUSE = load("examples/lighthouse-keeper/plan.json")
TEMPLATE = load("templates/video-project.json")


def run(args):
    return subprocess.run(
        [sys.executable, "-m", "earn_the_cut"] + args,
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
    )


class TemplateTests(unittest.TestCase):
    def test_untouched_template_fails_plan_and_generate(self):
        # Scaffolding carries placeholder creative evidence and unapproved
        # locks: it must not grant clearance at plan (creative placeholders)
        # or at generate (unapproved approvals/prompts).
        for stage in ("plan", "generate"):
            result = run(["check", "templates/video-project.json", "--stage", stage])
            self.assertEqual(result.returncode, 1, f"{stage}: {result.stdout}")
            self.assertIn(f"result: FAIL", result.stdout)

    def test_init_created_template_fails_generate(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "new-video.json"
            result = run(["init", str(target)])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("created", result.stdout)
            result = run(["check", str(target), "--stage", "generate"])
            self.assertEqual(result.returncode, 1)


class PlaceholderVariantTests(unittest.TestCase):
    VARIANTS = [
        "TODO - add conflict",
        "TODO add scene",
        "[TBD]",
        "TBD.",
        "TBD : later",
        "TODO",
        "tbd",
        "Placeholder",
        "XXX",
    ]

    def test_variants_fail_on_creative_fields(self):
        for variant in self.VARIANTS:
            with self.subTest(variant=variant):
                project = copy.deepcopy(LIGHTHOUSE)
                project["story"]["event"] = variant
                from earn_the_cut.validate import check_plan
                issues = check_plan(project)
                self.assertTrue(
                    any(i["field"] == "story.event" for i in issues),
                    f"{variant!r} was not flagged",
                )

    def test_genuine_todo_sentence_not_absurdly_rejected(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["title"] = "Today's todo: fix the lamp"
        from earn_the_cut.validate import check_plan
        self.assertEqual(
            check_plan(project),
            [],
            "a real sentence mentioning a to-do list should pass",
        )


class SchemaVersionTests(unittest.TestCase):
    def test_boolean_schema_version_fails(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["schema_version"] = True
        from earn_the_cut.validate import check_plan
        issues = check_plan(project)
        self.assertTrue(
            any(i["field"] == "schema_version" for i in issues),
            "boolean schema_version must fail",
        )

    def test_string_schema_version_fails(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["schema_version"] = "1"
        from earn_the_cut.validate import check_plan
        issues = check_plan(project)
        self.assertTrue(
            any(i["field"] == "schema_version" for i in issues),
            "string schema_version must fail",
        )

    def test_integer_schema_version_passes(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["schema_version"] = 1
        from earn_the_cut.validate import check_plan
        self.assertEqual(check_plan(project), [])


class StageLabelTests(unittest.TestCase):
    def test_missing_approvals_plus_bad_prompts_are_generate(self):
        project = copy.deepcopy(LIGHTHOUSE)
        del project["approvals"]
        project["shots"][0]["prompt"]["approved"] = False
        project["shots"][0]["prompt"]["text"] = "TBD"
        from earn_the_cut.validate import check_generate
        issues = check_generate(project)
        fields = {i["field"] for i in issues}
        self.assertIn("approvals", fields)
        self.assertIn("shots[0].prompt.approved", fields)
        self.assertIn("shots[0].prompt.text", fields)
        for i in issues:
            self.assertEqual(i["stage"], "generate", i)

    def test_false_approval_plus_missing_reference_both_reported(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["approvals"]["first_frame"]["approved"] = False
        project["approvals"]["first_frame"]["reference"] = ""
        from earn_the_cut.validate import check_generate
        issues = check_generate(project)
        fields = {i["field"] for i in issues}
        self.assertIn("approvals.first_frame", fields)
        self.assertIn("approvals.first_frame.reference", fields)
        for i in issues:
            self.assertEqual(i["stage"], "generate", i)

    def test_deliver_media_issue_labeled_deliver(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "does-not-exist.mp4"
        from earn_the_cut.validate import check_deliver
        issues, _ = check_deliver(project, ROOT)
        media_issues = [i for i in issues if "delivery.path" in i["field"]]
        self.assertTrue(media_issues, "delivery.path media issue missing")
        for i in media_issues:
            self.assertEqual(i["stage"], "deliver", i)


class DurationBoundaryTests(unittest.TestCase):
    def project(self, target, durations):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["duration_seconds"] = target
        project["shots"] = [
            {
                **LIGHTHOUSE["shots"][0],
                "id": f"S{i}",
                "duration_seconds": duration,
                "long_take_reason": "Keep the beacon in view throughout the pan",
            }
            for i, duration in enumerate(durations)
        ]
        return project

    def boundaries(self):
        # One representable float beyond each endpoint must already fail.
        for target, low, high in (
            (30, 29.4, 30.6),
            (10, 9.5, 10.5),
            (25, 24.5, 25.5),
            (1e300, 9.8e299, 1.02e300),
            (0.001, None, 0.501),
        ):
            if low is not None:
                yield target, low, True
                yield target, math.nextafter(low, -math.inf), False
            yield target, high, True
            yield target, math.nextafter(high, math.inf), False

    def test_plan_boundaries(self):
        from earn_the_cut.validate import check_plan

        for target, total, passed in self.boundaries():
            with self.subTest(target=target, total=total):
                issues = check_plan(self.project(target, [total]))
                self.assertEqual([i["field"] for i in issues], [] if passed else ["shots"])

    def test_cli_boundaries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "plan.json"
            for target, total, passed in self.boundaries():
                with self.subTest(target=target, total=total):
                    path.write_text(json.dumps(self.project(target, [total])), encoding="utf-8")
                    result = run(["check", str(path), "--stage", "plan", "--json"])
                    self.assertEqual(result.returncode, 0 if passed else 1, result.stdout)
                    data = json.loads(result.stdout)
                    self.assertEqual(data["passed"], passed)
                    fields = [issue["field"] for issue in data["issues"]]
                    self.assertEqual(fields, [] if passed else ["shots"])

    def test_repeated_fractional_shots_at_endpoints(self):
        from earn_the_cut.validate import check_plan

        for count in (294, 306):
            with self.subTest(count=count):
                self.assertEqual(check_plan(self.project(30, [0.1] * count)), [])

    def test_sum_above_float_range(self):
        from earn_the_cut.validate import check_plan

        self.assertEqual(check_plan(self.project(1.79e308, [9e307, 9e307])), [])
        issues = check_plan(self.project(1.79e308, [1e308, 1e308]))
        self.assertEqual([issue["field"] for issue in issues], ["shots"])


class RelativeToleranceTests(unittest.TestCase):
    def test_relative_tolerance_non_exact_detects_broken_2percent(self):
        # intake 100s, shots total 97s: diff 3s > tol 2s -> must fail.
        # An exact 100s total would pass regardless of a broken 2% calc.
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["duration_seconds"] = 100
        project["shots"] = [
            {**shot, "duration_seconds": 24.25, "long_take_reason": "a continuous long take"}
            for shot in project["shots"]
        ]  # total 97.0
        from earn_the_cut.validate import check_plan
        issues = check_plan(project)
        self.assertTrue(
            any(i["field"] == "shots" for i in issues),
            f"relative tolerance boundary not detected: {issues}",
        )

    def test_relative_tolerance_99s_within_2percent_passes(self):
        # intake 100s, shots total 99s: diff 1s <= tol 2s -> must pass.
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["duration_seconds"] = 100
        project["shots"] = [
            {**shot, "duration_seconds": 24.75, "long_take_reason": "a continuous long take"}
            for shot in project["shots"]
        ]  # total 99.0
        from earn_the_cut.validate import check_plan
        self.assertEqual(check_plan(project), [])


class MalformedInputTests(unittest.TestCase):
    def test_invalid_utf8_project_exit_2_no_traceback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "bad.json"
            target.write_bytes(b"{\xff\xfe invalid utf-8")
            result = run(["check", str(target)])
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)

    def test_invalid_json_exit_2(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "bad.json"
            target.write_text("{ not valid json", encoding="utf-8")
            result = run(["check", str(target), "--json"])
            self.assertEqual(result.returncode, 2)
            # With --json, error goes to stdout as structured JSON.
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertTrue(any("invalid JSON" in i["message"] for i in data["issues"]))
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)

    def test_invalid_json_exit_2_no_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "bad.json"
            target.write_text("{ not valid json", encoding="utf-8")
            result = run(["check", str(target)])
            self.assertEqual(result.returncode, 2)
            self.assertIn("invalid JSON", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_missing_project_exit_2(self):
        result = run(["check", "no-such-file.json"])
        self.assertEqual(result.returncode, 2)

    def test_huge_integer_duration_no_overflow(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["intake"]["duration_seconds"] = 10 ** 400
        from earn_the_cut.validate import check_plan
        issues = check_plan(project)
        # Must be a gate failure (duration mismatch), not an OverflowError traceback.
        self.assertTrue(
            any("duration" in i["field"].lower() for i in issues),
            f"huge duration did not fail cleanly: {issues}",
        )

    def test_embedded_nul_media_path_no_traceback(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "does-not-exist\x00.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)

    def test_symlink_loop_media_no_traceback(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "loop.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            # Create a symlink loop: loop.mp4 -> itself
            (Path(tmpdir) / "loop.mp4").symlink_to("loop.mp4")
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)

    def test_init_nonexistent_parent_exit_2(self):
        # Use a temp missing child path instead of hard-coded absolute path.
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "nonexistent" / "video-project.json"
            result = run(["init", str(target)])
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)

    def test_json_output_on_media_failure(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "missing.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertFalse(data["media"]["exists"])

    def test_init_long_filename_exit_2(self):
        # 300-char filename should fail cleanly with exit 2.
        long_name = "x" * 300 + ".json"
        result = run(["init", long_name])
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)

    def test_check_long_filename_exit_2(self):
        long_name = "x" * 300 + ".json"
        result = run(["check", long_name])
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)

    def test_huge_integer_json_no_overflow(self):
        # JSON file containing a 5000-digit integer should not cause OverflowError.
        # Accept either clean input error (exit 2) or structured gate failure (exit 1).
        project_json = (
            '{"schema_version":1,"intake":{"title":"x","duration_seconds":'
            + "1" + "0" * 5000
            + ',"aspect_ratio":"9:16","backend":"ai-video","audio_policy":"ambient","identity_lock":true},"story":{"event":"e","danger_or_turn":"d","ending_change":"c"},"shots":[{"id":"S01","duration_seconds":10.0,"shot_size":"wide","action":"a","camera":"c","audio":"a","transition":"cut","opening_motion_or_conflict":"o","long_take_reason":"r","prompt":{"text":"p","approved":true,"locked":true}}],"approvals":{"first_frame":{"approved":true,"reference":"a"},"identity_reference":{"approved":true,"reference":"b"}},"review":{"frames_checked":5,"verdict":"pass","defects":[]},"delivery":{"ready":true,"format":"mp4","path":""}}'
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(project_json, encoding="utf-8")
            result = run(["check", str(target), "--stage", "plan", "--json"])
            self.assertIn(result.returncode, (1, 2))
            if result.returncode == 1:
                data = json.loads(result.stdout)
                self.assertFalse(data["passed"])
            else:
                data = json.loads(result.stdout)
                self.assertFalse(data["passed"])
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)

    def test_surrogate_in_delivery_path_json(self):
        # JSON file containing \\ud800 escape in delivery.path -> parsed as a
        # lone surrogate string; path resolution must fail cleanly, not traceback.
        project_json = (
            '{"schema_version":1,"intake":{"title":"x","duration_seconds":10,"aspect_ratio":"9:16","backend":"ai-video","audio_policy":"ambient","identity_lock":true},"story":{"event":"e","danger_or_turn":"d","ending_change":"c"},"shots":[{"id":"S01","duration_seconds":10.0,"shot_size":"wide","action":"a","camera":"c","audio":"a","transition":"cut","opening_motion_or_conflict":"o","long_take_reason":"r","prompt":{"text":"p","approved":true,"locked":true}}],"approvals":{"first_frame":{"approved":true,"reference":"a"},"identity_reference":{"approved":true,"reference":"b"}},"review":{"frames_checked":5,"verdict":"pass","defects":[]},"delivery":{"ready":true,"format":"mp4","path":"test_\\ud800.mp4"}}'
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(project_json, encoding="utf-8")
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)

    def _valid_mp4_bytes(self):
        import struct

        def box(btype, body=b""):
            return struct.pack(">I", 8 + len(body)) + btype + body

        return box(b"ftyp", b"isom" + struct.pack(">I", 0)) + box(b"moov", b"") + box(b"mdat", b"")

    def test_delivery_absent_dotdot_fails(self):
        # absent/../f.mp4 must fail: "absent" does not exist as a directory.
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "absent/../f.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["exists"])

    def test_delivery_trailing_slash_fails(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "f.mp4/"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])

    def test_delivery_file_dotdot_fails(self):
        # f.mp4/../f.mp4 must fail: f.mp4 is a file, cannot traverse ".." from it.
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "f.mp4/../f.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])

    def test_delivery_direct_path_passes(self):
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "f.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])

    def test_delivery_subdir_parent_traversal_passes(self):
        # ../f.mp4 from a subdirectory passes: parent directory is real.
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "../f.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "sub" / "project.json"
            target.parent.mkdir(parents=True)
            target.write_text(json.dumps(project), encoding="utf-8")
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])

    def test_delivery_existing_dir_dotdot_passes(self):
        # existing-dir/../f.mp4 passes: existing-dir is a real directory.
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "existing-dir/../f.mp4"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            (Path(tmpdir) / "existing-dir").mkdir()
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])

    def test_delivery_dot_segment_fails(self):
        # f.mp4/. must fail: "." segment means directory traversal, not a file.
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "f.mp4/."
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["exists"])

    def test_delivery_double_dot_segment_fails(self):
        # f.mp4//./. must fail: pathlib would strip and normalize to f.mp4.
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = "f.mp4//./."
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            fmp4 = Path(tmpdir) / "f.mp4"
            fmp4.write_bytes(self._valid_mp4_bytes())
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["exists"])

    def test_delivery_non_string_path_media_record(self):
        # Non-string delivery.path: media record has supplied=True with type reason.
        from earn_the_cut.validate import check_deliver
        project = copy.deepcopy(LIGHTHOUSE)
        project["delivery"]["path"] = 12345
        issues, media = check_deliver(project, ROOT)
        self.assertTrue(media["supplied"])
        self.assertIsNone(media["path"])
        self.assertFalse(media["verified"])
        self.assertIn("type", media["reason"].lower())
        self.assertIn("delivery.path", {i["field"] for i in issues})

    def test_invalid_init_and_check_leave_file_unchanged(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "existing.json"
            original = b'{"keep":true}'
            target.write_bytes(original)
            for name in ("existing.json/", "existing.json/.", "existing.json//./.",
                         "absent/../existing.json", "existing.json/../existing.json"):
                path = os.path.join(tmpdir, name)
                for args in (["init", path, "--force"], ["init", path], ["check", path]):
                    with self.subTest(args=args):
                        result = run(args)
                        self.assertEqual(target.read_bytes(), original)
                        self.assertEqual(result.returncode, 2)
                        self.assertEqual(result.stdout, "")
                        self.assertIn(path, result.stderr)
                        self.assertNotIn("Traceback", result.stderr)

    def test_init_new_literal_paths(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "new.json"
            (Path(tmpdir) / "dir").mkdir()
            for name in ("new.json/", "new.json/.", "absent/../new.json"):
                with self.subTest(name=name):
                    result = run(["init", os.path.join(tmpdir, name), "--force"])
                    self.assertFalse(target.exists())
                    self.assertEqual(result.returncode, 2)
            path = os.path.join(tmpdir, "./new.json")
            self.assertEqual(run(["init", path]).returncode, 0)
            path = os.path.join(tmpdir, "dir//./../new.json")
            target.write_bytes(b"keep")
            self.assertEqual(run(["init", path]).returncode, 1)
            self.assertEqual(target.read_bytes(), b"keep")
            self.assertEqual(run(["init", path, "--force"]).returncode, 0)
            self.assertEqual(json.loads(target.read_bytes()), TEMPLATE)

    def test_valid_dot_segments_in_project_and_media(self):
        project = copy.deepcopy(LIGHTHOUSE)
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "existing-dir").mkdir()
            (Path(tmpdir) / "f.mp4").write_bytes(self._valid_mp4_bytes())
            target = os.path.join(tmpdir, "existing-dir//./../project.json")
            for path in ("./f.mp4", "existing-dir//./../f.mp4"):
                with self.subTest(path=path):
                    project["delivery"]["path"] = path
                    Path(target).write_text(json.dumps(project), encoding="utf-8")
                    result = run(["check", target, "--stage", "deliver", "--json"])
                    self.assertEqual(result.returncode, 0, result.stdout)
                    media = json.loads(result.stdout)["media"]
                    self.assertTrue(media["verified"])
                    self.assertEqual(media["path"], path)

    def test_mp4_inspector_literal_strings(self):
        from earn_the_cut.mp4 import inspect_mp4_file

        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "dir").mkdir()
            (Path(tmpdir) / "f.mp4").write_bytes(self._valid_mp4_bytes())
            for name in ("f.mp4/", "f.mp4/.", "absent/../f.mp4", "f.mp4/../f.mp4"):
                with self.subTest(name=name):
                    self.assertFalse(inspect_mp4_file(os.path.join(tmpdir, name))["exists"])
            self.assertTrue(inspect_mp4_file(os.path.join(tmpdir, "dir//./../f.mp4"))["verified"])

    def test_init_sanitizes_exception_text(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch
        from earn_the_cut.cli import cmd_init

        error = StringIO()
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "failed.json")
            with patch("builtins.open", side_effect=OSError("bad \udcff")), redirect_stderr(error):
                self.assertEqual(cmd_init(path, True), 2)
        self.assertIn(b"bad", error.getvalue().encode("utf-8"))

    def test_init_binary_filename_utf8(self):
        # init with raw 0xff byte in filename must not emit invalid UTF-8.
        with tempfile.TemporaryDirectory() as tmpdir:
            target_bytes = os.path.join(os.fsencode(tmpdir), b"bad\xff.json")
            target = Path(os.fsdecode(target_bytes))
            target.write_text("{}", encoding="utf-8")
            result = run(["init", str(target), "--force"])
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)
            result.stderr.encode("utf-8")  # must not raise
            result.stdout.encode("utf-8")  # must not raise
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(target.read_bytes()), TEMPLATE)
            invalid = str(target) + "/."
            for args, expected in (
                (["init", str(target)], 1),
                (["init", invalid, "--force"], 2),
                (["check", invalid], 2),
                (["check", invalid, "--json"], 2),
            ):
                with self.subTest(args=args):
                    result = run(args)
                    self.assertEqual(result.returncode, expected)
                    self.assertNotIn("Traceback", result.stderr)
                    if "--json" in args:
                        self.assertFalse(json.loads(result.stdout)["passed"])

    def test_check_binary_filename_utf8(self):
        # check with raw 0xff byte in filename must not emit invalid UTF-8.
        with tempfile.TemporaryDirectory() as tmpdir:
            target_bytes = os.path.join(os.fsencode(tmpdir), b"bad\xff.json")
            target = Path(os.fsdecode(target_bytes))
            target.write_text("{}", encoding="utf-8")
            result = run(["check", str(target), "--json"])
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)
            result.stderr.encode("utf-8")  # must not raise
            result.stdout.encode("utf-8")  # must not raise
            self.assertIn(result.returncode, (1, 2))

    def test_deeply_nested_json_exit_2_no_traceback(self):
        # 10000 '[' should not cause RecursionError traceback.
        nested = "[" * 10000
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "deep.json"
            target.write_text(nested, encoding="utf-8")
            result = run(["check", str(target), "--json"])
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertTrue(any("invalid JSON" in i["message"] for i in data["issues"]))

    def test_deeply_nested_json_human_exit_2_no_traceback(self):
        nested = "[" * 10000
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "deep.json"
            target.write_text(nested, encoding="utf-8")
            result = run(["check", str(target)])
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn("invalid JSON", result.stderr)

    def test_binary_filename_json_decode_utf8(self):
        # Filename containing raw 0xff byte should not emit invalid UTF-8 or traceback.
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(os.fsdecode(os.path.join(os.fsencode(tmpdir), b"bad\xff.json")))
            target.write_bytes(b"{}")
            result = run(["check", target, "--json"])
            # Key assertions: no traceback, valid UTF-8 stdout.
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)
            # stdout should be valid UTF-8 (decode to str)
            result.stdout.encode("utf-8")  # should not raise
            # Either input error (exit 2) or gate failure (exit 1), but valid JSON on stdout.
            self.assertIn(result.returncode, (1, 2))
            data = json.loads(result.stdout)
            self.assertIn("passed", data)

    def test_duplicate_shot_id_surrogate_human_no_traceback(self):
        # Duplicate shot IDs containing escaped lone surrogate in human output.
        # Write JSON with ensure_ascii=True so \ud800 is a JSON escape (ASCII),
        # not a literal surrogate in the file.
        project = copy.deepcopy(LIGHTHOUSE)
        surrogate_id = "S01\ud800"
        project["shots"][0]["id"] = surrogate_id
        project["shots"][1]["id"] = surrogate_id  # duplicate with surrogate
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project), encoding="utf-8")
            result = run(["check", str(target), "--stage", "plan"])
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("Traceback", result.stdout)
            # stdout should be valid UTF-8
            result.stdout.encode("utf-8")

    def test_missing_project_exit_2_json(self):
        result = run(["check", "no-such-file.json", "--json"])
        self.assertEqual(result.returncode, 2)
        data = json.loads(result.stdout)
        self.assertFalse(data["passed"])
        self.assertTrue(any("not found" in i["message"] for i in data["issues"]))

    def test_invalid_utf8_exit_2_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "bad.json"
            target.write_bytes(b"{\xff\xfe invalid utf-8")
            result = run(["check", str(target), "--json"])
            self.assertEqual(result.returncode, 2)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertTrue(any("cannot read" in i["message"] for i in data["issues"]))

    def test_malformed_json_exit_2_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "bad.json"
            target.write_text("{ not valid json", encoding="utf-8")
            result = run(["check", str(target), "--json"])
            self.assertEqual(result.returncode, 2)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertTrue(any("invalid JSON" in i["message"] for i in data["issues"]))


if __name__ == "__main__":
    unittest.main()
