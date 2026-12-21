"""Check generated arrangements through the operator commands and audio path."""
import io
import unittest

from board import convert_voice
from jam import arrange


class JamTests(unittest.TestCase):
    def test_polyrhythm(self):
        p = arrange("三対四のリズム", (), ())
        self.assertEqual((len(p.bell_times), len(p.hits)), (6, 8))
        self.assertEqual(set(p.bell_times) & set(p.hits), {0, 2})
        self.assertTrue(convert_voice(arrange("2対9のリズム", (), ()).render()))
        self.assertIsInstance(arrange("0対3のリズム", (), ()), str)

    def test_drift(self):
        report = lambda times: arrange("ドラムのテンポは？", (), times)
        self.assertIn("光のドラム", report(()))
        self.assertIn("120.0 BPM", report((1, 1.5, 2, 2.5)))
        self.assertIn("70 ミリ秒", report((0, .6, 1, 1.5)))

    def test_even_beats(self):
        original = (0, .33, .96, 1.5)
        p = arrange("ドラムを揃えて", (), original)
        self.assertEqual(p.hits, (0, .5, 1., 1.5))
        self.assertTrue(convert_voice(p.render()))
        self.assertNotEqual(p.hits, original)
        self.assertIsInstance(arrange("ドラムをそろえて", (), ()), str)

    def test_thirds(self):
        import numpy as np
        from scipy.io import wavfile
        p = arrange("ベルをハモって", (72, 74, 76, 77), ())
        self.assertEqual(p.harmony, (69, 71, 72, 74))
        rate, data = wavfile.read(io.BytesIO(p.render()))
        power = abs(np.fft.rfft(data[:rate//2]))
        self.assertGreater(power[220], max(power)*.5)
        self.assertGreater(power[262], max(power)*.7)
        self.assertIsInstance(arrange("ベルをハモって", (), ()), str)

    def test_reply(self):
        original = (72, 74, 76, 79)
        p = arrange("ベルで返事して！", original, ())
        self.assertEqual(arrange("ベルの返事を聞かせて", original, ()), p)
        self.assertEqual(arrange("ベルでお返事", original, ()), p)
        self.assertIsNone(arrange("ベルの返事を聞かせないで", original, ()))
        self.assertEqual(p.notes, original + (72, 71, 69, 72))
        self.assertFalse(p.remember)
        self.assertTrue(convert_voice(p.render()))
        self.assertIsInstance(arrange("ベルで返事して", (), ()), str)

    def test_swing(self):
        notes = (81, 76, 72, 79)
        song = arrange("ベルをスイングして", notes, (0, .2, 1, 2.25))
        self.assertEqual(song.bell_times, (0, 1, 1.5, 2.5))
        self.assertFalse(song.hits)
        self.assertEqual(arrange("ベルをスイングして", notes, ()).bell_times[2], 1)
        self.assertTrue(convert_voice(arrange("ベルをスイングして", notes, (0, 3, 6, 9)).render()))

    def test_transpose(self):
        notes = (72, 79, 83, 77)
        self.assertEqual(arrange("ベルを三半音上げて", notes, ()).notes, (75, 82, 86, 80))
        self.assertEqual(arrange("ベルを12半音下げて", notes, ()).notes, (60, 67, 71, 65))
        self.assertIsInstance(arrange("ベルを13半音下げて", notes, ()), str)
        self.assertIsNone(arrange("ベルを2半音下げないで", notes, ()))

    def test_save_and_clear(self):
        from test_host import HostTests
        t = HostTests()
        t.setUp()
        self.addCleanup(t.doCleanups)
        c = t.chat
        c.bell_notes = first = (74, 77, 79, 81)
        action = t.process("ベルを預けて")[0]
        self.assertEqual(action, "keep_bells")
        c.speak(None, None, action)
        c.bell_notes = (81, 77, 76, 72)
        self.assertEqual(t.process("預けたベルを鳴らして")[0].notes, first)
        self.assertNotEqual(c.bell_notes, first)
        t.do("clear")
        self.assertFalse(c.kept_bells)
        self.assertIsNone(t.process("預けたベルを鳴らして")[0])

    def test_duet(self):
        second, first = (72, 74, 76, 77), (79, 81, 83, 79)
        command = "二人のベルを合奏して"
        p = arrange(command, second, (), first)
        self.assertEqual((p.notes, p.harmony), (second, first))
        self.assertTrue(convert_voice(p.render()))
        self.assertNotEqual(p.render(), arrange("ベルを1半音上げて", second, ()).render())
        self.assertIn("一人目", arrange(command, second, ()))
        self.assertIn("二人目", arrange(command, (), (), first))

    def test_rhythm(self):
        from test_host import HostTests
        t = HostTests()
        t.setUp()
        self.addCleanup(t.doCleanups)
        song, _, brain = t.process(b"voice", "八分割で三回ドラム！")
        brain.reply.assert_not_called()
        self.assertEqual([round(x*5) for x in song.hits], [0, 2, 5, 8, 10, 13])
        self.assertTrue(convert_voice(song.render()))
        self.assertIsInstance(arrange("8分割で0回ドラム", (), ()), str)
        self.assertIsNone(arrange("8分割で3回ドラムを叩かないで", (), ()))
        for slots in range(4, 17):
            for count in range(1, slots+1):
                pattern = arrange(f"{slots}分割で{count}回ドラム", (), ()).hits
                gaps = [round((b-a)*5) for a, b in zip(pattern, pattern[1:])]
                self.assertEqual(len(pattern), 2*count)
                self.assertLessEqual(max(gaps)-min(gaps), 1)
