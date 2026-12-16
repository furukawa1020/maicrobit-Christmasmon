"""Exercise the private synthesis process and its HTTP client without network access."""

import io
import json
import unittest
from unittest.mock import patch
import wave
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request

import make_voice


URL = "http://127.0.0.1:51000"


def audio(samples=b"\x10\x00\xef\xff" * 240):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(samples)
    return buffer.getvalue()


def voices(style_id):
    return [{"name": "別の声", "styles": [{"name": "ノーマル", "id": 3}]},
            {"name": "ずんだもん", "styles": [{"name": "ノーマル", "type": "talk", "id": style_id},
                                       {"name": "ノーマル", "type": "sing", "id": 3003}]}]


class StyleTests(unittest.TestCase):
    @patch.object(make_voice.LOCAL, "open")
    def test_select_style_once_and_use_it_for_query_and_synthesis(self, request):
        request.side_effect = [io.BytesIO(json.dumps(voices(42)).encode()),
                               io.BytesIO(b"{}"), io.BytesIO(audio()),
                               io.BytesIO(b"{}"), io.BytesIO(audio())]
        url = make_voice.EngineURL(URL, make_voice.normal_style(URL))
        for speed in (1.09, 1.25):
            self.assertEqual(make_voice.synthesize(url, 3, "雪だよ", speed), audio())
        calls = request.call_args_list
        self.assertEqual(len(calls), 5)
        self.assertTrue(calls[0].args[0].endswith("/speakers"))
        for index in (1, 3):
            self.assertIn("speaker=42&", calls[index].args[0])
            self.assertTrue(calls[index+1].args[0].full_url.endswith("speaker=42"))
        self.assertEqual(json.loads(calls[-1].args[0].data)["speedScale"], 1.25)

    @patch.object(make_voice.LOCAL, "open")
    def test_missing_or_ambiguous_style_never_falls_back_to_other_voice(self, request):
        for data in ([], voices(None), voices(True), voices(42) * 2, voices(42)[:1]):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "ずんだもん"):
                request.return_value = io.BytesIO(json.dumps(data).encode())
                make_voice.normal_style(URL)


class ClientTests(unittest.TestCase):
    def test_only_loopback_with_port_is_accepted(self):
        client = make_voice.LocalEngineClient()
        with patch.object(client.opener, "open") as send:
            for address in ("http://example.invalid", "http://127.0.0.1",
                            "http://user@127.0.0.1:80", "file:///tmp/data",
                            "http://127.0.0.1:80@other.invalid"):
                with self.subTest(address=address), self.assertRaises(ValueError):
                    client.open(address)
            send.assert_not_called()
            client.open(URL + "/version", timeout=2)
            client.open(Request(URL + "/synthesis", data=b"{}"), timeout=10)
            self.assertEqual(send.call_count, 2)

    def test_no_redirect_or_utterance_in_error_message(self):
        client = make_voice.LocalEngineClient()
        handlers = [h for h in client.opener.handlers if isinstance(h, HTTPRedirectHandler)]
        self.assertEqual(len(handlers), 1)
        request = Request(URL + "/audio_query?text=private", data=b"")
        self.assertIsNone(handlers[0].redirect_request(request, None, 302, "", {}, "https://example.invalid"))
        stream = io.BytesIO()
        error = HTTPError(request.full_url, 302, "private", {}, stream)
        with patch.object(client.opener, "open", side_effect=error) as send:
            with self.assertRaises(URLError) as raised:
                client.open(request)
        self.assertIn("302", str(raised.exception))
        self.assertNotIn("private", str(raised.exception))
        self.assertTrue(stream.closed)
        send.assert_called_once()
