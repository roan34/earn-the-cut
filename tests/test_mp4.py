"""File-level MP4 box inspection tests (standard library only)."""

import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def box(btype, body=b""):
    return struct.pack(">I", 8 + len(body)) + btype + body


def largesize_box(btype, body):
    return b"\x00\x00\x00\x01" + btype + struct.pack(">Q", 16 + len(body)) + body


def ftyp_box(major=b"isom", compatible=None):
    """Well-formed ftyp body: major brand (4), minor version (4), compatibles."""
    body = major + struct.pack(">I", 0)
    if compatible:
        body += b"".join(compatible)
    return box(b"ftyp", body)


def quicktime_ftyp_box():
    return box(b"ftyp", b"qt  " + struct.pack(">I", 0))


class MP4FileTests(unittest.TestCase):
    def write_project(self, tmpdir, media_name, media_bytes, delivery_ready=True):
        media = Path(tmpdir) / media_name
        media.write_bytes(media_bytes)
        project = {
            "schema_version": 1,
            "intake": {
                "title": "Media fixture check",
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
                    "opening_motion_or_conflict": "it opens with motion",
                    "long_take_reason": "single continuous take",
                    "prompt": {"text": "prompt text", "approved": True, "locked": True},
                }
            ],
            "approvals": {
                "first_frame": {"approved": True, "reference": "assets/ff.png"},
                "identity_reference": {"approved": True, "reference": "assets/id.png"},
            },
            "review": {"frames_checked": 5, "verdict": "pass", "defects": []},
            "delivery": {"ready": delivery_ready, "format": "mp4", "path": media_name},
        }
        project_path = Path(tmpdir) / "project.json"
        project_path.write_text(json.dumps(project, indent=2), encoding="utf-8")
        return project_path

    def run_check(self, args):
        return subprocess.run(
            [sys.executable, "-m", "earn_the_cut"] + args,
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

    def test_moov_before_mdat_passes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box() + box(b"moov", b"") + box(b"mdat", b"")
            project_path = self.write_project(tmpdir, "final.mp4", media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["passed"])
            self.assertTrue(data["media"]["verified"])
            self.assertTrue(data["media"]["moov_before_mdat"])

    def test_mdat_before_moov_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box() + box(b"mdat", b"") + box(b"moov", b"")
            project_path = self.write_project(tmpdir, "final.mp4", media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver"])
            self.assertEqual(result.returncode, 1)
            self.assertIn("before moov", result.stdout)
            self.assertIn("delivery.path", result.stdout)

    def test_missing_media_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # project references a media file that is never created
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
                "delivery": {"ready": True, "format": "mp4", "path": "missing.mp4"},
            }
            project_path = Path(tmpdir) / "project.json"
            project_path.write_text(json.dumps(project, indent=2), encoding="utf-8")
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            self.assertFalse(data["media"]["exists"])
            self.assertIn("does not exist", data["media"]["reason"])

    def test_empty_media_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = self.write_project(tmpdir, "empty.mp4", b"")
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["non_empty"])

    def test_non_mp4_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = self.write_project(tmpdir, "final.mp4", b"this is not an mp4 file")
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertIsNotNone(data["media"]["reason"])

    def test_truncated_box_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = b"\x00\x00\x00\x05moo"
            project_path = self.write_project(tmpdir, "final.mp4", media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertIn("truncated", data["media"]["reason"])

    def test_largesize_passes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box() + largesize_box(b"moov", b"") + box(b"mdat", b"")
            project_path = self.write_project(tmpdir, "final.mp4", media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])

    def test_size_zero_last_box_passes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = (
                ftyp_box()
                + box(b"moov", b"")
                + box(b"mdat", b"")
                + b"\x00\x00\x00\x00free"
                + b"trailing bytes absorbed by size-0 box"
            )
            project_path = self.write_project(tmpdir, "final.mp4", media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])

    def test_missing_mdat_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box() + box(b"moov", b"")
            project_path = self.write_project(tmpdir, "final.mp4", media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])

    def test_deliver_keeps_declarations_separate_from_evidence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box() + box(b"mdat", b"") + box(b"moov", b"")
            project_path = self.write_project(tmpdir, "final.mp4", media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["passed"])
            # declaration says ready, evidence says unverified
            self.assertTrue(any("delivery.path" in issue["field"] for issue in data["issues"]))
            self.assertFalse(data["media"]["moov_before_mdat"])


