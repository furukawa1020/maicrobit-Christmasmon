"""Test working score files in memory."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from score_project import DEFAULTS, LIMIT, decode, encode


class ProjectTests(unittest.TestCase):
    def test_publish_only_after_write_and_close(self):
        from score_project import write

        with TemporaryDirectory() as folder:
            path = Path(folder) / "譜面.json"
            path.write_bytes(b"original")
            with patch.object(Path, "replace", side_effect=OSError("busy")):
                with self.assertRaises(OSError):
                    write(path, b"new")
            self.assertEqual(path.read_bytes(), b"original")
            self.assertEqual(list(path.parent.iterdir()), [path])
            write(path, b"new")
            self.assertEqual(path.read_bytes(), b"new")
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_short_write_preserves_original_and_removes_partial_file(self):
        from score_project import write
        from tempfile import NamedTemporaryFile
        with TemporaryDirectory() as folder:
            path = Path(folder) / "full.wav"
            path.write_bytes(b"original")
            stream = NamedTemporaryFile(dir=folder, delete=False)
            original = stream.write
            stream.write = lambda data: original(data[:2])
            with patch("score_project.NamedTemporaryFile", return_value=stream):
                with self.assertRaises(OSError):
                    write(path, b"new audio")
            self.assertEqual(path.read_bytes(), b"original")
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_dense_score_and_arrangement_round_trip(self):
        score = tuple((i, 1, 60) for i in range(250))
        settings = DEFAULTS | dict(key=-4, canon=True, grid=125, click=True)
        data = encode(score, settings)
        self.assertLess(len(data), LIMIT)
        self.assertEqual(decode(data), (score, settings))

    def test_canon_delay_has_legacy_default_and_bounded_integer_beats(self):
        notes = ((0, 3, 64),)
        self.assertEqual(decode(encode(notes, {"canon": True}))[1]["canon_beats"], 2)
        for beats in range(1, 5):
            options = dict(DEFAULTS, canon=True, canon_beats=beats)
            self.assertEqual(decode(encode(notes, options)), (notes, options))
        for beats in (0, 5, True, 2.0, "2"):
            with self.assertRaises(ValueError):
                decode(encode(notes, {"canon_beats": beats}))

    def test_arpeggio_requires_chords_and_preserves_legacy_settings(self):
        notes = ((0, 10, 60),)
        self.assertFalse(decode(encode(notes, {"chords": True}))[1]["arpeggio"])
        enabled = dict(DEFAULTS, chords=True, arpeggio=True)
        self.assertEqual(decode(encode(notes, enabled)), (notes, enabled))
        for settings in (dict(arpeggio=True), dict(chords=True, arpeggio=1)):
            with self.assertRaises(ValueError):
                decode(encode(notes, settings))

    def test_malformed_notes_and_settings(self):
        for notes in ([], [[0, 0, 60]], [[0, 2, 60], [1, 2, 62]], [[249, 2, 60]],
                      [[True, 2, 60]], [[0, 2, 116]], [[1, 1]], ["bad"]):
            with self.assertRaises(ValueError):
                decode(encode(notes, DEFAULTS))
        for settings in (dict(speed=0), dict(key=45), dict(grid=1), dict(canon=1),
                         dict(reverse="yes"), dict(stale=True)):
            with self.assertRaises(ValueError):
                decode(encode([[0, 1, 65]], settings))

    def test_unknown_version_large_and_truncated_documents(self):
        for data in (b"{", b"x" * (LIMIT+1), b"[]", b"[["*2000, json.dumps({"version":2}).encode()):
            with self.assertRaises(ValueError):
                decode(data)
