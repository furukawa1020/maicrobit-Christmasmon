"""Use generated HEX records and the shipped V2 image. No flashing."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import doctor
from firmware_check import check_image, IMAGE


def record(kind, address=0, data=b""):
    row = struct.pack(">BHB", len(data), address, kind) + data
    return ":" + (row + bytes([-sum(row) & 255])).hex()


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.hex"
        self.rows = [
            record(4, 0, b"\x00\x00"),
            record(0, 0, struct.pack("<4I", 0x20020000, 29, 29, 29)),
            record(0, 16, struct.pack("<4I", 29, 29, 29, 0)),
            record(4, 0, b"\x10\x00"),
            record(0, 0x1200, bytes.fromhex("1200000012000000fffffffffeffffff")),
            record(1),
        ]

    def test_release_image_and_minimal_fixture(self):
        self.assertGreater(check_image(IMAGE), 28)
        self.path.write_text("\n".join(self.rows), encoding="ascii")
        self.assertEqual(check_image(self.path), 32)

    def test_flash_payload_excludes_reset_configuration(self):
        from firmware_check import read_image
        self.path.write_text("\n".join(self.rows), encoding="ascii")
        self.assertEqual(read_image(self.path), struct.pack("<8I", 0x20020000, 29, 29, 29, 29, 29, 29, 0))

    def test_sync_detects_replaced_and_missing_wavs_without_writing(self):
        import build
        import numpy as np

        root = self.path.parent
        (root / "voices").mkdir()
        signal = np.arange(480, dtype=np.int16) * 50
        with patch.object(build, "ROOT", root), patch.object(build, "CLIPS", ("first", "second")), \
                patch("firmware_check.IMAGE", self.path):
            for name in build.CLIPS:
                build.wavfile.write(build.clip_path(name), 24000, signal)
            packed = build.encode(build.make_clip("first"))
            image = struct.pack("<8I", 0x20020000, 29, 29, 29, 29, 29, 29, 0) + packed * 2
            build.publish_hex(image, self.path)
            original = self.path.read_bytes()
            with redirect_stdout(io.StringIO()):
                self.assertEqual(doctor.main(["--only", "sync"]), 0)
            build.wavfile.write(build.clip_path("first"), 24000, -signal)
            build.clip_path("second").unlink()
            ok, detail = doctor.sync()
            self.assertFalse(ok)
            self.assertIn("first.wav の圧縮データ", detail)
            self.assertIn("second.wav を変換できません", detail)
            self.assertEqual(self.path.read_bytes(), original)

    def test_corrupt_hex_stops_before_converting_clips(self):
        self.path.write_bytes(b"incomplete")
        with patch("firmware_check.IMAGE", self.path), patch("build.make_clip") as convert:
            self.assertFalse(doctor.sync()[0])
            convert.assert_not_called()

    def test_corruption_and_layout(self):
        for index, replacement, hint in [
                (1, self.rows[1][:-2] + "00", "チェックサム"),
                (1, "bad", "行頭"),
                (1, ":xxx", "16進"),
                (2, record(0, 32, bytes(16)), "連続性"),
                (2, record(0, 16, bytes(16)), "起動ベクター"),
                (4, record(0, 0x1200, bytes(16)), "リセット"),
                (5, record(1) + "\n" + record(1), "終端の後")]:
            with self.subTest(hint=hint):
                rows = self.rows.copy()
                rows[index] = replacement
                self.path.write_text("\n".join(rows), encoding="ascii")
                with self.assertRaisesRegex(ValueError, hint):
                    check_image(self.path)

    def test_no_end_or_reset_record(self):
        for rows, hint in [(self.rows[:-1], "終端"), (self.rows[:3] + [record(1)], "リセット")]:
            self.path.write_text("\n".join(rows), encoding="ascii")
            with self.assertRaisesRegex(ValueError, hint):
                check_image(self.path)

    def test_diagnosis_for_missing_file(self):
        out = io.StringIO()
        with redirect_stdout(out), patch("firmware_check.IMAGE", self.path):
            self.assertEqual(doctor.main(["--only", "firmware", "--json"]), 1)
        checks = json.loads(out.getvalue())["checks"]
        self.assertIn("test.hex", checks["firmware"]["detail"])
