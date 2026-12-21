"""Synthetic 8 kHz inputs for the pre-Whisper audio gate."""

import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from hearing import Hearing, SpeechDetector, _clean, _prepare, _ULAW


def encode(samples):
    codes = np.argsort(_ULAW)
    levels = _ULAW[codes]
    edges = (levels[1:] + levels[:-1]) / 2
    return codes[np.searchsorted(edges, samples)].astype(np.uint8).tobytes()


class HearingTests(unittest.TestCase):
    def test_missing_text_is_never_a_command(self):
        from types import SimpleNamespace
        result = SimpleNamespace(no_speech_prob=.01, avg_logprob=-.5, compression_ratio=1)
        self.assertEqual(_clean(result), "")
        for text in (None, 0, [], b"stop", "  "):
            result.text = text
            self.assertEqual(_clean(result), "")
        result.text = "歌って"
        self.assertEqual(_clean(result), "歌って")

    def test_outro_with_mixed_separators_preserves_question(self):
        result = Mock(no_speech_prob=.03, avg_logprob=-.2, compression_ratio=1.0)
        for separator in ("、", " ，", "  ", "。"):
            result.text = "歌って？ ご視聴ありがとうございました" + separator + "チャンネル登録をお願いします。"
            self.assertEqual(_clean(result), "歌って？")
        for raw in ("歌ってご視聴ありがとう、チャンネル登録お願いします", "歌って？ご視聴ありがとうの意味は？"):
            result.text = raw
            self.assertEqual(_clean(result), "")

    def test_effects_are_only_labels_when_bracketed(self):
        result = Mock(no_speech_prob=.02, avg_logprob=-.3, compression_ratio=1)
        for label in ("［効果音］", "[sound effects & applause]", "【環境音、会場のざわめき】",
                      "(BACKGROUND NOISE)"):
            result.text = label + " はい！"
            self.assertEqual(_clean(result), "はい！")
            result.text = label
            self.assertEqual(_clean(result), "")
        for request in ("効果音", "効果音が欲しい", "演奏して（音楽と環境音の合奏）"):
            result.text = request
            self.assertEqual(_clean(result), request)

    def test_clipped_name_before_instrument_request(self):
        result = Mock(no_speech_prob=.01, avg_logprob=-.4, compression_ratio=1)
        for request in ("ベルを輪唱して", "ベルをもう一度", "ドラムをもう一度",
                        "ベルでドレミソを演奏して", "ベルとドラムを合奏して"):
            result.text = "サンタも、" + request
            self.assertEqual(_clean(result), "サンタもん、" + request)
        for statement in ("サンタもベルを輪唱して", "サンタも、ベルを弾くの？", "みんなも、ベルを輪唱して"):
            result.text = statement
            self.assertEqual(_clean(result), statement)

    def test_detector_recovers_variation_beyond_one_rail(self):
        d = SpeechDetector.__new__(SpeechDetector)
        d.model = Mock()
        d.model.return_value.item.return_value = .5
        d.tensor = lambda x: x
        d.buffer = bytearray()
        d.score = 0
        tone = 1650 * np.sin(2*np.pi*np.arange(256)/32)
        for offset in (-12500, 0, 13500):
            encoded = encode(tone + offset)
            d.feed(encoded[:160])
            d.feed(encoded[160:])
            pcm, rate = d.model.call_args.args
            self.assertEqual(rate, 8000)
            self.assertGreater(np.corrcoef(pcm, tone)[0, 1], .98)
            self.assertLess(abs(pcm.mean()), .001)
            if not offset:
                np.testing.assert_array_equal(pcm, _ULAW[np.frombuffer(encoded, np.uint8)] / 8192)

    def test_repeated_packet_diagnosis_only_on_failed_recognition(self):
        h = Hearing.__new__(Hearing)
        h._decode = Mock(return_value="")
        block = encode(np.random.default_rng(53).normal(0, 510, 160))
        for data in (block*24, block*24 + block[::-1]):
            self.assertEqual(h.transcribe(data), "")
            self.assertNotIn("同じ波形", h.last_hint)
        self.assertEqual(h.transcribe(block*25), "")
        self.assertIn("同じ波形", h.last_hint)
        with patch("hearing._prepare", return_value=np.ones(8000)):
            h._decode.return_value = "こんにちは"
            self.assertEqual(h.transcribe(block*25), "こんにちは")
            self.assertEqual(h.last_hint, "")

    def test_dual_mains_and_a_softer_word(self):
        from hearing import _remove_hum
        t = np.arange(15437)/8000
        hum = 900*np.sin(2*np.pi*50*t+.2) + 730*np.cos(2*np.pi*60*t)
        voice = np.zeros_like(t)
        voice[6000:8600] = 470*np.sin(2*np.pi*210*t[6000:8600])
        clean = _prepare(encode(voice))
        mixed = _prepare(encode(hum + voice))
        self.assertGreater(np.corrcoef(clean, mixed)[0, 1], .95)
        # Weak tones in a louder, changing signal are not grounds for filtering.
        music = hum*.1 + 600*np.sin(2*np.pi*(200*t+10*t**2))
        original = music.copy()
        _remove_hum(music)
        np.testing.assert_array_equal(original, music)

    def test_two_independent_steady_whistles_are_reduced_together(self):
        from hearing import _reduce_whistle
        t = np.arange(12003)/8000
        first = 720*np.cos(2*np.pi*1999.6*t)
        second = 650*np.sin(2*np.pi*2550.3*t)
        voice = np.zeros_like(t)
        voice[4800:7200] = 410*np.sin(2*np.pi*215*t[4800:7200])
        mixed = _prepare(encode(first + second + voice))
        self.assertGreater(np.corrcoef(_prepare(encode(voice)), mixed)[0, 1], .96)
        # Changing phase on a comparable second tone rules out the pair.
        second[:6000] *= -1
        changing = first + second
        original = changing.copy()
        _reduce_whistle(changing)
        np.testing.assert_array_equal(original, changing)

    def test_steady_high_tone_quiets_down_but_short_tones_remain(self):
        from hearing import _reduce_whistle
        t = np.arange(12003) / 8000
        voice = np.zeros_like(t)
        voice[4800:7200] = 400 * np.sin(2*np.pi*220*t[4800:7200])
        for hz in (1920, 2173.6):
            tone = 1200 * np.sin(2*np.pi*hz*t)
            self.assertIsNone(_prepare(encode(tone)))
            mixed = _prepare(encode(tone + voice))
            self.assertGreater(np.corrcoef(_prepare(encode(voice)), mixed)[0, 1], .97)
            tone[:4000] = 0
            original = tone.copy()
            _reduce_whistle(tone)
            np.testing.assert_array_equal(tone, original)
        for moving in (250*np.sin(2*np.pi*(2100+t*15)*t), 500*np.sin(2*np.pi*300*t)):
            clean = moving.copy()
            _reduce_whistle(moving)
            np.testing.assert_array_equal(moving, clean)

    def test_switched_dc_plateaus_do_not_trigger_or_mask_a_word(self):
        signal = np.zeros(16037)
        # Several short, uneven plateaus which survive a simple high pass.
        signal[3200:4800] = signal[8000:9600] = 150
        signal[12800:15200] = -170
        self.assertIsNone(_prepare(encode(signal)))
        voice = np.zeros_like(signal)
        voice[6500:8900] = 320 * np.sin(2 * np.pi * 200 * np.arange(2400) / 8000)
        mixed = _prepare(encode(signal + voice))
        clean = _prepare(encode(voice))
        self.assertIsNotNone(mixed)
        self.assertGreater(np.corrcoef(clean, mixed)[0, 1], .98)

    def test_multiple_sound_labels_inside_the_same_caption(self):
        result = Mock(no_speech_prob=.01, avg_logprob=-.2, compression_ratio=1.1)
        for sounds in ("【音楽と拍手】", "[BGM / applause]", "(noise and MUSIC)",
                       "（雑音、歓声・笑い声）"):
            result.text = sounds
            self.assertEqual(_clean(result), "")
            result.text = sounds + " サンタもん、何度？ " + sounds
            self.assertEqual(_clean(result), "サンタもん、何度？")
        for words in ("好きなもの（音楽と絵）", "（拍手と音楽が好き）", "音楽と拍手はどう？"):
            result.text = words
            self.assertEqual(_clean(result), words)

    def test_fairy_homophone_is_limited_to_the_onboard_intro(self):
        result = Mock(no_speech_prob=.01, avg_logprob=-.3, compression_ratio=1.0)
        for raw in ("メリークリスマス!僕は陽性、サンタモンなのだ!",
                    "メリークリスマス！ ぼくは陽性 サンタもんなのだ。"):
            result.text = raw
            self.assertEqual(_clean(result), raw.replace("陽性", "妖精"))
        for phrase in ("陽性だったの？", "僕は陽性、サンタモンなのだ！",
                       "メリークリスマス！僕は陽性、サンタもんは？"):
            result.text = phrase
            self.assertEqual(_clean(result), phrase)
        result.text = "メリークリスマス!僕は陽性、サンタモンなのだ!"
        result.no_speech_prob = .9
        self.assertEqual(_clean(result), "")

    def test_vad_reports_invalid_scores_to_the_level_fallback(self):
        detector = SpeechDetector.__new__(SpeechDetector)
        detector.model = Mock()
        detector.tensor = lambda x: x
        detector.buffer = bytearray()
        for score in (0, .5, 1):
            detector.model.return_value.item.return_value = score
            self.assertEqual(detector.feed(bytes(256)), score)
        for invalid in (np.nan, np.inf, -.001, 1.001):
            detector.model.return_value.item.return_value = invalid
            with self.assertRaisesRegex(ValueError, "検出器"):
                detector.feed(bytes(256))
            self.assertEqual(detector.score, 1)

    def test_local_models_with_or_without_cuda(self):
        torch, whisper = Mock(), Mock()
        torch.get_num_threads.return_value = 2
        with patch.dict("sys.modules", {"torch": torch, "whisper": whisper}):
            for gpu in (False, True):
                torch.cuda.is_available.return_value = gpu
                for files, expected in (({"small.pt"}, "small"), ({"base.pt"}, "base"),
                                        ({"small.pt", "base.pt"}, "small" if gpu else "base")):
                    with self.subTest(gpu=gpu, files=files), patch.object(
                            Path, "is_file", lambda p: p.name in files):
                        h = Hearing()
                        self.assertEqual(h.model_name, expected)
                        self.assertEqual(h.device, "cuda" if gpu else "cpu")
                        model_path = Path.home() / ".cache" / "whisper" / (expected + ".pt")
                        whisper.load_model.assert_called_with(str(model_path), device="cpu")
            whisper.load_model.reset_mock()
            with patch.object(Path, "is_file", return_value=False):
                with self.assertRaisesRegex(FileNotFoundError, r"base\.pt.*small\.pt"):
                    Hearing()
            whisper.load_model.assert_not_called()

    def test_unreadable_preferred_model_falls_back_to_local_alternative(self):
        torch, whisper = Mock(), Mock()
        torch.get_num_threads.return_value = 2
        with patch.dict("sys.modules", {"torch": torch, "whisper": whisper}), patch.object(
                Path, "is_file", return_value=True):
            for gpu, error, expected in ((True, RuntimeError(), "base"), (False, EOFError(), "small")):
                torch.cuda.is_available.return_value = gpu
                whisper.load_model.reset_mock()
                whisper.load_model.side_effect = [error, Mock()]
                hearing = Hearing()
                self.assertEqual(hearing.model_name, expected)
                self.assertEqual(hearing.device, "cuda" if gpu else "cpu")
                files = [Path(call.args[0]) for call in whisper.load_model.call_args_list]
                self.assertEqual([p.name for p in files], ["small.pt", "base.pt"] if gpu else ["base.pt", "small.pt"])
                self.assertTrue(all(p.parent == Path.home() / ".cache" / "whisper" for p in files))
            whisper.load_model.side_effect = [OSError("unreadable"), KeyError("dims")]
            with self.assertRaisesRegex(RuntimeError, r"base\.pt.*small\.pt.*確認"):
                Hearing()

    def test_gpu_fallback_keeps_loaded_small_model_if_base_is_broken(self):
        torch, whisper = Mock(), Mock()
        torch.get_num_threads.return_value = 2
        torch.cuda.is_available.return_value = True
        small = Mock()
        small.eval.return_value.to.side_effect = RuntimeError("out of memory")
        whisper.load_model.side_effect = [small, EOFError()]
        with patch.dict("sys.modules", {"torch": torch, "whisper": whisper}), patch.object(
                Path, "is_file", return_value=True):
            hearing = Hearing()
        small.eval.return_value.cpu.assert_called_once()
        self.assertEqual((hearing.model_name, hearing.device), ("small", "cpu"))
        self.assertIs(hearing._model, small.eval.return_value)

    def test_background_captions_do_not_trigger_dialogue(self):
        decoded = Mock(no_speech_prob=.05, avg_logprob=-.4, compression_ratio=1.0)
        for caption in ("（拍手）", "[音楽]", "【歓声】 ［笑い声］", "( BGM )", "[Music] [applause]"):
            with self.subTest(caption=caption):
                decoded.text = caption
                self.assertEqual(_clean(decoded), "")
        decoded.text = "（拍手） サンタもん、何回振られた？ [音楽]"
        self.assertEqual(_clean(decoded), "サンタもん、何回振られた？")
        for phrase in ("拍手して！", "音楽は好き？", "あの曲（ジングルベル）を歌って"):
            decoded.text = phrase
            self.assertEqual(_clean(decoded), phrase)

    def test_sound_labels_alone_or_beside_real_speech(self):
        result = Mock(no_speech_prob=.08, avg_logprob=-.4, compression_ratio=1.2)
        for raw, expected in (
                ("雑音。", ""), ("歓声、拍手！", ""), ("♪ BGM ♪", ""),
                ("[NOISE] Silence [cheering]", ""),
                ("[Silence] こんにちは！【NOISE】", "こんにちは！"),
                ("歓声が聞こえる？", "歓声が聞こえる？"),
                ("無音にして", "無音にして"), ("BGMは好き？", "BGMは好き？")):
            with self.subTest(raw=raw):
                result.text = raw
                self.assertEqual(_clean(result), expected)

    def test_keep_the_question_before_a_distinct_video_outro(self):
        result = Mock(no_speech_prob=.08, avg_logprob=-.4, compression_ratio=1.2)
        for raw, expected in [
            ("サンタもん、何度？ ご視聴ありがとうございました。", "サンタもん、何度？"),
            ("サンタも、何回振った？ご清聴ありがとうございます！", "サンタもん、何回振った？"),
            ("おはよう！ ご視聴ありがとう。チャンネル登録よろしくお願いします。[拍手]", "おはよう！"),
            ("ご視聴ありがとうございました。", ""),
            ("清聴ありがとうございました。", ""),
            ("ご清聴ありがとう！", ""),
            ("[音楽] 清聴ありがとうございます。", ""),
            ("雪は好き？清聴ありがとうございました。", "雪は好き？"),
            ("ご視聴ありがとう！チャンネル登録をお願いします。", ""),
            ("何度ご視聴ありがとうございました。", ""),
            ("（拍手）！ご視聴ありがとう。", ""),
        ]:
            with self.subTest(raw=raw):
                result.text = raw
                self.assertEqual(_clean(result), expected)
        result.text = "歌って！ご視聴ありがとうございました。"
        result.no_speech_prob = .95
        self.assertEqual(_clean(result), "")

    def test_feedback_distinguishes_no_signal_and_unrecognized_speech(self):
        hearing = Hearing.__new__(Hearing)
        hearing._decode = Mock(side_effect=["", "こんにちは"])
        self.assertEqual(hearing.transcribe(bytes([255])*8000), "")
        self.assertIn("声の区間", hearing.last_hint)
        hearing._decode.assert_not_called()
        tone = np.sin(2 * np.pi * 220 * np.arange(2400) / 8000)
        audio = encode(np.r_[np.zeros(2000), tone * 700, np.zeros(1600)])
        self.assertEqual(hearing.transcribe(audio), "")
        self.assertIn("言葉", hearing.last_hint)
        self.assertEqual(hearing.transcribe(audio), "こんにちは")
        self.assertEqual(hearing.last_hint, "")

    def test_frozen_or_flat_microphone_input_has_its_own_advice(self):
        hearing = Hearing.__new__(Hearing)
        hearing._decode = Mock()
        # A quiet USB frame may encode zero with either sign.
        for flat in (b"\x7f\xff" * 2000, b"\x80" * 4000):
            self.assertEqual(hearing.transcribe(flat), "")
            self.assertIn("USB接続", hearing.last_hint)
        for other in (bytes(3999), b"\xfe\xff" * 2000):
            self.assertEqual(hearing.transcribe(other), "")
            self.assertNotIn("USB接続", hearing.last_hint)
        hearing._decode.assert_not_called()

    def test_clipping_advice_requires_sustained_peaks_and_failed_recognition(self):
        hearing = Hearing.__new__(Hearing)
        hearing._decode = Mock(return_value="")
        clipped = 48000 * np.sin(2 * np.pi * 200 * np.arange(2400) / 8000)
        # Steady loud input can fail the pre-Whisper gate.
        self.assertEqual(hearing.transcribe(encode(clipped)), "")
        self.assertIn("離れて", hearing.last_hint)
        hearing._decode.assert_not_called()
        # With quiet padding the same input reaches the recognizer.
        padded = encode(np.r_[np.zeros(2000), clipped, np.zeros(1600)])
        self.assertEqual(hearing.transcribe(padded), "")
        self.assertIn("音割れ", hearing.last_hint)
        hearing._decode.assert_called_once()
        for flat_or_tap in (bytes(8000), bytes([255]) * 8000,
                            encode(np.r_[np.zeros(2000), clipped[:240], np.zeros(1600)])):
            self.assertEqual(hearing.transcribe(flat_or_tap), "")
            self.assertNotIn("音割れ", hearing.last_hint)
        hearing._decode.return_value = "メリークリスマス"
        self.assertEqual(hearing.transcribe(padded), "メリークリスマス")
        self.assertEqual(hearing.last_hint, "")

    def test_ten_second_advice_only_if_the_failed_input_reaches_the_limit(self):
        hearing = Hearing.__new__(Hearing)
        hearing._decode = Mock(return_value="")
        tone = 500 * np.sin(2 * np.pi * 220 * np.arange(2400) / 8000)
        audio = encode(np.r_[np.zeros(77600), tone])
        for data in (audio[:-1], b"\xff" * 80000, audio[:-800] + b"\xff" * 800):
            self.assertEqual(hearing.transcribe(data), "")
            self.assertNotIn("10秒", hearing.last_hint)
        self.assertEqual(hearing.transcribe(audio), "")
        self.assertIn("10秒", hearing.last_hint)
        hearing._decode.return_value = "こんにちは"
        self.assertEqual(hearing.transcribe(audio), "こんにちは")
        self.assertEqual(hearing.last_hint, "")

    def test_short_call_in_eight_seconds(self):
        # 300 ms at a time. The noisy case has a mean absolute background
        # level around 290 and a combined level around 490 during the call.
        tone = np.sin(2 * np.pi * 220 * np.arange(2400) / 8000)
        for start, noise, amplitude in ((0, 0, 100), (32000, 365, 650), (61600, 0, 100)):
            with self.subTest(start=start):
                samples = np.random.default_rng(123).normal(0, noise, 64000)
                samples[start:start + len(tone)] += amplitude * tone
                result = _prepare(encode(samples))
                self.assertIsNotNone(result)
                self.assertEqual(result.dtype, np.float32)
                self.assertLess(len(result), 16000 * 2)
                self.assertGreater(np.max(np.abs(result)), .5)

    def test_a_brief_bump_does_not_swallow_a_quiet_voice(self):
        quiet = np.zeros(8000)
        quiet[2400:4800] = 140 * np.sin(2 * np.pi * 220 * np.arange(2400) / 8000)
        original = _prepare(encode(quiet))
        # 4 ms at full scale, crossing a 20 ms frame boundary.
        bump = np.zeros_like(quiet)
        bump[3184:3216] = 30000
        self.assertIsNone(_prepare(encode(bump)))
        mixed = _prepare(encode(quiet + bump))
        self.assertEqual(len(mixed), len(original))
        # Compare the rest of the utterance, excluding the impact and the
        # resampling filter's transient.
        tail = slice(2 * 3360, 2 * 4800)
        np.testing.assert_allclose(mixed[tail], original[tail], atol=.02)
        self.assertGreater(np.max(np.abs(mixed[tail])), .5)

    def test_repeated_short_clicks_do_not_open_the_gate_or_mask_a_word(self):
        pulse = np.zeros(9600)
        for index in range(2400, 5600, 160):
            pulse[index + 17:index + 21] = -30000
        self.assertIsNone(_prepare(encode(pulse)))
        word = np.zeros_like(pulse)
        word[3200:4800] = 180 * np.sin(2 * np.pi * 225 * np.arange(1600) / 8000)
        result = _prepare(encode(word + pulse))
        clean = _prepare(encode(word))
        self.assertGreater(np.corrcoef(result, clean)[0, 1], .90)
        self.assertGreater(np.max(np.abs(result[6400:9600])), .6)

    def test_short_voiced_input_without_silent_padding_can_reach_whisper(self):
        hearing = Hearing.__new__(Hearing)
        hearing._decode = Mock(return_value="おはよう")
        # No silence. Most 20 ms frames have nearly identical energy.
        for low, high in ((130, 180), (310, 225)):
            hz = np.linspace(low, high, 3200)
            phase = 2 * np.pi * np.cumsum(hz) / 8000
            sample = 700 * np.sin(phase) + 220 * np.sin(2 * phase)
            self.assertEqual(hearing.transcribe(encode(sample)), "おはよう")
            self.assertEqual(len(hearing._decode.call_args.args[0]), 6400)
        self.assertEqual(hearing._decode.call_count, 2)
        for frequency in (90, 160, 221, 320, 405):
            steady = 700 * np.sin(2 * np.pi * frequency * np.arange(3200) / 8000)
            self.assertIsNone(_prepare(encode(steady)))
            noisy = steady + np.random.default_rng(42).normal(0, 180, len(steady))
            self.assertIsNone(_prepare(encode(noisy)))
            steady[1600:1608] = 31000
            self.assertIsNone(_prepare(encode(steady)))
        self.assertIsNone(_prepare(encode(8 * np.sin(phase))))

    def test_incomplete_final_frame_only_kept_near_a_word(self):
        voice = 500 * np.sin(2 * np.pi * 220 * np.arange(2400) / 8000)
        for tail in (1, 80, 159):
            audio = encode(np.r_[np.zeros(1600), voice, voice[:tail]])
            self.assertEqual(len(_prepare(audio)), len(audio) * 2)
            trimmed = _prepare(audio + b"\xff" * 8000)
            self.assertLess(len(trimmed), (len(audio) + 8000) * 2)
            self.assertEqual(len(trimmed) % 320, 0)
        very_long = np.tile(np.r_[np.zeros(800), voice], 30)
        self.assertEqual(len(_prepare(encode(very_long))), 160000)

    def test_short_capture_needs_a_sustained_pitch_change(self):
        for length in (1280, 1440, 1599):
            phase = np.cumsum(np.linspace(200, 270, length)) * 2 * np.pi / 8000
            audio = encode(700 * np.sin(phase))
            self.assertEqual(len(_prepare(audio)), length * 2)
            self.assertIsNone(_prepare(audio[:1279]))
            steady = 700 * np.sin(2 * np.pi * 180 * np.arange(length) / 8000)
            self.assertIsNone(_prepare(encode(steady)))
            tap = np.zeros(length)
            tap[500:550] = 31000
            self.assertIsNone(_prepare(encode(tap)))

    def test_dominant_subsonic_rumble_does_not_hide_the_call(self):
        from hearing import _reduce_rumble
        t = np.arange(12000) / 8000
        for hz in (12, 24, 32):
            rumble = 1300 * np.sin(2 * np.pi * hz * t + .5)
            self.assertIsNone(_prepare(encode(rumble)))
            voice = np.zeros_like(t)
            voice[4800:7200] = 250 * np.sin(2 * np.pi * 200 * t[4800:7200])
            clean = _prepare(encode(voice))
            mixed = _prepare(encode(voice + rumble))
            self.assertGreater(np.corrcoef(clean, mixed)[0, 1], .95)
        bass = 4200 + 240 * np.sin(2 * np.pi * 85 * t)
        original = bass.copy()
        _reduce_rumble(bass)
        np.testing.assert_array_equal(original, bass)

    def test_stable_mains_hum_does_not_hide_a_softer_call(self):
        t = np.arange(10640) / 8000
        voice = np.zeros_like(t)
        voice[4800:7200] = 320 * np.sin(2 * np.pi * 220 * t[4800:7200])
        clean = _prepare(encode(voice))
        for frequency in (50, 60):
            with self.subTest(frequency=frequency):
                hum = 1600 * np.sin(2 * np.pi * frequency * t + .3)
                self.assertIsNone(_prepare(encode(hum)))
                mixed = _prepare(encode(voice + hum))
                self.assertIsNotNone(mixed)
                self.assertEqual(len(mixed), len(clean))
                self.assertGreater(np.corrcoef(clean, mixed)[0, 1], .97)
                self.assertLess(np.max(np.abs(mixed[:3000])), .12)
                hum[2392:2408] = 30000
                self.assertIsNone(_prepare(encode(hum)))

    def test_mains_second_harmonic_needs_a_stationary_fundamental(self):
        from hearing import _remove_hum
        for hz in (50, 60):
            phase = np.arange(11520) * 2 * np.pi * hz / 8000
            second = 820 * np.sin(2 * phase + .1)
            alone = second.copy()
            _remove_hum(alone)
            np.testing.assert_array_equal(second, alone)
            noise = 1600 * np.sin(phase) + second
            voice = np.zeros_like(phase)
            voice[4000:6400] = 320 * np.sin(2 * np.pi * 220 * np.arange(2400) / 8000)
            clean = _prepare(encode(voice))
            mixed = _prepare(encode(noise + voice))
            self.assertGreater(np.corrcoef(clean, mixed)[0, 1], .95)
            self.assertIsNone(_prepare(encode(noise)))

    def test_short_vowel_passes_but_not_a_tap_or_burst_of_noise(self):
        audio = np.zeros(16000)
        for duration in (640, 800):
            t = np.arange(duration) / 8000
            voice = 600 * np.sin(2 * np.pi * (160 * t + 80 * t * t))
            audio[6400:6400+duration] = voice
            decoded = _prepare(encode(audio))
            self.assertIsNotNone(decoded)
            self.assertGreater(np.max(np.abs(decoded)), .7)
            audio[6400:6400+duration] = np.random.default_rng(1).normal(0, 800, duration)
            self.assertIsNone(_prepare(encode(audio)))
            audio.fill(0)
        audio[6390:6410] = 32000
        self.assertIsNone(_prepare(encode(audio)))

    def test_short_calls_at_both_ends_survive_a_longer_utterance(self):
        samples = np.zeros(32000)
        samples[14400:17600] = 700 * np.sin(2 * np.pi * 200 * np.arange(3200) / 8000)
        middle = _prepare(encode(samples))
        samples[1600:2240] = np.random.default_rng(123).normal(0, 600, 640)
        samples[-1800:-1780] = 30000
        np.testing.assert_array_equal(_prepare(encode(samples)), middle)

        for length in (640, 800):
            tone = 600 * np.sin(2 * np.pi * 160 * np.arange(length) / 8000)
            samples[1600:1600+length] = tone
            samples[-1600-length:-1600] = tone
            result = _prepare(encode(samples))
            self.assertEqual(len(result), 2 * len(samples))
            self.assertGreater(np.max(np.abs(result[:5000])), .5)
            self.assertGreater(np.max(np.abs(result[-5000:])), .5)

    def test_only_a_plausible_short_cpu_result_retries_with_the_same_features(self):
        torch, whisper = Mock(inference_mode=nullcontext), Mock()
        h = Hearing.__new__(Hearing)
        h.device, h._model = "cpu", Mock()
        def result(text="温度は？", score=-1.18, silence=.12):
            return Mock(text=text, avg_logprob=score, no_speech_prob=silence, compression_ratio=1.)

        with patch.dict("sys.modules", {"torch": torch, "whisper": whisper}):
            pcm = np.zeros(12000)
            whisper.decode.side_effect = [result(), result(score=-.7)]
            self.assertEqual(h._decode(pcm), "温度は？")
            self.assertEqual([c.kwargs["beam_size"] for c in whisper.DecodingOptions.call_args_list],
                             [None, 3])
            whisper.log_mel_spectrogram.assert_called_once()
            self.assertIs(whisper.decode.call_args_list[0].args[1], whisper.decode.call_args_list[1].args[1])
            whisper.decode.side_effect = [result(), result()]
            self.assertEqual(h._decode(pcm), "")
            for first, audio, expected in [
                (result(score=-.9), pcm, "温度は？"), (result(score=-2), pcm, ""),
                (result(silence=.9), pcm, ""), (result("（拍手）"), pcm, ""),
                (result(), np.zeros(48001), ""),
            ]:
                whisper.decode.side_effect = [first]
                self.assertEqual(h._decode(audio), expected)
            h.device = "cuda"
            whisper.decode.side_effect = [result()]
            self.assertEqual(h._decode(pcm), "")

    def test_invalid_confidence_never_triggers_a_command_and_gpu_retries_once(self):
        invalid = Mock(text="自動おしゃべりをオフにして", no_speech_prob=.1, avg_logprob=-.5, compression_ratio=1.)
        for field in ("no_speech_prob", "avg_logprob", "compression_ratio"):
            old = getattr(invalid, field)
            for value in (float("nan"), float("inf"), -float("inf"), None):
                setattr(invalid, field, value)
                self.assertEqual(_clean(invalid), "")
            setattr(invalid, field, old)
        invalid.avg_logprob = float("nan")
        torch, whisper = Mock(inference_mode=nullcontext), Mock()
        valid = Mock(text="こんにちは", no_speech_prob=.1, avg_logprob=-.5, compression_ratio=1.)
        with patch.dict("sys.modules", {"torch": torch, "whisper": whisper}), \
                patch("hearing._prepare", return_value=np.zeros(8000)):
            for retry, expected in ((valid, "こんにちは"), (invalid, "")):
                h = Hearing.__new__(Hearing)
                h.device, h._model, h.model_name = "cuda", Mock(), "base"
                whisper.decode.side_effect = [invalid, retry]
                self.assertEqual(h.transcribe(bytes(8000)), expected)
                self.assertEqual(h.device, "cpu")
                h._model.cpu.assert_called_once()
                self.assertEqual(bool(h.last_hint), not expected)

    def test_repeated_address_is_tidied_before_command_routing(self):
        result = Mock(text="えーっと、サンタもん！ サンタもん、何度？",
                      no_speech_prob=.1, avg_logprob=-.4, compression_ratio=1.)
        self.assertEqual(_clean(result), "サンタもん、何度？")
        result.text = "昨日サンタもん、サンタもん、って呼んだよ"
        self.assertEqual(_clean(result), result.text)

    def test_silence_steady_noise_and_clicks(self):
        self.assertIsNone(_prepare(bytes([255]) * 64000))
        samples = np.random.default_rng(42).normal(0, 365, 64000)
        self.assertIsNone(_prepare(encode(samples)))
        samples[::4000] = 30000
        self.assertIsNone(_prepare(encode(samples)))


if __name__ == "__main__":
    unittest.main()
