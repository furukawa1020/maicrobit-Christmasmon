"""Exercise the private synthesis process and its HTTP client without network access."""

import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request

import make_voice


URL = "http://127.0.0.1:51000"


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