class MP4BrandTests(unittest.TestCase):
    """Conservative MP4 identification: recognized brand required, QuickTime
    and bogus/missing ftyp rejected."""

    def _deliver(self, tmpdir, media_bytes, name="final.mp4"):
        media = Path(tmpdir) / name
        media.write_bytes(media_bytes)
        project = {
            "schema_version": 1,
            "intake": {
                "title": "Media fixture check",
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
                    "opening_motion_or_conflict": "it opens with motion",
                    "long_take_reason": "single continuous take",
                    "prompt": {"text": "prompt text", "approved": True, "locked": True},
                }
            ],
            "approvals": {
                "first_frame": {"approved": True, "reference": "assets/ff.png"},
                "identity_reference": {"approved": True, "reference": "assets/id.png"},
            },
            "review": {"frames_checked": 5, "verdict": "pass", "defects": []},
            "delivery": {"ready": True, "format": "mp4", "path": name},
        }
        project_path = Path(tmpdir) / "project.json"
        project_path.write_text(json.dumps(project, indent=2), encoding="utf-8")
        return project_path

    def run_check(self, args):
        return subprocess.run(
            [sys.executable, "-m", "earn_the_cut"] + args,
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

    def test_recognized_major_brand_passes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box(b"mp42") + box(b"moov", b"") + box(b"mdat", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])
            self.assertTrue(data["media"]["brand_accepted"])

    def test_recognized_compatible_brand_passes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box(b"isom", [b"mp42"]) + box(b"moov", b"") + box(b"mdat", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])
            self.assertTrue(data["media"]["brand_accepted"])

    def test_missing_ftyp_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = box(b"moov", b"") + box(b"mdat", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["has_ftyp"])
            self.assertIsNotNone(data["media"]["reason"])

    def test_junk_first_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = box(b"JUNK", b"") + ftyp_box() + box(b"moov", b"") + box(b"mdat", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["brand_accepted"])

    def test_quicktime_only_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = quicktime_ftyp_box() + box(b"moov", b"") + box(b"mdat", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["brand_accepted"])

    def test_unrecognized_brand_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = ftyp_box(b"XXXX") + box(b"moov", b"") + box(b"mdat", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["brand_accepted"])

    def test_truncated_ftyp_body_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = box(b"ftyp", b"isom") + box(b"moov", b"") + box(b"mdat", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])

    def test_ftyp_incomplete_compatible_brand_tail_fails(self):
        # ftyp body with 1, 2, or 3 trailing bytes after 8-byte header
        # (not a multiple of 4) must be rejected.
        for tail in (b"x", b"xx", b"xxx"):
            with self.subTest(tail=tail):
                with tempfile.TemporaryDirectory() as tmpdir:
                    media = box(b"ftyp", b"isom" + b"\x00\x00\x00\x00" + tail) + box(b"moov", b"") + box(b"mdat", b"")
                    project_path = self._deliver(tmpdir, media)
                    result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
                    self.assertEqual(result.returncode, 1)
                    data = json.loads(result.stdout)
                    self.assertFalse(data["media"]["verified"])

    def test_ftyp_compatible_brand_tail_aligned_passes(self):
        # ftyp body with 4 trailing bytes (aligned compatible brand) passes.
        media = box(b"ftyp", b"isom" + b"\x00\x00\x00\x00" + b"mp42") + box(b"moov", b"") + box(b"mdat", b"")
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])

    def test_ftyp_over_cap_rejected_consistently(self):
        # In-memory and streaming/file must both reject ftyp body > cap.
        from earn_the_cut.mp4 import inspect_mp4_bytes, inspect_mp4_file, _FTYP_BODY_CAP
        # Build ftyp with body just over cap
        big_body = b"isom" + b"\x00\x00\x00\x00" + b"x" * (_FTYP_BODY_CAP + 10)
        data = box(b"ftyp", big_body) + box(b"moov", b"") + box(b"mdat", b"")
        mem_result = inspect_mp4_bytes(data)
        self.assertFalse(mem_result["verified"])
        self.assertIn("exceeds streaming cap", mem_result["parse_error"])

        with tempfile.TemporaryDirectory() as tmpdir:
            media_path = Path(tmpdir) / "big.mp4"
            media_path.write_bytes(data)
            file_result = inspect_mp4_file(media_path)
            self.assertFalse(file_result["verified"])
            self.assertIn("exceeds streaming cap", file_result["reason"])

    def test_parse_ftyp_body_declared_larger_than_data(self):
        # Direct unit test: declared_body_len > len(body) must be rejected.
        from earn_the_cut.mp4 import parse_ftyp_body
        info, err = parse_ftyp_body(b"isom" + b"\x00\x00\x00\x00", declared_body_len=100)
        self.assertIsNone(info)
        self.assertIn("truncated", err)

    def test_parse_ftyp_body_incomplete_tail(self):
        from earn_the_cut.mp4 import parse_ftyp_body
        info, err = parse_ftyp_body(b"isom" + b"\x00\x00\x00\x00" + b"x")
        self.assertIsNone(info)
        self.assertIn("multiple of 4", err)

    def test_parse_ftyp_body_valid(self):
        from earn_the_cut.mp4 import parse_ftyp_body
        info, err = parse_ftyp_body(b"isom" + b"\x00\x00\x00\x00" + b"mp42")
        self.assertIsNone(err)
        self.assertIsNotNone(info)
        self.assertEqual(info["major"], "isom")
        self.assertEqual(info["compatible"], ["mp42"])

    def test_ftyp_incomplete_compatible_brand_tail_bytes_rejected(self):
        # In-memory: 1, 2, 3 trailing bytes after 8-byte header must be rejected.
        from earn_the_cut.mp4 import inspect_mp4_bytes
        for tail in (b"x", b"xx", b"xxx"):
            with self.subTest(tail=tail):
                data = box(b"ftyp", b"isom" + b"\x00\x00\x00\x00" + tail) + box(b"moov", b"") + box(b"mdat", b"")
                result = inspect_mp4_bytes(data)
                self.assertFalse(result["verified"])
                self.assertIn("multiple of 4", result["parse_error"])

    def test_ftyp_declared_body_larger_than_data_rejected(self):
        # In-memory: box declares more body bytes than present must be rejected.
        from earn_the_cut.mp4 import inspect_mp4_bytes
        # ftyp box header claims body length 8 but only 4 bytes provided.
        fake_body = b"isom"
        # Build a box whose declared size is larger than actual
        body = fake_body
        box_bytes = struct.pack(">I", 8 + len(body) + 100) + b"ftyp" + body  # declares 100 extra
        data = box_bytes + box(b"moov", b"") + box(b"mdat", b"")
        result = inspect_mp4_bytes(data)
        self.assertFalse(result["verified"])
        self.assertIn("extends past EOF", result["parse_error"])

    def test_unrecognized_major_with_recognized_compatible_passes(self):
        # Unrecognized major brand 'XXXX' with recognized compatible 'mp42' passes.
        media = box(b"ftyp", b"XXXX" + b"\x00\x00\x00\x00" + b"mp42") + box(b"moov", b"") + box(b"mdat", b"")
        with tempfile.TemporaryDirectory() as tmpdir:
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])
            self.assertTrue(data["media"]["brand_accepted"])

    def test_box_order_evidence_reported_separately(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Good brand but moov after mdat: verified stays False, moov_before_mdat False.
            media = ftyp_box() + box(b"mdat", b"") + box(b"moov", b"")
            project_path = self._deliver(tmpdir, media)
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertFalse(data["media"]["verified"])
            self.assertFalse(data["media"]["moov_before_mdat"])
            self.assertTrue(data["media"]["brand_accepted"])

    def test_streaming_large_file_verifies(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            media = Path(tmpdir) / "big.mp4"
            # ftyp + moov + large mdat (1 MiB body, declared in header).
            # The streaming reader must not read the whole mdat body.
            mdat_body = b"\x00" * (1024 * 1024)
            media_bytes = ftyp_box() + box(b"moov", b"") + box(b"mdat", mdat_body)
            with media.open("wb") as fp:
                fp.write(media_bytes)
            project = {
                "schema_version": 1,
                "intake": {
                    "title": "Streaming fixture",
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
                        "opening_motion_or_conflict": "it opens with motion",
                        "long_take_reason": "single continuous take",
                        "prompt": {"text": "prompt text", "approved": True, "locked": True},
                    }
                ],
                "approvals": {
                    "first_frame": {"approved": True, "reference": "assets/ff.png"},
                    "identity_reference": {"approved": True, "reference": "assets/id.png"},
                },
                "review": {"frames_checked": 5, "verdict": "pass", "defects": []},
                "delivery": {"ready": True, "format": "mp4", "path": "big.mp4"},
            }
            project_path = Path(tmpdir) / "project.json"
            project_path.write_text(json.dumps(project, indent=2), encoding="utf-8")
            result = self.run_check(["check", str(project_path), "--stage", "deliver", "--json"])
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data["media"]["verified"])


class MP4BytesBrandTests(unittest.TestCase):
    def test_quicktime_bytes_rejected(self):
        data = quicktime_ftyp_box() + box(b"moov", b"") + box(b"mdat", b"")
        from earn_the_cut.mp4 import inspect_mp4_bytes
        result = inspect_mp4_bytes(data)
        self.assertFalse(result["verified"])
        self.assertFalse(result["brand_accepted"])

    def test_unrecognized_brand_bytes_rejected(self):
        data = ftyp_box(b"XXXX") + box(b"moov", b"") + box(b"mdat", b"")
        from earn_the_cut.mp4 import inspect_mp4_bytes
        result = inspect_mp4_bytes(data)
        self.assertFalse(result["verified"])
        self.assertFalse(result["brand_accepted"])

    def test_isom_major_brand_bytes_passes(self):
        data = ftyp_box(b"isom") + box(b"moov", b"") + box(b"mdat", b"")
        from earn_the_cut.mp4 import inspect_mp4_bytes
        result = inspect_mp4_bytes(data)
        self.assertTrue(result["verified"])
        self.assertTrue(result["brand_accepted"])


if __name__ == "__main__":
    unittest.main()
