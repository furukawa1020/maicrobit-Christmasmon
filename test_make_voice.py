"""Exercise the private synthesis process and its HTTP client without network access."""

import io
from http.client import IncompleteRead
import json
import subprocess
from threading import Event
import unittest
from unittest.mock import call, patch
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


class VoiceTests(unittest.TestCase):
    def test_valid_data_is_returned_unchanged(self):
        wav = audio()
        self.assertIs(make_voice.checked_voice(wav), wav)

    def test_short_silent_or_malformed_results_trigger_retryable_errors(self):
        for data in (audio(b""), audio(bytes(480)), audio(b"\x01\x00"*240),
                     audio()[:-2], audio()[:40], b"not a WAV",
                     audio()[:24] + (16000).to_bytes(4, "little") + audio()[28:]):
            with self.subTest(size=len(data)), self.assertRaises(OSError):
                make_voice.checked_voice(data)

    @patch.object(make_voice.LOCAL, "open")
    def test_synthesis_never_returns_partial_http_body(self, request):
        failed = io.BytesIO()
        def incomplete():
            raise IncompleteRead(b"partial", 200)
        failed.read = incomplete
        request.side_effect = [io.BytesIO(b"{}"), failed]
        with self.assertRaisesRegex(OSError, "最後まで"):
            make_voice.synthesize(URL, 3, "雪", 1.0)
        self.assertTrue(failed.closed)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        overrides = [patch.dict("os.environ", LOCALAPPDATA="mock"),
                     patch("make_voice.Path.is_file", return_value=True),
                     patch("make_voice.socket.socket"), patch("make_voice.subprocess.Popen"),
                     patch.object(make_voice.LOCAL, "open"), patch("make_voice.Thread")]
        for item in overrides:
            self.addCleanup(item.stop)
        _, _, sock, self.popen, self.request, self.thread = [item.start() for item in overrides]
        sock.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 51000)
        self.child = self.popen.return_value
        self.child.poll.return_value = None
        self.request.side_effect = [io.BytesIO(b'"mock"'), io.BytesIO(json.dumps(voices(42)).encode())]

    def test_explicit_path_does_not_require_localappdata(self):
        import doctor
        path = make_voice.Path("音声 エンジン/run.exe").resolve()
        with patch.dict("os.environ", {"VOICEVOX_ENGINE_EXE": str(path)}, clear=True):
            self.assertTrue(doctor.voice()[0])
            self.popen.assert_not_called()
            with make_voice.engine():
                pass
        self.assertEqual(self.popen.call_args.args[0][0], str(path))
        self.assertEqual(self.popen.call_args.kwargs["cwd"], path.parent)

    def test_missing_profile_explains_override_before_opening_socket(self):
        import doctor
        with patch.dict("os.environ", {}, clear=True):
            ok, detail = doctor.voice()
            self.assertFalse(ok)
            self.assertIn("VOICEVOX_ENGINE_EXE", detail)
            with self.assertRaisesRegex(FileNotFoundError, "VOICEVOX_ENGINE_EXE"), make_voice.engine():
                self.fail("no path")
        make_voice.socket.socket.assert_not_called()
        self.popen.assert_not_called()

    def test_default_path_without_override(self):
        with patch.dict("os.environ", {"LOCALAPPDATA": "profile"}, clear=True):
            self.assertEqual(make_voice.engine_executable(),
                             make_voice.Path("profile/Programs/VOICEVOX/vv-engine/run.exe").resolve())

    def test_no_start_after_stop(self):
        stop = Event()
        stop.set()
        with self.assertRaises(InterruptedError), make_voice.engine(stop):
            self.fail("cancelled")
        self.popen.assert_not_called()

    def test_watcher_and_context_stop_only_once(self):
        stop = Event()
        with make_voice.engine(stop) as endpoint:
            self.assertEqual(endpoint.normal_style, 42)
            stop.set()
            self.thread.call_args.kwargs["target"]()
        self.child.terminate.assert_called_once_with()
        self.child.wait.assert_called_once_with(timeout=3)
        self.child.kill.assert_not_called()

    def test_watcher_start_failure_does_not_orphan_engine(self):
        self.thread.return_value.start.side_effect = RuntimeError("thread")
        with self.assertRaisesRegex(RuntimeError, "thread"), make_voice.engine(Event()):
            self.fail("failed watcher")
        self.child.terminate.assert_called_once()
        self.child.wait.assert_called_once_with(timeout=3)

    def test_bounded_wait_for_unresponsive_child(self):
        self.child.wait.side_effect = [subprocess.TimeoutExpired("engine", 3), 0]
        with make_voice.engine():
            pass
        self.child.kill.assert_called_once()
        self.assertEqual(self.child.wait.call_args_list, [call(timeout=3), call(timeout=2)])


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
