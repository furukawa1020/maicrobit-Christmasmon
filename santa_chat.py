"""サンタもんの会話画面。音声と履歴はプロセスのメモリ内だけで扱う。"""

from collections import deque
from dataclasses import dataclass
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from math import ceil, degrees, hypot, atan2
import os
import random
import time
import winsound

from board import Board, convert_voice
from brain import Brain
from carols import Repertoire
from concert import Performance, bell_notes_request, bell_replay, bell_tempo, drum_replay, ensemble_request
from chatter import PROMPTS, QUIPS, SONGS, Rotation, mode_request, tune_request
from chatter import call_response, recording, repeat_quip
from make_voice import engine, synthesize
from live_games import MagneticGame, ReactionGame
from show_games import SignalGame, SnowMaze, signal_request, snow_request
from show_games import ShakeGame, shake_request
from party_games import TiltSelector, tilt_request
from party_games import ClapGame, rhythm_request
from party_games import FreezeGame, freeze_request
from party_games import ShadeGame, shade_request
from winter_games import Cup, GAMES as WINTER_GAMES
from jam import arrange
from host_games import Slalom, slalom_request
from host_games import LightDrums, light_drums_request
from host_games import BellComposer, composer_request
from host_games import Wreath, wreath_request
from stage_games import BodyClock, body_clock_request
from stage_games import Delivery, delivery_request
from stage_games import Directions, directions_request
from play_requests import AutoSelection, auto_selection
from play_requests import SongFrequency, song_frequency
from play_requests import AutoCount, auto_count_request
from play_requests import SpeechPause, speech_pause_request
from play_requests import AnswerWindow, answer_window
from play_requests import ReplySpeed, speed_request
from play_requests import asks_reaction_score
from play_requests import asks_settings
from play_requests import Countdown, countdown_request
from play_requests import (Activities, BalanceGame, ChatterInterval, LightGame, TimedPause,
                           asks_chatter_status, balance_request, interval_request,
                           light_request, magnetic_request, pause_seconds, reaction_request)


SENSOR_GAMES = {
    **WINTER_GAMES,
    "slalom": (Slalom, slalom_request),
    "light_drums": (LightDrums, light_drums_request),
    "composer": (BellComposer, composer_request),
    "wreath": (Wreath, wreath_request),
    "body_clock": (BodyClock, body_clock_request),
    "delivery": (Delivery, delivery_request),
    "directions": (Directions, directions_request),
    "tilt_selector": (TiltSelector, tilt_request),
    "clap_game": (ClapGame, rhythm_request),
    "freeze_game": (FreezeGame, freeze_request),
    "shade_game": (ShadeGame, shade_request),
    "light_game": (LightGame, light_request),
    "balance_game": (BalanceGame, balance_request),
    "magnetic_game": (MagneticGame, magnetic_request),
    "reaction_game": (ReactionGame, reaction_request),
    "signal_game": (SignalGame, signal_request),
    "snow_maze": (SnowMaze, snow_request),
    "shake_game": (ShakeGame, shake_request),
}


RELOAD_HEARING = object()


@dataclass(frozen=True)
class RepeatedQuip:
    clip: int
    title: str = "直前の独り言"


@dataclass(frozen=True)
class RehearsalEnd:
    clip: int
    error: str = ""


@dataclass
class VoiceCounts:
    submitted: int = 0
    recognized: int = 0
    empty: int = 0
    skipped: int = 0

    def report(self):
        return (f"声の受付 {self.submitted}件（F8含む）　文字起こし成功 {self.recognized}件"
                f"（うち呼びかけなし {self.skipped}件）　空の結果 {self.empty}件")


class AddressedAudio(bytes):
    """Automatic capture that requires a spoken name after transcription."""


