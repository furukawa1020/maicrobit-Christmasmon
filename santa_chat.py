"""サンタもんの会話画面。音声と履歴はプロセスのメモリ内だけで扱う。"""

from collections import deque
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import os
import random
import time
import winsound

from board import Board, convert_voice
from brain import Brain
from carols import Repertoire
from chatter import QUIPS, SONGS, Rotation, mode_request, tune_request
from make_voice import engine, synthesize


class Phrases:
    """A 240 ms lead-in protects the first word. Pause during playback."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.pre = deque(maxlen=12)
        self.words = bytearray()
        self.active = self.quiet = 0

    def feed(self, frame):
        loud = frame.level > max(170, frame.threshold * .68)
        if not self.words:
            self.pre.append(frame.audio)
            self.active = self.active + 1 if loud else max(0, self.active - 1)
            if self.active >= 4:
                self.words.extend(b"".join(self.pre))
            return
        self.words.extend(frame.audio)
        if loud:
            self.active += 1
            self.quiet = 0
        else:
            self.quiet += 1
        if self.quiet >= 32 or len(self.words) >= 80000:
            audio = bytes(self.words) if self.active >= 8 else None
            self.reset()
            return audio


class Chat:
    def __init__(self):
        self.events, self.commands = Queue(), Queue()
        self.jobs, self.answers = Queue(), Queue()
        self.stop, self.ready = Event(), Event()
        self.board = self.frame = None
        self.turn = 0
        self.busy = self.pc_talking = self.live = False
        self.speaker = "board"
        self.pending = deque()
        self.phrases = Phrases()
        self.resume_at = self.last_ui = self.next_connect = 0
        self.status = ""
        self.can_hear = False
        self.auto = True
        self.rotation = Rotation()
        self.auto_at = self.listen_until = 0
        self.last_auto = None
        self.tune_pending = 0

    def emit(self, key, value):
        if key == "status":
            if self.status == value:
                return
            self.status = value
        self.events.put((key, value))

    def think(self):
        brain = Brain()
        songs = Repertoire()
        Thread(target=brain.warmup, daemon=True).start()
        with ExitStack() as stack:
            self.emit("status", "声を準備しているのだ")
            try:
                url = stack.enter_context(engine(self.stop))
            except Exception as exc:
                self.emit("info", f"話し声を準備できません。歌は使えます。{exc}")
                url = None
            if self.stop.is_set():
                return
            try:
                from hearing import Hearing
                hearing = Hearing()
                self.can_hear = True
            except Exception as exc:
                self.emit("info", f"音声認識を始められません。文字で話しかけてね。{exc}")
            self.ready.set()
            while not self.stop.is_set():
                try:
                    turn, source, context, previous = self.jobs.get(timeout=.1)
                except Empty:
                    continue
                if source is None:
                    brain.clear()
                    songs = Repertoire()
                    continue
                if turn != self.turn:
                    continue
                wav = pcm = song = None
                try:
                    if isinstance(source, bytes):
                        text = hearing.transcribe(source) if self.can_hear else ""
                        if not text or turn != self.turn:
                            continue
                        self.emit("user", text)
                    else:
                        text = source
                    control = tune_request(text)
                    if control:
                        song = control
                        continue
                    mode = mode_request(text)
                    if mode is not None:
                        self.commands.put(("auto", mode))
                        self.emit("info", "自動おしゃべりを再開します。" if mode else
                                  "自動おしゃべりを止めました。「またしゃべって」で再開します。")
                        continue
                    if previous in SONGS:
                        songs.last = SONGS[previous]
                        context += f"直前に自分が歌っていた曲は『{songs.last.title}』。"
                    elif previous in QUIPS:
                        context += f"直前に自分からこう話しかけた。『{QUIPS[previous]}』きみの返答に合わせて話す。"
                        if ("リクエスト" in QUIPS[previous] or "聞きたいころ" in QUIPS[previous]) and (
                                text.strip("！。、!？? ") in ("うん", "はい", "いいよ", "お願い", "聞きたい", "聴きたい")):
                            text = "歌って！"
                    selection = songs.choose(text)
                    if selection:
                        wav = Path(__file__).with_name("voices").joinpath(selection.stem + ".wav").read_bytes()
                        pcm = convert_voice(wav)
                        song = selection
                        self.emit("santa", f"♪ {song.title}\n{song.lyrics}")
                        brain.remember(text, f"「{song.title}」を歌ったのだ！")
                        continue
                    self.emit("status", "考えているのだ…")
                    self.emit("detail", "返事が終わるまで少し待ってね。")
                    reply = brain.reply(text, context)
                    if turn != self.turn or self.stop.is_set():
                        continue
                    if brain.last_error:
                        self.emit("info", "Ollama の応答を確認してください。 " + brain.last_error)
                    self.emit("santa", reply)
                    try:
                        if not url:
                            raise ConnectionError()
                        wav = synthesize(url, 3, reply, 1.09)
                    except OSError:
                        if self.stop.is_set():
                            return
                        self.emit("status", "声を準備し直しています")
                        stack.close()
                        url = stack.enter_context(engine(self.stop))
                        wav = synthesize(url, 3, reply, 1.09)
                    pcm = convert_voice(wav)
                except Exception as exc:
                    self.emit("info", f"もう一度試してね。{exc}")
                finally:
                    source = None
                    self.answers.put((turn, wav, pcm, song))

    def request(self, source):
        if self.board:
            self.board.io.write(b"T")
        self.busy = True
        self.phrases.reset()
        self.turn += 1
        context = self.frame.context() if self.frame else "本体は未接続。"
        self.jobs.put((self.turn, source, context, self.last_auto))
        self.last_auto = None
        self.emit("status", "聞き取っているのだ…" if isinstance(source, bytes) else "考えているのだ…")

    def resume(self):
        self.busy = self.live = self.pc_talking = False
        self.resume_at = time.monotonic() + .48
        self.auto_at = max(self.auto_at, time.monotonic() + 5)
        self.phrases.reset()
        if self.board:
            self.board.io.write(b"R")

    def speak(self, wav, pcm, song=None):
        if song in ("mimic", "reprise"):
            self.resume()
            self.tune_control(song, True)
            return
        if not wav:
            self.resume()
            return
        self.emit("status", "♪ 歌っているのだ" if song else "おしゃべり中")
        if self.board and self.speaker == "board" and pcm and len(pcm) <= 98304:
            if self.frame and self.frame.playing:
                self.answers.put((self.turn, wav, pcm, song))
                return
            self.emit("detail", f"micro:bit で「{song.title}」を歌います。" if song else "micro:bit から返事が流れます。")
            if song and self.board.songs:
                # Both scores are already stored on this board. Only send
                # the selection, leaving the serial link open for controls.
                self.board.io.write(song.command)
            else:
                self.board.send_voice(pcm, self.stop.is_set)
            self.live = True
            self.started_live = False
            self.live_until = time.monotonic() + len(pcm)/7812.5 + 2
        else:
            self.pc_talking = True
            self.emit("detail", f"PC で「{song.title}」を歌います。" if song else "PC から返事が流れます。")
            turn = self.turn

            def play():
                try:
                    winsound.PlaySound(wav, winsound.SND_MEMORY)
                except RuntimeError as exc:
                    self.emit("info", f"PC の再生エラー {exc}")
                finally:
                    self.answers.put((turn, None, None, None))
            Thread(target=play, daemon=True).start()

    def make_room(self, seconds):
        if self.board and self.board.chatter:
            self.board.io.write(b"X")
        self.auto_at = time.monotonic() + seconds

    def tune_control(self, key, enable):
        f = self.frame
        if not self.board or not f or not f.mimic:
            self.emit("info", "鼻歌対応のサンタもんをUSBでつないでね。")
            return
        if not enable:
            if f.tune or self.tune_pending:
                self.board.io.write(b"C")
                self.tune_pending = 0
            return
        if key == "mimic" and not f.mic:
            self.emit("info", "鼻歌を聴くにはマイクをオンにしてね。")
            return
        if key == "reprise" and not f.has_score:
            self.emit("info", "先に鼻歌を聴かせてね。")
            return
        if self.busy or f.tune or self.tune_pending or (f.playing and not f.automatic):
            self.emit("info", "今の音が終わってから、もう一度試してね。")
            return
        self.make_room(5)
        self.last_auto = None
        self.phrases.reset()
        self.board.io.write(b"P" if key == "reprise" else b"Y")
        self.tune_pending = time.monotonic() + .85

    def controls(self):
        while not self.commands.empty():
            key, value = self.commands.get_nowait()
            if key == "stop":
                self.stop.set()
                return
            if key == "clear":
                self.turn += 1
                self.pending.clear()
                self.jobs.put((self.turn, None, "", None))
                self.last_auto = None
                self.make_room(5)
                self.resume()
            if key == "auto":
                self.auto = bool(value)
                self.emit("auto", self.auto)
                self.listen_until = 0
                self.make_room(1.1)
            if key == "listen":
                self.make_room(8)
                self.listen_until = self.auto_at
            if key == "speaker":
                self.speaker = value
            if key in ("mimic", "reprise"):
                self.tune_control(key, value)
            if key == "mic" and self.board:
                self.make_room(1.5)
                self.board.io.write(b"U" if value else b"M")
                self.phrases.reset()
            if key == "text" and value.strip():
                self.make_room(5)
                self.pending.append(value.strip()[:220])
                self.emit("user", self.pending[-1])

    def update(self, frame):
        now = time.monotonic()
        prev = self.frame
        self.frame = frame
        self.last_seen = now
        if now - self.last_ui > .075:
            self.emit("board", frame.panel(self.board.port))
            self.last_ui = now
        if frame.tune or self.tune_pending:
            if frame.tune:
                self.tune_pending = 0
                phase = frame.tune["phase"]
                if not prev or not prev.tune or prev.tune["phase"] != phase:
                    title, detail = {
                        1: ("鼻歌を聴いているのだ", "5秒まで歌ってね。少し黙ると歌い返します。"),
                        2: ("♪ まねして歌うのだ！", "音程とリズムを本体で解析して歌っています。"),
                        3: ("もう一度、聴かせてね", "マイクをオンにして、音を少し長めに伸ばしてみてね。"),
                    }[phase]
                    self.emit("status", title)
                    self.emit("detail", detail)
            elif now > self.tune_pending:
                self.tune_pending = 0
                self.emit("info", "本体の準備ができてから、もう一度試してね。")
            self.phrases.reset()
            self.last_auto = None
            self.auto_at = now + 5
            self.resume_at = now + .5
            return
        if frame.automatic:
            if not prev or not prev.automatic or prev.clip != frame.clip:
                self.last_auto = frame.clip
                song = SONGS.get(frame.clip)
                if song:
                    self.emit("santa", f"♪ {song.title}\n{song.lyrics}")
                elif frame.clip in QUIPS:
                    self.emit("santa", QUIPS[frame.clip])
        elif frame.playing:
            self.resume_at = now + .48
            self.auto_at = max(self.auto_at, now + 5)
            self.last_auto = None
        elif prev and prev.automatic:
            # Start listening on the first clean mic frame. An incomplete
            # clip indicates a voice, handling the board, or an explicit stop.
            self.resume_at = now + .02
            if frame.done == prev.done:
                self.auto_at = max(self.auto_at, now + 4)
                self.listen_until = max(self.listen_until, now + 4)
            else:
                question = "？" in QUIPS.get(prev.clip, "")
                self.auto_at = max(self.auto_at, now + (2.4 if question else random.uniform(.85, 1.5)))
        if prev and prev.mic != frame.mic:
            self.auto_at = max(self.auto_at, now + 1.5)
        if self.live:
            if frame.playing:
                self.started_live = True
            elif self.started_live or now > self.live_until:
                self.resume()
        if (not self.ready.is_set() or not self.can_hear or self.busy or
                not frame.mic or frame.playing or now < self.resume_at):
            self.phrases.reset()
            return
        audio = self.phrases.feed(frame)
        if audio:
            self.request(audio)

    def idle(self):
        if not self.ready.is_set() or self.busy or self.tune_pending or (self.frame and self.frame.tune):
            return
        if self.pending:
            self.request(self.pending.popleft())
            return
        if not self.board or not self.frame:
            title, detail = "本体を待っているのだ", "USB で接続すると自動でつながります。文字入力も使えます。"
        elif self.frame.automatic:
            title = "♪ 勝手に歌っちゃうのだ" if self.frame.clip in SONGS else "ねえねえ、かまってほしいのだ！"
            detail = "話しかけると途中で止まって聞きます。画面の「今は聞いて」でも止められます。"
        elif self.frame.playing:
            title, detail = "おしゃべり中", "声が止まってから、話しかけてね。"
        elif not self.frame.mic or not self.can_hear:
            title, detail = "文字でお話ししよう", "音声認識はお休み中です。下の入力欄からどうぞ。"
        elif self.phrases.words:
            title, detail = "聞いているのだ", "話し終わったら、ひと呼吸おいてね。"
        elif time.monotonic() < self.listen_until:
            title, detail = "なになに？ 聞いてるのだ！", "本体のマイクに向かって話しかけてね。"
        elif self.auto and self.board.chatter:
            title, detail = "かまってくれるのだ？", "何も言わないと、また勝手にしゃべり出します。"
            now = time.monotonic()
            if (now >= max(self.resume_at, self.auto_at) and self.frame.mood < 2 and
                    not self.phrases.active and not self.frame.flags & (8 | 16) and
                    now - self.last_seen < .15):
                self.board.start_auto(self.rotation.next_clip())
                self.auto_at = now + .7
        else:
            title, detail = "話しかけてみてね", "本体のマイクで聞きます。音声はこのPC内で処理し、保存しません。"
        if title != self.status:
            self.emit("status", title)
            self.emit("detail", detail)

    def disconnect(self):
        if self.board:
            self.board.close()
        self.board = self.frame = None
        self.tune_pending = 0
        self.last_auto = None
        self.next_connect = time.monotonic() + 1.6
        self.phrases.reset()
        if self.live:
            self.resume()
        self.emit("offline", None)

    def connect(self):
        if not self.board and time.monotonic() >= self.next_connect:
            try:
                self.board = Board()
                self.last_seen = time.monotonic()
                self.resume_at = self.last_seen + .4
                self.auto_at = self.last_seen + 1.5
            except OSError:
                self.next_connect = time.monotonic() + 1.6
                self.emit("offline", None)

    def run(self):
        worker = Thread(target=self.think, daemon=True)
        worker.start()
        try:
            while not self.stop.is_set():
                try:
                    self.controls()
                    if self.stop.is_set():
                        break
                    self.connect()
                    if self.board:
                        frame = self.board.read()
                        if frame:
                            self.update(frame)
                        elif time.monotonic() - self.last_seen > 1.8:
                            raise OSError("データが届きません")
                    else:
                        self.stop.wait(.04)
                    if not self.answers.empty():
                        turn, wav, pcm, song = self.answers.get_nowait()
                        if turn == self.turn:
                            self.speak(wav, pcm, song)
                            self.last_seen = time.monotonic()
                    self.idle()
                except OSError as exc:
                    if not self.stop.is_set():
                        self.emit("info", f"USB を再接続します。{exc}")
                    self.disconnect()
                    if self.busy and self.status in ("おしゃべり中", "♪ 歌っているのだ"):
                        self.resume()
        finally:
            self.stop.set()
            self.disconnect()
            worker.join(timeout=2)


def main():
    import ctypes
    import sys
    import tkinter.messagebox as messagebox
    from panel import run_panel
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, "Local\\ZundaSantaMicrobitChat")
    if mutex and ctypes.get_last_error() == 183:
        messagebox.showinfo("サンタもん", "会話画面はもう開いています。")
        return
    os.chdir(Path(__file__).resolve().parent)
    chat = Chat()
    if "--no-chatter" in sys.argv:
        chat.auto = False
        chat.emit("auto", False)
    thread = Thread(target=chat.run, daemon=True)
    thread.start()
    try:
        run_panel(chat.events, chat.commands)
    finally:
        chat.stop.set()
        thread.join(timeout=4)


if __name__ == "__main__":
    main()
