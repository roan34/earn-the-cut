"""End-to-end CLI tests (standard library only)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(args):
    return subprocess.run(
        [sys.executable, "-m", "earn_the_cut"] + args,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


class InitTests(unittest.TestCase):
    def test_init_creates_template(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "my-video.json"
            result = run(["init", str(target)])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("created", result.stdout)
            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], 1)
            self.assertIn("intake", data)
            self.assertIn("shots", data)

    def test_init_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "my-video.json"
            target.write_text("{}", encoding="utf-8")
            result = run(["init", str(target)])
            self.assertEqual(result.returncode, 1)
            self.assertIn("already exists", result.stderr)

    def test_abbreviated_options_rejected_without_changing_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            original = b'{"title": "keep me"}'
            target.write_bytes(original)
            for args in (
                ["--he"],
                ["init", str(target), "--f"],
                ["init", str(target), "--fo"],
                ["init", str(target), "--for"],
                ["init", str(target), "--forc"],
                ["check", str(target), "--sta", "plan"],
                ["check", str(target), "--js"],
            ):
                with self.subTest(args=args):
                    result = run(args)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(target.read_bytes(), original)

    def test_init_force_overwrites(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "my-video.json"
            target.write_text("{}", encoding="utf-8")
            result = run(["init", str(target), "--force"])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("overwrote", result.stdout)
            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], 1)


class CheckTests(unittest.TestCase):
    def test_valid_example_passes_plan(self):
        result = run(
            ["check", "examples/lighthouse-keeper/plan.json", "--stage", "plan"]
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("result: PASS — 0 issue(s)", result.stdout)

    def test_valid_example_passes_generate(self):
        result = run(
            ["check", "examples/lighthouse-keeper/plan.json", "--stage", "generate"]
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("result: PASS — 0 issue(s)", result.stdout)

    def test_moving_wallpaper_fails_with_multiple_issues(self):
        result = run(
            ["check", "examples/moving-wallpaper/plan.json", "--stage", "plan"]
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("result: FAIL —", result.stdout)
        self.assertGreater(result.stdout.count("["), 5)  # many listed issues

    def test_json_output_shape_pass(self):
        result = run(
            [
                "check",
                "examples/lighthouse-keeper/plan.json",
                "--stage",
                "generate",
                "--json",
            ]
        )
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertEqual(data["gate"], "generate")
        self.assertTrue(data["passed"])
        self.assertEqual(data["issue_count"], 0)
        self.assertEqual(data["issues"], [])
        self.assertEqual(data["schema_version"], 1)

    def test_json_output_shape_fail(self):
        result = run(
            ["check", "examples/moving-wallpaper/plan.json", "--stage", "plan", "--json"]
        )
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stdout)
        self.assertFalse(data["passed"])
        self.assertGreater(data["issue_count"], 0)
        for issue in data["issues"]:
            self.assertIn("field", issue)
            self.assertIn("message", issue)
            self.assertIn("stage", issue)

    def test_missing_project_file(self):
        result = run(["check", "no-such-file.json"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("not found", result.stderr)

    def test_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "bad.json"
            target.write_text("{ not valid json", encoding="utf-8")
            result = run(["check", str(target)])
            self.assertEqual(result.returncode, 2)
            self.assertIn("invalid JSON", result.stderr)

    def test_invalid_stage_is_usage_error(self):
        result = run(["check", "examples/lighthouse-keeper/plan.json", "--stage", "weird"])
        self.assertEqual(result.returncode, 2)

    def test_no_command_is_usage_error(self):
        result = run([])
        self.assertEqual(result.returncode, 2)

    def test_deliver_missing_media_fails(self):
        project = {
            "schema_version": 1,
            "intake": {
                "title": "Missing media check",
                "duration_seconds": 10,
                "aspect_ratio": "9:16",
                "backend": "ai-video",
                "audio_policy": "ambient",
                "identity_lock": True,
            },
            "story": {
                "event": "something happens",
                "danger_or_turn": "a problem appears",
                "ending_change": "it is resolved",
            },
            "shots": [
                {
                    "id": "S01",
                    "duration_seconds": 10.0,
                    "shot_size": "wide",
                    "action": "something happens",
                    "camera": "static",
                    "audio": "ambient",
                    "transition": "cut",
                    "opening_motion_or_conflict": "opens with motion",
                    "long_take_reason": "single continuous take",
                    "prompt": {"text": "prompt text", "approved": True, "locked": True},
                }
            ],
            "approvals": {
                "first_frame": {"approved": True, "reference": "assets/ff.png"},
                "identity_reference": {"approved": True, "reference": "assets/id.png"},
            },
            "review": {"frames_checked": 5, "verdict": "pass", "defects": []},
            "delivery": {"ready": True, "format": "mp4", "path": "does-not-exist.mp4"},
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "project.json"
            target.write_text(json.dumps(project, indent=2), encoding="utf-8")
            result = run(["check", str(target), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertFalse(data["media"]["exists"])


if __name__ == "__main__":
    unittest.main()