class Phrases:
    """Keep half a second of lead-in, including soft syllables before onset."""

    def __init__(self, detector=None):
        self.detector = detector
        self.sensitivity = 0
        self.end_frames = 45
        self.reset()

    def reset(self):
        self.pre = deque(maxlen=25)
        self.words = bytearray()
        self.active = self.quiet = self.above_floor = self.strong = 0
        if self.detector is not None:
            self.detector.reset()

    def take_lead(self):
        # words already contains the pre-roll once onset has been confirmed.
        # Leave eight seconds for the button within Whisper's ten-second cap.
        lead = self.words[-16000:] if self.words else bytearray(b"".join(self.pre))
        self.reset()
        return lead

    def feed(self, frame, listening=False):
        # Firmware sends 3 * noise + 70 (min 250). Keep a fallback for
        # installations without Silero and for deliberate close-up calls.
        floor = max(60, (frame.threshold - 70) / 3)
        loud = frame.level > max(105, floor * 1.55)
        # Change only the onset. Once started, don't cut off quiet endings.
        profile = self.sensitivity if not self.words else 0
        if profile == 1:
            loud = frame.level > max(80, floor * 1.25)
        elif profile == 2:
            loud = frame.level > max(170, floor * 2.35)
        if self.detector is not None:
            prob = self.detector.feed(frame.audio)
            onset = (.30 if listening else .46) + (0, -.13, .16)[profile]
            if self.words:
                # On this mic Silero can stay above .9 long after a loud
                # voice has dropped back to the room's noise floor. Once we
                # have 100 ms of clear contrast, trust the meter for the end.
                if frame.level > 2.5 * floor:
                    self.strong += 1
                self.above_floor = self.above_floor + 1 if loud else 0
                if self.quiet >= 5 and self.above_floor < 2:
                    loud = False  # isolated click in an existing pause
                if self.strong < 5:
                    loud = loud or prob >= .20  # keep quiet speech intact
            else:
                assisted = (.08 if listening else .14) + (0, -.03, .13)[profile]
                loud = prob >= onset or (loud and prob >= assisted)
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
        if self.quiet >= self.end_frames or len(self.words) >= 80000:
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
        self.reply_speed = 1.09
        self.last_timing = None
        self.timer_end = self.timer_left = self.timer_paused = None
        self.pending = deque()
        self.phrases = Phrases()
        self.resume_at = self.last_ui = self.next_connect = 0
        self.auto_listen_after = 0
        self.status = ""
        self.can_hear = False
        self.manual_only = False
        self.review_audio = False
        self.review_pending = False
        self.require_name = False
        self.voice_counts = VoiceCounts()
        self.auto = True
        self.rehearsal = False
        self.auto_remaining = None
        self.pause_until = 0
        self.typing_until = 0
        self.chatter_gap = 0
        self.answer_wait = 4
        self.gap_until = 0
        self.sensor_game = None
        self.game_record = {}
        self.last_game = None
        self.bell_notes = ()
        self.kept_bells = ()
        self.cup_best = None
        self.drum_hits = ()
        self.reaction_score = (0, 0.0, None)
        self._game_hint = ""
        self.rotation = Rotation()
        self.auto_content = "両方"
        self.auto_at = self.listen_until = 0
        self.guarded_auto_at = None
        self.last_auto = None
        self.last_quip = self.repeated_clip = None
        self.tune_pending = 0
        self.interrupt_sent = False
        self.retry_until = 0
        self.retry_hint = ""
        self.manual_audio = None
        self.holding = False
        self.manual_limit = 0
        self.waiting_audio = None
        self.last_spoken = None
        self.recognizing_turn = None

    def emit(self, key, value):
        if key == "status":
            if self.status == value:
                return
            self.status = value
        self.events.put((key, value))

    def chatter_status(self):
        remaining = ceil(self.pause_until - time.monotonic())
        if remaining > 0:
            return f"自動おしゃべりはあと{remaining}秒お休みなのだ。"
        if self.auto and self.auto_remaining:
            return f"自動おしゃべりはあと{self.auto_remaining}回なのだ。"
        state = "オン" if self.auto or self.pause_until else "オフ"
        return f"自動おしゃべりは{state}なのだ。"

    def settings_report(self):
        mode = "独り言と歌" if self.auto_content == "両方" else self.auto_content + "だけ"
        gap = f"間隔は最低{self.chatter_gap}秒" if self.chatter_gap else "間隔はおまかせ"
        report = f"{self.chatter_status()}{mode}で、{gap}だよ。"
        if self.auto_content == "両方":
            report += f"独り言{self.rotation.frequency or '2、3'}回ごとに歌うのだ。"
        if self.auto_content != "歌":
            report += f"質問したら{self.answer_wait}秒待つ設定だよ。"
        return report

    def listening_report(self):
        f = self.frame
        if not self.board or not f:
            return "声を拾うにはmicro:bitのUSB接続が必要です。PCのマイクは使いません。"
        if not f.mic:
            return "マイクがOFFです。マイクをONにしてね。"
        if self.manual_audio is not None:
            return "録音中です。F8を離すと送信します。" if self.holding else "録音中です。F8で送信します。"
        if self.waiting_audio is not None or not self.ready.is_set():
            return "音声認識の準備中です。F8で録った声は準備後に認識します。"
        if not self.can_hear:
            return "音声認識を開始できませんでした。F9でもう一度準備できます。"
        if self.review_pending:
            return "送信前の確認中です。Enterで送信、Escで聞き取りに戻ります。"
        if self.busy or self.tune_pending or f.tune or f.flags & 8:
            return "認識や再生が終わってから話しかけてね。"
        if self.manual_only:
            return "手動のみです。F8で録音、Ctrl＋Lで自動の聞き取りに切り替えます。"
        if f.playing:
            return "自動再生はF8で止めて話せます。" if f.automatic else "本体の音が止まるまで待ってね。"
        if isinstance(self.sensor_game, ClapGame):
            return "手拍子を測っています。Escで終了して質問できます。"
        if self.phrases.words:
            return "自動で声を検出中です。話し終わったらひと呼吸おいてね。"
        if time.monotonic() < max(self.resume_at, self.auto_listen_after):
            return "直前の音を拾わないよう少し待っています。F8なら今すぐ話せます。"
        name = "「サンタもん」と呼んでから質問してね。" if self.require_name else "そのまま話しかけてね。"
        level = ("標準", "小声向け", "騒音向け")[self.phrases.sensitivity]
        detector = "声の検出モデル" if self.phrases.detector is not None else "音量"
        return f"{name}{detector}で検出中、感度は{level}です。F6で変更できます。"

    def auto_blocker(self, now):
        """Return the current reason the board must wait, without advancing rotation."""
        f = self.frame
        if not self.auto:
            return self.chatter_status()
        if self.rehearsal and not self.board:
            if self.busy or self.pending or self.review_pending:
                return "PCの再生や入力が終わるまで待っています。"
            return self.wait_reason(now)
        if not self.board or not f:
            return "本体のUSB接続を待っています。"
        if self.sensor_game:
            return "ゲームが終わるまで待っています。"
        if self.review_pending:
            return "音声の送信前確認を待っています。"
        if self.tune_pending or f.tune:
            return "鼻歌モードが終わるまで待っています。"
        if self.busy or self.pending:
            return "会話の処理中です。"
        if self.manual_audio is not None or self.waiting_audio is not None or self.phrases.active:
            return "聞き取り中です。"
        if f.playing:
            return "本体で再生中です。"
        if not self.board.chatter or (not f.mic and not self.board.auto_muted):
            return "本体のHEXを更新してね。"
        if now - self.last_seen >= .15:
            return "本体からの新しいデータを待っています。"
        if f.mood >= 2:
            return ("明るい所に移してね。" if f.mood == 4 else
                    "振るのをやめて、本体のロゴをなでてね。")
        if f.flags & (8 | 16):
            return "本体の処理待ちです。"
        return self.wait_reason(now)

    def wait_reason(self, now):
        until, reason = max((self.resume_at, "マイク復帰"), (self.auto_at, "次の再生"),
                            (self.typing_until, "文字入力"), (self.gap_until, "再生間隔"))
        if until > now:
            return f"{reason}のため、あと約{ceil(until - now)}秒待ちます。"
        return ""

    def reaction_report(self):
        count, total, best = self.reaction_score
        if not count:
            return "反応ゲームの記録はまだないのだ。"
        return f"反応ゲームは{count}回成功！ 最速は約{best:.1f}秒、平均は約{total / count:.1f}秒なのだ！"

    def prepare_hearing(self, previous=None):
        try:
            from hearing import Hearing
            hearing = Hearing()
        except Exception as exc:
            hearing = previous
            note = "前の認識器を使います。" if previous is not None else "文字で話しかけてね。"
            self.emit("info", f"音声認識を準備できません。{note}{exc}")
        else:
            try:
                from hearing import SpeechDetector
                detector = SpeechDetector()
            except Exception as exc:
                note = "前の検出器を使います。" if self.phrases.detector is not None else "音量で声を検出します。"
                self.emit("info", f"{note}音声検出モデルを読み込めませんでした。{exc}")
            else:
                self.phrases.detector = detector
            self.emit("info", "音声認識の準備ができました。")
        self.can_hear = hearing is not None
        self.emit("recognition", self.can_hear)
        self.ready.set()
        return hearing

    def think(self):
        brain = Brain()
        songs = Repertoire()
        activities = Activities()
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
            hearing = self.prepare_hearing()
            while not self.stop.is_set():
                try:
                    turn, source, context, previous = self.jobs.get(timeout=.1)
                except Empty:
                    continue
                if source is RELOAD_HEARING:
                    hearing = self.prepare_hearing(hearing)
                    continue
                if source is None:
                    brain.clear()
                    songs = Repertoire()
                    activities = Activities()
                    continue
                if turn != self.turn:
                    continue
                handled_elsewhere = False
                from_file = isinstance(source, Path)
                awaiting_input = isinstance(source, bytes) or from_file
                wav = pcm = song = None
                started = time.perf_counter()
                recognized = replied = None
                try:
                    if isinstance(source, Performance):
                        sound = source.render()
                        pcm = convert_voice(sound)
                        wav, song = sound, source
                        continue
                    if awaiting_input:
                        counts = self.voice_counts
                        try:
                            if from_file:
                                from usb_media import microphone_input
                                source, warning = microphone_input(source)
                                if turn != self.turn:
                                    continue
                                if warning:
                                    self.emit("info", warning)
                            text = hearing.transcribe(source) if self.can_hear else ""
                        finally:
                            if self.recognizing_turn == turn:
                                self.recognizing_turn = None
                        if turn != self.turn:
                            continue
                        if not text:
                            counts.empty += 1
                            if from_file:
                                self.emit("info", hearing.last_hint or "WAVから声を聞き取れませんでした。")
                                continue
                            self.retry_hint = hearing.last_hint if self.can_hear else ""
                            self.retry_until = time.monotonic() + 4
                            continue
                        counts.recognized += 1
                        if isinstance(source, AddressedAudio):
                            from play_requests import addressed_text
                            text = addressed_text(text)
                            if text is None:
                                counts.skipped += 1
                                continue
                        recognized = time.perf_counter()
                        self.emit("transcript", text)
                        if self.review_audio or from_file:
                            self.review_pending = True
                            self.emit("review", text)
                            continue
                        self.emit("user", text)
                        awaiting_input = False
                    else:
                        text = source
                    control = (countdown_request(text) or speed_request(text) or answer_window(text)
                               or speech_pause_request(text)
                               or auto_count_request(text) or auto_selection(text)
                               or song_frequency(text) or tune_request(text))
                    # A recognized command can bypass both reply() and
                    # remember(). Silence and cancelled recordings do not.
                    handled_elsewhere = True
                    if control:
                        song = control
                        continue
                    if repeat_quip(text):
                        clip = self.last_quip
                        if clip is None:
                            self.emit("info", "まだ独り言を話していません。")
                            continue
                        path, caption = recording(clip)
                        sound = path.read_bytes()
                        pcm = convert_voice(sound)
                        wav, song = sound, RepeatedQuip(clip)
                        if turn == self.turn:
                            self.emit("santa", caption)
                        continue
                    performance = None
                    melody = bell_notes_request(text)
                    tempo = bell_tempo(text)
                    if melody is not None:
                        if not melody:
                            self.emit("info", "ドからシまでの音名を4つ選んでね。例「ベルでドミソラを演奏して」")
                            continue
                        performance = Performance("手作りベル", melody, remember=True)
                    elif ensemble_request(text):
                        notes, hits = self.bell_notes, self.drum_hits
                        if not notes or not hits:
                            needed = "と".join(name for name, part in (("ベル作曲", notes), ("光のドラム", hits))
                                              if not part)
                            self.emit("info", f"まず「{needed}」を完成させてね。")
                            continue
                        performance = Performance("ベルとドラムの合奏", notes, hits=hits)
                    elif drum_replay(text):
                        hits = self.drum_hits
                        if not hits:
                            self.emit("info", "まず「光のドラム」で4回リズムを刻んでね。")
                            continue
                        performance = Performance("光のドラム", (), hits=hits)
                    elif (canon := bell_replay(text)) is not None or tempo is not None:
                        if tempo == 0:
                            self.emit("info", "ベルはテンポ40〜200で指定してね。")
                            continue
                        notes = self.bell_notes
                        if not notes:
                            self.emit("info", "まず「ベル作曲」で4音選んでね。")
                            continue
                        title = f"ベル　{tempo} BPM" if tempo else "ベルの輪唱" if canon else "手作りベル"
                        performance = Performance(title, notes, bool(canon), bpm=tempo or 120)
                    if performance is None:
                        performance = arrange(text, self.bell_notes, self.drum_hits, self.kept_bells)
                        if performance == "keep_bells":
                            song = performance
                            continue
                        if isinstance(performance, str):
                            self.emit("info", performance)
                            continue
                    if performance is not None:
                        sound = performance.render()
                        pcm = convert_voice(sound)
                        wav, song = sound, performance
                        if turn == self.turn:
                            self.emit("santa", f"♪ {song.title}")
                        continue
                    game = next((name for name, (_, test) in SENSOR_GAMES.items() if test(text)), None)
                    if game:
                        activities.memory = ""
                        song = game
                        continue
                    interval = interval_request(text)
                    if interval is not None:
                        song = interval
                        continue
                    pause = pause_seconds(text)
                    if pause is not None:
                        # Deliver the action with this turn's result, before
                        # the next queued question can advance the turn.
                        song = TimedPause(pause)
                        continue
                    status_question = asks_chatter_status(text)
                    mode = None if status_question else mode_request(text)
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
                    preview = songs.lyrics_preview(text)
                    if preview:
                        if turn == self.turn:
                            self.emit("santa", preview)
                        continue
                    description = call_response(previous, text) or songs.describe(text)
                    if asks_settings(text):
                        description = self.settings_report()
                    if asks_reaction_score(text):
                        description = self.reaction_report()
                    story_choice = brain.is_story_song_choice(text) is True
                    selection = None if description or story_choice else songs.choose(text)
                    if selection:
                        wav = Path(__file__).with_name("voices").joinpath(selection.stem + ".wav").read_bytes()
                        pcm = convert_voice(wav)
                        if turn != self.turn:
                            continue
                        song = selection
                        self.emit("santa", f"♪ {song.title}\n{song.lyrics}")
                        brain.remember(text, f"「{song.title}」を歌ったのだ！")
                        continue
                    self.emit("status", "考えているのだ…")
                    self.emit("detail", "返事が終わるまで少し待ってね。")
                    reply = description or (self.chatter_status() if status_question else activities.reply(text))
                    if reply is not None:
                        brain.remember(text, reply)
                    else:
                        handled_elsewhere = False
                        reply = brain.reply(text, context)
                        if turn == self.turn and brain.last_error:
                            self.emit("info", brain.last_error)
                    if turn != self.turn or self.stop.is_set():
                        continue
                    self.emit("santa", reply)
                    replied = time.perf_counter()
                    if self.speaker == "captions":
                        continue
                    self.emit("status", "返事の声を作っているのだ")
                    self.emit("detail", "文字の返事を先に表示しました。少し待ってね。")
                    speed = self.reply_speed
                    try:
                        if not url:
                            raise ConnectionError()
                        wav = synthesize(url, 3, reply, speed)
                    except OSError:
                        if self.stop.is_set():
                            return
                        self.emit("status", "声を準備し直しています")
                        stack.close()
                        url = stack.enter_context(engine(self.stop))
                        wav = synthesize(url, 3, reply, speed)
                    pcm = convert_voice(wav)
                except Exception as exc:
                    if turn == self.turn:
                        self.emit("info", f"もう一度試してね。{exc}")
                finally:
                    if replied is not None and turn == self.turn:
                        recognition = (f"{(recognized - started) * 1000:.0f}ms"
                                       if recognized is not None else "文字入力")
                        generation = (replied - (recognized if recognized is not None else started)) * 1000
                        synthesis = (f"{(time.perf_counter() - replied) * 1000:.0f}ms"
                                     if pcm is not None else "未完了" if self.speaker != "captions" else "字幕")
                        self.last_timing = (f"認識 {recognition}　返事作成 {generation:.0f}ms　"
                                            f"音声合成・変換 {synthesis}")
                    # A missed or unconfirmed utterance has not answered the prompt.
                    if awaiting_input and turn == self.turn and self.last_auto is None:
                        self.last_auto = previous
                    source = None
                    if handled_elsewhere:
                        brain.end_topic()
                    self.answers.put((turn, wav, pcm, song))

    def finish_game(self, result=""):
        if self.sensor_game:
            self.emit("game", (result, bool(result)))
        self.sensor_game = None
        self._game_hint = ""

    def score_game(self, won):
        game = self.sensor_game
        if isinstance(game, TiltSelector) or (isinstance(game, ClapGame) and not self.frame.mic):
            return
        wins, plays = self.game_record.get(game.title, (0, 0))
        self.game_record[game.title] = wins + int(won), plays + 1

    def game_report(self):
        if not self.game_record:
            return "まだゲームの記録はありません。"
        return "ゲームの記録（成功 / 挑戦）\n" + "\n".join(
            f"{title}　{wins} / {plays}回" for title, (wins, plays) in self.game_record.items())

    def retry_game(self):
        if not self.last_game:
            self.emit("info", "先にセンサーゲームを始めてね。")
        elif (self.busy or self.sensor_game or self.pending or self.manual_audio is not None
              or self.waiting_audio is not None or self.review_pending or self.phrases.active
              or self.tune_pending or (self.frame and (self.frame.playing or self.frame.tune))):
            self.emit("info", "今の操作が終わってからShift＋F3を押してね。")
        else:
            self.speak(None, None, self.last_game)

    def request(self, source):
        self.finish_game()
        self.retry_until = 0
        self.listen_until = 0
        if self.board:
            self.board.io.write(b"T")
        self.busy = True
        self.phrases.reset()
        self.turn += 1
        self.recognizing_turn = self.turn if isinstance(source, (bytes, Path)) else None
        if self.recognizing_turn is not None:
            self.voice_counts.submitted += 1
        context = self.frame.context() if self.frame else "本体は未接続。"
        self.jobs.put((self.turn, source, context, self.last_auto))
        self.last_auto = None
        self.emit("status", "聞き取っているのだ…" if self.recognizing_turn is not None else "考えているのだ…")

    def resume(self):
        self.busy = self.live = self.pc_talking = False
        if self.repeated_clip is not None:
            self.last_auto, self.repeated_clip = self.repeated_clip, None
            if self.last_auto in PROMPTS:
                self.listen_until = time.monotonic() + self.answer_wait
                self.auto_at = max(self.auto_at, self.listen_until)
        self.resume_at = time.monotonic() + .48
        self.auto_at = max(self.auto_at, time.monotonic() + 5)
        self.phrases.reset()
        if self.board:
            self.board.io.write(b"R")

    def replay_reply(self):
        if self.last_spoken is None:
            self.emit("info", "再生できる返事がまだありません。")
            return
        if (self.busy or self.pending or self.manual_audio is not None or
                self.waiting_audio is not None or self.tune_pending or self.sensor_game or
                self.phrases.active or (self.frame and (self.frame.tune or
                (self.frame.playing and not self.frame.automatic)))):
            self.emit("info", "聞き取りや再生が終わってからF7を押してね。")
            return
        self.make_room(5)
        self.turn += 1
        self.busy = True
        self.phrases.reset()
        self.speak(*self.last_spoken)

    def count_auto(self):
        if self.auto_remaining is None:
            return
        self.auto_remaining -= 1
        if not self.auto_remaining:
            self.auto_remaining = None
            self.auto = False
            self.emit("auto", False)
            self.emit("info", "指定した回数が終わったので自動おしゃべりを止めました。")
        else:
            self.emit("info", f"自動おしゃべりはあと{self.auto_remaining}回です。")

    def rehearse(self):
        clip = self.rotation.next_clip(self.auto_content)
        path, caption = recording(clip)
        self.turn += 1
        turn = self.turn
        self.busy = self.pc_talking = True
        self.emit("status", "PCでリハーサル中")
        self.emit("detail", "独り言と歌をPCで流します。Ctrl＋Bで次の再生を止めます。")
        self.emit("santa", caption)

        def play():
            result = RehearsalEnd(clip)
            try:
                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            except (OSError, RuntimeError) as exc:
                result = RehearsalEnd(clip, f"{path.name} を再生できません。{exc}")
            self.answers.put((turn, None, None, result))

        Thread(target=play, daemon=True).start()

    def speak(self, wav, pcm, song=None):
        if isinstance(song, RehearsalEnd):
            self.resume()
            if song.error:
                self.rehearsal = False
                self.emit("info", song.error + " PCリハーサルを止めました。")
            else:
                self.count_auto()
                self.last_auto = song.clip
                if song.clip in QUIPS:
                    self.last_quip = song.clip
                pause = self.answer_wait if song.clip in PROMPTS else 1.5
                self.auto_at = time.monotonic() + max(self.chatter_gap, pause)
            return
        if song == "keep_bells":
            self.kept_bells = self.bell_notes
            self.emit("info", "ベルを預かったよ。次の人も作ってね。")
            self.resume()
            return
        if isinstance(song, str) and song in SENSOR_GAMES:
            game_type, _ = SENSOR_GAMES[song]
            self.resume()
            if not self.board or not self.frame:
                self.emit("info", f"{game_type.title}はmicro:bitをUSBでつないでから遊んでね。")
            elif game_type is MagneticGame and not self.frame.flags & 32:
                self.emit("info", "磁場が測れません。磁気センサーが使える本体で試してね。")
            elif self.frame.tune or self.tune_pending or self.frame.playing:
                self.emit("info", "再生が終わってから、もう一度ゲームを始めてね。")
            else:
                self.sensor_game = game_type(time.monotonic())
                self.last_game = song
                self.emit("game", (game_type.title + "\n" + game_type.intro, False))
                self.last_auto = None
                self.emit("info", f"{game_type.title}！ {game_type.intro}")
            return
        if isinstance(song, Countdown):
            self.resume()
            if song.operation == "invalid":
                self.emit("info", "タイマーは1秒から60分までです。例「1分30秒のタイマー」")
                return
            if song.operation == "cancel":
                self.stop_timer()
                self.emit("info", "タイマーを解除しました。")
                return
            now = time.monotonic()
            if song.operation == "start":
                self.timer_paused = self.timer_left = None
                self.timer_end = now + song.seconds
            elif song.operation == "pause" and self.timer_end and self.timer_end > now:
                self.timer_paused = self.timer_end - now
                self.timer_end = self.timer_left = None
            elif song.operation == "resume" and self.timer_paused is not None:
                self.timer_end = now + self.timer_paused
                self.timer_paused = self.timer_left = None
            elif song.operation == "adjust":
                left = self.timer_paused if self.timer_paused is not None else (self.timer_end or now) - now
                if left > 0:
                    adjusted = left + song.seconds
                    if not 1 <= adjusted <= 3600:
                        self.emit("info", "残り時間が1秒〜60分の範囲を外れるので変更しません。")
                        return
                    if self.timer_paused is not None:
                        self.timer_paused = adjusted
                    else:
                        self.timer_end += song.seconds
            self.tick_timer()
            if self.timer_paused is not None:
                self.emit("info", f"タイマーは残り{self.timer_left}秒で一時停止中です。")
                return
            self.emit("info", f"タイマーはあと{self.timer_left}秒です。" if self.timer_left
                      else "タイマーは動いていません。")
            return
        if isinstance(song, ReplySpeed):
            self.resume()
            self.reply_speed = song.scale
            self.emit("info", f"次の返事から話す速さを「{song.label}」にします。")
            return
        if isinstance(song, AnswerWindow):
            self.resume()
            if song.seconds:
                self.answer_wait = song.seconds
                self.emit("info", f"独り言で質問したら{self.answer_wait}秒は返事を待ちます。")
            else:
                self.emit("info", "返事を待つ時間は2秒から30秒で指定してね。")
            return
        if isinstance(song, SpeechPause):
            self.resume()
            self.phrases.end_frames = song.frames
            self.emit("info", f"自動聞き取りは無音が約{song.frames / 50:g}秒続くと送信します。")
            return
        if isinstance(song, AutoCount):
            self.resume()
            if not song.count:
                self.emit("info", "自動おしゃべりは1回から20回までで指定してね。")
                return
            self.auto_remaining = song.count
            self.pause_until = 0
            self.auto = True
            self.emit("auto", True)
            self.emit("info", self.chatter_status())
            return
        if isinstance(song, SongFrequency):
            self.resume()
            if song.count < 0:
                self.emit("info", "独り言1〜10回ごとに指定してね。")
            else:
                self.rotation.set_frequency(song.count)
                gap = str(song.count) if song.count else "2〜3"
                self.emit("info", f"自動再生が両方のとき、独り言{gap}回ごとに歌います。")
            return
        if isinstance(song, AutoSelection):
            self.resume()
            self.auto_content = song.mode
            choice = "歌と独り言" if song.mode == "両方" else song.mode + "だけ"
            self.emit("info", f"自動再生は{choice}にしました。" + self.chatter_status())
            return
        if isinstance(song, ChatterInterval):
            self.resume()
            if song.minimum < 0:
                self.emit("info", "独り言の間隔は3秒から60秒までで指定してね。")
                return
            self.chatter_gap = song.minimum
            self.gap_until = time.monotonic() + self.chatter_gap
            self.emit("info", f"独り言は{self.chatter_gap}秒以上あけます。" if self.chatter_gap
                      else "独り言の間隔を元に戻しました。")
            return
        if isinstance(song, TimedPause):
            self.resume()
            self.pause_for(song.seconds)
            return
        if song in ("mimic", "reprise"):
            self.resume()
            self.tune_control(song, True)
            return
        if not wav or (not song and self.speaker == "captions"):
            self.resume()
            return
        if not song:
            self.last_spoken = (wav, pcm)
        if isinstance(song, Performance) and song.remember:
            self.bell_notes = song.notes
        if isinstance(song, RepeatedQuip):
            self.repeated_clip = song.clip
        self.emit("status", "♪ 歌っているのだ" if song else "おしゃべり中")
        if self.board and self.speaker in ("board", "captions") and pcm and len(pcm) <= 98304:
            if self.frame and self.frame.playing:
                self.answers.put((self.turn, wav, pcm, song))
                return
            self.emit("detail", f"micro:bit で「{song.title}」を歌います。" if song else "micro:bit から返事が流れます。")
            if song and self.board.songs and not isinstance(song, (Performance, RepeatedQuip)):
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
        if isinstance(song, Performance):
            self.emit("performance_wav", wav)

    def make_room(self, seconds):
        if self.board and self.board.chatter:
            self.board.io.write(b"X")
        self.auto_at = time.monotonic() + seconds

    def end_listen(self, submit=False):
        """Submit or discard one listening window, including its lead-in."""
        audio, self.manual_audio = self.manual_audio, None
        self.holding = False
        if audio is None:
            return
        self.emit("capture", False)
        self.manual_limit = 0
        self.listen_until = 0
        self.phrases.reset()
        if submit:
            # Match the eight 20 ms frames accepted by hearing._prepare.
            if len(audio) < 8 * 160 or not self.frame or not self.frame.mic:
                self.emit("info", "少し長めに話してから「話し終わった」を押してね。")
            elif not self.ready.is_set():
                # Keep a single explicit request in RAM while the models load.
                # Do not put the board into thinking mode during a cold start.
                self.waiting_audio = bytes(audio)
            elif self.can_hear:
                self.request(bytes(audio))
            else:
                self.emit("info", "音声認識を起動できませんでした。文字で話しかけてね。")

    def start_listen(self):
        if self.manual_audio is not None:
            self.end_listen(submit=True)
            return
        f = self.frame
        if not self.board or not f or not f.mic:
            self.emit("info", "本体をつないで、マイクをONにしてね。")
        elif self.ready.is_set() and not self.can_hear:
            self.emit("info", "音声認識を起動できませんでした。文字で話しかけてね。")
        elif self.waiting_audio is not None:
            self.emit("info", "さっきの声を受け付けました。準備が終わったら聞き取ります。")
        elif self.busy or self.pending or self.tune_pending or f.tune or (f.playing and not f.automatic):
            self.emit("info", "今の動作が終わったら、もう一度押してね。")
        else:
            self.make_room(8)
            self.listen_until = self.auto_at
            self.retry_until = 0
            self.manual_audio = self.phrases.take_lead()
            self.manual_limit = len(self.manual_audio) + 8 * 8000
            self.emit("capture", True)

    def cancel_listen(self):
        if self.recognizing_turn == self.turn:
            self.turn += 1
            self.recognizing_turn = None
            self.resume()
            self.emit("info", "音声認識を取り消しました。結果は使いません。")
            return
        if (self.manual_audio is None and self.waiting_audio is None
                and not self.phrases.active and not self.phrases.words):
            if self.review_pending:
                self.review_pending = False
                self.emit("info", "確認を終えました。下書きはそのままです。")
            return
        self.end_listen()
        self.phrases.reset()
        self.waiting_audio = None
        self.listen_until = 0
        now = time.monotonic()
        # Suppress the tail of a cancelled utterance only for automatic
        # detection. A second press of F8 should capture immediately.
        self.auto_listen_after = now + .48
        self.auto_at = now + 2.5
        self.emit("info", "聞き取りを取り消しました。")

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

    def pause_for(self, seconds):
        if not seconds:
            self.emit("info", "お休みは1秒から5分まででお願いね。")
        elif self.auto or self.pause_until:
            self.pause_until = time.monotonic() + seconds
            self.auto = False
            self.emit("auto", False)
            self.emit("info", f"自動おしゃべりを{seconds}秒お休みします。")
            self.make_room(seconds)
        else:
            self.emit("info", "自動おしゃべりはすでにOFFです。")

    def controls(self):
        while not self.commands.empty():
            key, value = self.commands.get_nowait()
            if self.sensor_game and key in ("clear", "listen", "hold", "mimic", "reprise", "stop", "cancel_listen"):
                if key == "cancel_listen":
                    self.emit("info", f"{self.sensor_game.title}をやめました。")
                self.finish_game()
            if key in ("clear", "mic", "text", "mimic", "reprise", "stop"):
                self.end_listen()
            if key in ("clear", "mic", "stop"):
                self.waiting_audio = None
            if key == "stop":
                self.stop.set()
                return
            if key == "clear":
                self.review_pending = False
                self.turn += 1
                self.recognizing_turn = None
                self.last_spoken = None
                self.pending.clear()
                self.stop_timer()
                self.reaction_score = (0, 0.0, None)
                self.game_record.clear()
                self.last_game = None
                self.bell_notes = ()
                self.kept_bells = ()
                self.cup_best = None
                self.drum_hits = ()
                self.last_timing = None
                self.voice_counts = VoiceCounts()
                self.emit("pending", 0)
                self.jobs.put((self.turn, None, "", None))
                self.last_auto = None
                self.last_quip = self.repeated_clip = None
                self.emit("cleared", None)
                self.make_room(5)
                self.resume()
            if key == "auto":
                self.pause_until = 0
                self.auto_remaining = None
                self.auto = bool(value)
                self.emit("auto", self.auto)
                if self.manual_audio is None:
                    self.listen_until = 0
                    self.make_room(1.1)
            if key == "listen":
                self.start_listen()
            if key == "voice_file":
                if not self.ready.is_set() or not self.can_hear:
                    self.emit("info", "音声認識の準備が必要です。準備に失敗したらF9で再試行してね。")
                elif (self.busy or self.pending or self.sensor_game or self.tune_pending or self.review_pending
                      or self.manual_audio is not None or self.waiting_audio is not None or self.phrases.active
                      or (self.frame and (self.frame.playing or self.frame.tune))):
                    self.emit("info", "再生や入力が終わってからCtrl＋Oを押してね。")
                elif value:
                    self.request(Path(value))
            if key == "sensitivity":
                self.phrases.sensitivity = (self.phrases.sensitivity + 1) % 3
                name = ("標準", "小声向け", "騒音向け")[self.phrases.sensitivity]
                self.emit("info", f"自動聞き取りの感度を「{name}」にしました。F6で切り替えます。")
            if key == "toggle_name":
                self.require_name = not self.require_name
                self.emit("info", "「サンタもん」と名前を呼んでから質問してね。F8なら名前は不要です。"
                          if self.require_name else "名前を呼ばなくても自動で聞き取ります。")
            if key == "rehearsal":
                self.rehearsal = not self.rehearsal
                self.emit("info", "未接続時のPCリハーサルをONにしました。自動おしゃべりの設定に従います。"
                          if self.rehearsal else "未接続時のPCリハーサルをOFFにしました。")
            if key == "auto_reason":
                reason = self.auto_blocker(time.monotonic())
                self.emit("info", "自動おしゃべり　" + (reason or "開始できます。"))
            if key == "timing":
                self.emit("info", self.last_timing or "返事の処理時間はまだありません。")
            if key == "voice_counts":
                self.emit("info", self.voice_counts.report())
            if key == "listening_report":
                self.emit("info", self.listening_report())
            if key == "game_record":
                self.emit("info", self.game_report())
            if key == "retry_game":
                self.retry_game()
            if key == "reload_hearing":
                if (not self.ready.is_set() or self.busy or self.manual_audio is not None
                        or self.waiting_audio is not None or self.phrases.active or self.pending):
                    self.emit("info", "準備や会話が終わってからF9を押してね。")
                else:
                    self.ready.clear()
                    self.phrases.reset()
                    self.emit("info", "音声認識を準備し直しています。")
                    self.jobs.put((self.turn, RELOAD_HEARING, "", None))
            if key == "toggle_review":
                self.review_audio = not self.review_audio
                if not self.review_audio:
                    self.review_pending = False
                self.emit("info", "音声の確認がONです。内容を確認してEnterで送信してね。"
                          if self.review_audio else "音声の確認はOFFです。聞き取り後にそのまま答えます。")
            if key == "toggle_manual":
                self.manual_only = not self.manual_only
                self.phrases.reset()
                self.retry_until = 0
                if self.manual_audio is None:
                    self.listen_until = 0
                self.emit("manual", self.manual_only)
                self.emit("info", "手動のみ。F8で話しかけてね。" if self.manual_only
                          else "自動の聞き取りを再開します。")
            if key == "hold":
                if value == "begin" and self.manual_audio is None:
                    self.start_listen()
                    self.holding = self.manual_audio is not None
                elif self.holding and value == "send":
                    self.end_listen(submit=True)
                elif self.holding and value == "cancel":
                    self.cancel_listen()
            if key == "replay_reply":
                self.replay_reply()
            if key == "cancel_listen":
                self.cancel_listen()
            if key == "typing":
                # Timestamp the keystroke, not the time the queue was read.
                self.typing_until = max(self.typing_until, value + 3)
            if key == "speaker":
                self.speaker = value
                if value == "captions":
                    self.last_spoken = None
                    self.emit("info", "返事は字幕で表示します。歌と自動おしゃべりは音が出ます。")
            if key in ("mimic", "reprise"):
                self.tune_control(key, value)
            if key == "mic" and self.board:
                self.make_room(1.5)
                self.board.io.write(b"U" if value else b"M")
                self.phrases.reset()
            if key == "text" and value.strip():
                self.review_pending = False
                self.pending.append(value.strip()[:220])
                self.emit("user", self.pending[-1])
                self.emit("pending", len(self.pending))
                self.make_room(5)
            if key == "drop_pending" and self.pending:
                removed = self.pending.pop()
                self.emit("pending", len(self.pending))
                self.emit("info", f"送信待ちから取り消しました。『{removed}』")

    def update(self, frame):
        now = time.monotonic()
        prev = self.frame
        # Firmware increments the 16-bit sample counter every 20 ms, even
        # when the USB transmitter is busy. PC scheduling delays alone
        # don't mean we lost audio. Allow normal counter wraparound.
        if prev and ((frame.seq - prev.seq) & 0xffff) > 33:
            self.phrases.reset()
            if self.manual_audio is not None:
                self.end_listen()
                self.listen_until = 0
                self.auto_listen_after = now + .48
                self.emit("info", "USBの音が途切れたため録音を破棄しました。F8でもう一度話してね。")
        self.frame = frame
        self.last_seen = now
        shaking = isinstance(self.sensor_game, ShakeGame) and frame.clip in ShakeGame.reactions
        if self.sensor_game and (frame.tune or self.tune_pending or (frame.playing and not shaking)):
            self.finish_game()
        if not frame.mic:
            self.waiting_audio = None
        if not frame.mic or frame.tune or self.tune_pending or (frame.playing and not frame.automatic):
            self.end_listen()
        if now - self.last_ui > .075:
            data = frame.panel(self.board.port)
            if 820 <= hypot(frame.x, frame.y, frame.z) <= 1180:
                data["tilt"] = round(degrees(atan2(hypot(frame.x, frame.y), abs(frame.z))))
            self.emit("board", data)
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
                self.interrupt_sent = False
                self.last_auto = frame.clip
                song = SONGS.get(frame.clip)
                if song:
                    self.emit("santa", f"♪ {song.title}\n{song.lyrics}")
                elif frame.clip in QUIPS:
                    self.last_quip = frame.clip
                    self.emit("santa", QUIPS[frame.clip])
            # There is no voice PCM during playback. The board reports a
            # residual level in the speaker gaps, held for 12 USB frames.
            # Stop once per clip so the next real microphone samples arrive.
            if (not self.manual_only and not self.interrupt_sent and frame.mic and self.can_hear and
                    self.ready.is_set() and not self.busy and self.auto and
                    frame.level > max(145, frame.threshold * .45)):
                self.interrupt_sent = True
                self.make_room(4)
        elif frame.playing:
            self.resume_at = now + .48
            self.auto_at = max(self.auto_at, now + 5)
            self.last_auto = None
        elif prev and prev.automatic:
            self.gap_until = now + self.chatter_gap
            # Start listening on the first clean mic frame. An incomplete
            # clip indicates a voice, handling the board, or an explicit stop.
            self.resume_at = now + .02
            if frame.done == prev.done:
                self.auto_at = max(self.auto_at, now + 4)
                self.listen_until = max(self.listen_until, now + 4)
            else:
                self.count_auto()
                question = prev.clip in PROMPTS
                if frame.mic and self.can_hear and not self.manual_only:
                    pause = self.answer_wait if question else 2.5
                    # A reply just after our question can be only a word.
                    self.listen_until = max(self.listen_until, now + pause)
                else:
                    # Even with the mic off, leave time for a typed reply or F8.
                    pause = self.answer_wait if question else random.uniform(.85, 1.5)
                self.auto_at = max(self.auto_at, now + pause)
        if prev and prev.mic != frame.mic:
            self.auto_at = max(self.auto_at, now + 1.5)
        if self.live:
            if frame.playing:
                self.started_live = True
            elif self.started_live or now > self.live_until:
                self.resume()
        # F8 is an explicit request. Only automatic recognition needs the
        # post-playback delay that prevents the board hearing itself.
        if (self.busy or not frame.mic or frame.playing or
                (self.manual_audio is None and now < self.resume_at)):
            self.phrases.reset()
            return
        # Only the explicit button bypasses the automatic speech detector.
        # Never send placeholder audio from playback or board processing.
        if self.manual_audio is not None:
            if not frame.flags & 8:
                self.manual_audio.extend(frame.audio)
            if now >= self.listen_until or len(self.manual_audio) >= self.manual_limit:
                self.end_listen(submit=True)
            return
        if frame.flags & 8:
            # Thinking frames contain padding, not microphone samples.
            self.phrases.reset()
            return
        if isinstance(self.sensor_game, ClapGame):
            # Let the game consume the level meter without giving the same
            # claps to speech recognition as an utterance.
            return
        if (self.review_pending or self.manual_only or not self.ready.is_set()
                or not self.can_hear or self.waiting_audio is not None
                or now < self.auto_listen_after):
            return
        try:
            audio = self.phrases.feed(frame, now < max(self.listen_until, self.retry_until))
        except Exception as exc:
            if self.phrases.detector is None:
                raise
            self.phrases.detector = None
            self.phrases.reset()
            self.emit("info", f"音量での声の検出に切り替えました。{exc}")
            return
        if audio:
            self.request(AddressedAudio(audio) if self.require_name else audio)

    def play_sensor_game(self, now):
        game = self.sensor_game
        if now >= game.deadline:
            self.score_game(False)
            self.finish_game(f"{game.title}\n時間切れ！")
            self.emit("info", f"時間切れ！ 「{game.title}」でまた遊んでね。")
            self.auto_at = max(self.auto_at, now + 3)
            return
        if (now - self.last_seen < .15 and not self.frame.flags & 8 and
                game.sample(self.last_seen, self.frame) and not self.phrases.active):
            if isinstance(game, TiltSelector):
                self.finish_game(game.success)
                self.request(f"{game.choice.title}を歌って！")
                return
            self.score_game(True)
            if isinstance(game, Cup):
                if self.cup_best is None:
                    game.success += "　初完走！"
                else:
                    diff = game.elapsed - self.cup_best
                    game.success += f"　ベスト比 {diff:+.2f}秒"
                    if diff < 0:
                        game.success += "　新記録！"
                if self.cup_best is None or game.elapsed < self.cup_best:
                    self.cup_best = game.elapsed
            if isinstance(game, LightDrums):
                self.drum_hits = game.offsets
                self.finish_game(game.success)
                self.emit("santa", game.success)
                self.request(Performance(game.title, (), hits=game.offsets))
                return
            if isinstance(game, BellComposer):
                self.bell_notes = game.melody
                self.finish_game(game.success)
                self.emit("santa", game.success)
                self.request(Performance("手作りベル", game.melody))
                return
            if isinstance(game, ReactionGame):
                elapsed = game.last_sample - game.cue_at
                count, total, best = self.reaction_score
                self.reaction_score = count + 1, total + elapsed, min(best, elapsed) if count else elapsed
                self.emit("info", self.reaction_report())
            self.emit("info", f"{game.success} 成功のごほうびに一曲歌うのだ！")
            self.finish_game(game.success)
            self.request(f"{game.title}成功！ 歌って！")
            return
        if getattr(game, "failed", ""):
            self.score_game(False)
            self.emit("info", game.failed)
            self.finish_game(game.failed)
            self.auto_at = max(self.auto_at, now + 3)
            return
        title = game.title
        if not getattr(game, "hide_remaining_time", False):
            title += f"　あと{ceil(game.deadline - now)}秒"
        detail = game.hint + "　Escで終了"
        if self.status != title or self._game_hint != detail:
            self._game_hint = detail
            self.emit("game", (title + "\n" + game.hint, False))
            self.emit("status", title)
            self.emit("detail", detail)

    def stop_timer(self):
        self.timer_end = self.timer_left = self.timer_paused = None
        self.emit("timer", "")

    def tick_timer(self):
        if self.timer_end is None and self.timer_paused is None:
            return
        paused = self.timer_paused is not None
        left = ceil(self.timer_paused if paused else self.timer_end - time.monotonic())
        if left <= 0:
            self.stop_timer()
            self.emit("timer_finished", None)
            self.emit("info", "タイマー終了！ 時間になりました。")
        elif left != self.timer_left:
            self.timer_left = left
            label = "一時停止" if paused else "残り"
            self.emit("timer", f"{label} {left // 60:02d}:{left % 60:02d}")

    def idle(self):
        self.tick_timer()
        if self.pause_until and time.monotonic() >= self.pause_until:
            self.pause_until = 0
            self.auto = True
            self.emit("auto", True)
            self.emit("info", "お休みが終わりました。自動おしゃべりを再開します。")
        if self.busy or self.tune_pending or (self.frame and self.frame.tune):
            return
        # The board already has the quips and songs. Only a conversation
        # needs the PC's speech engines, which can take a while to load.
        ready = self.ready.is_set()
        if self.waiting_audio is not None:
            if not ready:
                if self.status != "声を受け付けたのだ":
                    self.emit("status", "声を受け付けたのだ")
                    self.emit("detail", "準備が終わったら自動で聞き取ります。Escで取り消せます。")
                return
            audio, self.waiting_audio = self.waiting_audio, None
            if self.can_hear and self.board and self.frame and self.frame.mic:
                self.request(audio)
            else:
                self.emit("info", "聞き取れませんでした。マイクと音声認識の状態を確認してね。")
            return
        if self.pending:
            if ready:
                # The board may disappear while sending the thinking cue.
                # Keep the text queued until a worker has actually accepted it.
                self.request(self.pending[0])
                self.pending.popleft()
                self.emit("pending", len(self.pending))
            return
        now = time.monotonic()
        if self.sensor_game:
            self.play_sensor_game(now)
            return
        can_listen = bool(self.frame and self.frame.mic and ready and self.can_hear)
        if not self.board or not self.frame:
            title, detail = "本体を待っているのだ", "USB で接続すると自動でつながります。文字入力も使えます。"
            if self.rehearsal and not self.board and self.auto:
                if not self.auto_blocker(now):
                    self.rehearse()
                    return
                title, detail = "PCリハーサル", "次の再生を待っています。Ctrl＋Bで終了します。"
        elif self.frame.automatic:
            title = "♪ 勝手に歌っちゃうのだ" if self.frame.clip in SONGS else "ねえねえ、かまってほしいのだ！"
            if not ready and self.frame.mic:
                detail = "準備中も「今は聞いて」を押すと、8秒まで話せます。"
            elif can_listen and self.manual_only:
                detail = "聞き取りは手動のみです。F8で話しかけてね。"
            elif can_listen:
                detail = "話しかけると途中で止まって聞きます。画面の「今は聞いて」でも止められます。"
            elif not self.frame.mic:
                detail = "マイクはOFFです。独り言と歌を止めるには「自動おしゃべり」をOFFにしてね。"
            else:
                detail = "音声認識を開始できませんでした。文字で話しかけてね。"
        elif self.frame.playing:
            title, detail = "おしゃべり中", "声が止まってから、話しかけてね。"
        elif self.manual_audio is not None:
            left = max(0, ceil(self.listen_until - now))
            title = "今、聞いているのだ！"
            detail = f"残り{left}秒　話し終わったらF8かボタンで送信。Escで取り消せます。"
            if self.holding:
                detail = f"残り{left}秒　F8を離すと送信します。Escで取り消せます。"
        elif self.review_pending:
            title, detail = "音声入力の確認中", "Enterで送信、Escで下書きを残して聞き取りに戻ります。"
        elif self.phrases.words:
            self.retry_until = 0
            title, detail = "聞いているのだ", "話し終わったら、ひと呼吸おいてね。"
        elif can_listen and now < self.retry_until:
            title, detail = "もう一度言ってほしいのだ", self.retry_hint
        elif now < self.listen_until:
            if can_listen:
                title, detail = "なになに？ 聞いてるのだ！", "本体のマイクに向かって話しかけてね。"
            else:
                title, detail = "自動おしゃべりを一時停止中", "声の聞き取りはお休み中です。文字で話しかけてね。"
        elif self.pause_until:
            left = max(1, ceil(self.pause_until - now))
            title = f"自動おしゃべりはあと{left}秒お休み"
            detail = "質問や歌のリクエストはいつでもどうぞ。ONで今すぐ再開できます。"
        elif self.auto and not self.board.chatter:
            title, detail = "本体の更新が必要です", "自動おしゃべりには最新版の zunda-santa-v2.hex を使ってね。"
        elif self.auto and not self.frame.mic and not self.board.auto_muted:
            title, detail = "自動おしゃべりを一時停止中", "この本体でマイクOFFのまま話すには、最新版のHEXに更新してね。"
        elif self.auto and self.board.chatter:
            if not self.frame.mic:
                title, detail = "次は何を話そうかな？", "マイクOFFのまま、独り言と歌を続けます。"
            elif not ready:
                title, detail = "音声認識を準備中", "準備中も「今は聞いて」を押すと、8秒まで話せます。"
            elif not can_listen:
                title, detail = "自動おしゃべり中", "声の聞き取りがお休みの間も、独り言と歌を続けます。"
            else:
                title, detail = "話しかけてみてね", "本体のマイクから10〜20cmで、「ねえ、サンタもん」と呼んでみてね。"
            if not self.auto_blocker(now):
                # Give early syllables a chance to trigger the detector before
                # playback mutes the mic. A steady hum gets only one extension.
                if (not self.manual_only and can_listen and self.frame.level > max(105, self.frame.threshold * .5)
                        and self.guarded_auto_at != self.auto_at):
                    self.auto_at = now + .32
                    self.guarded_auto_at = self.auto_at
                else:
                    self.board.start_auto(self.rotation.next_clip(self.auto_content))
                    self.auto_at = now + .7
                    self.guarded_auto_at = None
        elif not ready:
            title, detail = "音声認識を準備中", "準備中も「今は聞いて」を押すと、8秒まで話せます。"
        elif not can_listen:
            title, detail = "文字でお話ししよう", "音声認識はお休み中です。下の入力欄からどうぞ。"
        else:
            title, detail = "話しかけてみてね", "本体のマイクで聞きます。音声はこのPC内で処理し、保存しません。"
        if self.manual_only and can_listen and title == "話しかけてみてね":
            title, detail = "聞き取りは手動のみ", "F8で質問します。Ctrl＋Lで自動の聞き取りに戻ります。"
        if title != self.status or detail != getattr(self, "_idle_detail", None):
            self._idle_detail = detail
            self.emit("status", title)
            self.emit("detail", detail)

    def disconnect(self):
        self.finish_game()
        self.repeated_clip = None
        self.end_listen()
        self.waiting_audio = None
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
    if "--manual-listen" in sys.argv:
        chat.manual_only = True
        chat.emit("manual", True)
    if "--pc-speaker" in sys.argv:
        chat.speaker = "pc"
        chat.emit("speaker", chat.speaker)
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
