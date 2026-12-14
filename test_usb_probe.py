"""Test the optional USB inspection command without opening a port."""

from contextlib import redirect_stdout
import io
import unittest
from unittest.mock import call, patch

import usb_probe


class ProbeTests(unittest.TestCase):
    def setUp(self):
        selected = patch("usb_probe.selected_port", return_value="COM4")
        self.selected = selected.start()
        self.addCleanup(selected.stop)
        serial = patch("usb_probe.serial.Serial")
        self.serial = serial.start()
        self.addCleanup(serial.stop)
        self.stream = self.serial.return_value
        self.stream.write.return_value = 1

    def probe(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = usb_probe.main(list(args))
        return code, output.getvalue()

    def test_features_use_only_a_report_request(self):
        self.stream.read_until.return_value = b"SANTAMON4 auto_mute=1 tune=1 id=51\r\n"
        code, text = self.probe()
        self.assertEqual(code, 0)
        self.assertIn("COM4", text)
        self.assertIn("SANTAMON4", text)
        self.assertNotIn("非対応", text)
        self.stream.write.assert_called_once_with(b"?")
        self.stream.read_until.assert_called_once_with(b"\n", size=256)
        self.stream.close.assert_called_once()

    def test_old_or_partial_image_gets_firmware_hint(self):
        for identity in [b"ZUNDA2 id=51\n", b"SANTAMON3 auto_mute=1 tune=1\n",
                         b"SANTAMON4 auto_mute=1 tune=10\n"]:
            with self.subTest(identity=identity):
                self.stream.read_until.return_value = identity
                code, text = self.probe()
                self.assertEqual(code, 1)
                self.assertIn("非対応", text)
                self.assertIn(".hex", text)

    def test_invalid_reply_releases_port(self):
        self.stream.read_until.side_effect = [b"SANTAMON4 tune=1", b"SANTAMON4 broken\n"]
        code, text = self.probe()
        self.assertEqual(code, 1)
        self.assertIn("応答", text)
        self.stream.close.assert_called_once()
        self.assertEqual(self.stream.write.call_args_list, [call(b"?")] * 2)

    def test_access_error_suggests_closing_chat(self):
        self.serial.side_effect = usb_probe.serial.SerialException("busy")
        code, text = self.probe()
        self.assertEqual(code, 1)
        self.assertIn("会話画面", text)

    def test_no_candidate_does_not_open_any_port(self):
        self.selected.side_effect = OSError("SANTA_PORT")
        code, text = self.probe()
        self.assertEqual(code, 1)
        self.assertIn("SANTA_PORT", text)
        self.serial.assert_not_called()
