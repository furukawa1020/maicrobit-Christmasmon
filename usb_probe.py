"""会話画面を閉じてから本体の機能を照会します。複数台の場合は SANTA_PORT を指定してください。"""

import argparse
import math
from contextlib import closing
from statistics import median
import time
from types import SimpleNamespace

import serial

from board import Board, MODELS, NAMES, REPORT_LIMIT, microbit_devices, parse_report, selected_port
from play_requests import BalanceGame, LightGame


def _report_once(stream, command, identities):
    stream.reset_input_buffer()
    if stream.write(command) != 1:
        raise OSError("照会を送信できません。USB接続を確認してください。")
    line = stream.read_until(b"\n", size=REPORT_LIMIT)
    return parse_report(line, identities)


def query(stream, command=b"?", identities=MODELS):
    """Request one bounded text report without enabling microphone streaming."""
    for _ in range(2):
        report = _report_once(stream, command, identities)
        if report is not None:
            model, data = report
            return model.decode("ascii"), data
    raise OSError("応答を確認できません。会話画面を閉じ、USB接続と本体のHEXを確認してください。")


def latency(stream):
    """Measure the host-side round trip. Do not conceal unreliable links with retries."""
    attempts = 10
    elapsed = []
    for index in range(attempts):
        if index:
            time.sleep(.05)
        start = time.monotonic()
        if _report_once(stream, b"?", MODELS) is not None:
            elapsed.append((time.monotonic() - start) * 1000)
    lost = attempts - len(elapsed)
    summary = f"状態照会の成功 {len(elapsed)}/{attempts} 回、欠落または不正な応答 {lost} 回。"
    if elapsed:
        summary += f"応答時間の中央値 {median(elapsed):.1f} ミリ秒、最大 {max(elapsed):.1f} ミリ秒。"
    if lost:
        return False, summary + "USB接続と本体のHEXを確認し、再測定してください。"
    return True, summary


def _stream_levels(levels, peak):
    if not levels:
        return ""
    ordered = sorted(levels)
    quiet = ordered[(len(ordered)-1)//10]
    loud = ordered[9*(len(ordered)-1)//10]

    def db(level):
        return f"{20 * math.log10(level / 32768):.1f}dBFS" if level else "無音"

    report = f"実効値の下位10%点 {db(quiet)}、上位10%点 {db(loud)}。"
    if peak:
        report += f"最大振幅から上限までの余裕 {20*math.log10(32768/peak):.1f}dB。"
    if 0 < max(ordered) < 40:
        report += "音声入力がとても小さいため、マイクの近くで話してください。"
    return report


def microphone_stream(port):
    """Check for moving samples even when packet sequence numbers progress."""
    from audio_check import _expand

    levels = tuple(_expand(code) for code in range(256))
    volume = []
    peak = 0
    clipped = longest_clip = 0
    previous = None
    print("本体に向かって約3秒話してください。音声は保存しません。", flush=True)
    received = usable = varying = changes = 0
    last_signal = None
    with closing(Board(port)) as board:
        deadline = time.monotonic() + 5
        while received < 150 and time.monotonic() < deadline:
            frame = board.read()
            if frame is None:
                continue
            received += 1
            if not frame.mic:
                return False, "マイクがOFFです。マイクをONにして再測定してください。"
            # link.h replaces the audio with silence or a score in these modes.
            if frame.playing or frame.tune or frame.flags & 8:
                clipped = 0
                continue
            usable += 1
            if previous is not None and (frame.seq - previous) % 65536 != 1:
                clipped = 0
            previous = frame.seq
            pcm = [levels[code] for code in frame.audio]
            mean = sum(pcm) / len(pcm)
            volume.append(math.sqrt(sum((v-mean)**2 for v in pcm) / len(pcm)))
            peak = max(peak, max(map(abs, pcm)))
            # Same threshold as hearing._sustained_clipping: both polarities,
            # at least 5% full-scale samples in each of five 20 ms packets.
            if min(pcm) < 0 < max(pcm) and pcm.count(levels[0]) + pcm.count(levels[128]) >= 8:
                clipped += 1
                longest_clip = max(longest_clip, clipped)
            else:
                clipped = 0
            # Both signs of zero in mu-law represent the same silence.
            samples = frame.audio.replace(b"\x7f", b"\xff")
            if min(samples) == max(samples):
                continue
            varying += 1
            if last_signal is not None and samples != last_signal:
                changes += 1
            last_signal = samples
    summary = f"受信 {received}、マイク有効 {usable}、波形あり {varying} フレーム、波形の変化 {changes} 回。"
    summary += _stream_levels(volume, peak)
    if received < 150:
        return False, summary + "時間切れです。--stream でUSB通信を確認してください。"
    if usable < 25:
        return False, summary + "再生中や応答中の時間が長いため、終了後に再測定してください。"
    if longest_clip >= 5:
        return False, summary + f"約{20 * longest_clip}ミリ秒連続で音割れの兆候があります。本体から少し離れて話してください。"
    if not varying:
        return False, summary + "無音または固定値です。本体の近くで声を出して再測定してください。"
    if varying >= 3 and not changes:
        return False, summary + "同じ波形の繰り返しです。本体を接続し直して再測定してください。"
    if changes < 2:
        return False, summary + "波形の変化が少なすぎます。少し長く話して再測定してください。"
    return True, summary + "マイクの入力が変化しています。声の大きさは --mic で確認できます。"


def stream_quality(port):
    """Count gaps in the chat protocol. Do not retain audio or inspect samples."""
    print("会話用の通信を約3秒間確認します。マイクがオンなら音声も届きますが保存しません。", flush=True)
    target = 150
    received = missed = longest = 0
    stalls = 0
    intervals_us = []
    longest_interval = 0.0
    last_arrival = None
    previous = None
    with closing(Board(port)) as board:
        # Measure only candidates rejected during this run. Noise outside
        # a complete sync-prefixed candidate does not count as a frame.
        board.damaged_frames = 0
        deadline = time.monotonic() + 5
        while received < target and time.monotonic() < deadline:
            frame = board.read()
            if frame is None:
                continue
            arrival = time.perf_counter()
            if previous is not None:
                delta = (frame.seq - previous) & 0xffff
                # At 50 frames per second, a larger jump than this entire
                # measurement cannot represent normal forward progress.
                if not 1 <= delta <= 250:
                    return False, "連番が重複または不連続です。本体の再起動やUSB接続を確認してください。"
                missed += delta - 1
                longest = max(longest, delta - 1)
                # Chat stops starting auto clips and sampling games once
                # its latest frame is 150 ms old, even if no data is lost.
                elapsed = arrival - last_arrival
                intervals_us.append(round(elapsed * 1_000_000))
                longest_interval = max(longest_interval, elapsed)
                stalls += elapsed >= .15
            last_arrival = arrival
            previous = frame.seq
            received += 1
    summary = (f"受信 {received}/{target} フレーム、連番の欠落 {missed}、"
               f"ヘッダーかチェックサムの異常 {board.damaged_frames} 件、"
               f"最長の連続欠落 {longest} フレーム（約 {20 * longest} ミリ秒）。"
               f"受信間隔の最大 {longest_interval * 1000:.0f} ミリ秒、150ミリ秒以上 {stalls} 回。")
    if intervals_us:
        intervals_us.sort()
        # Nearest rank, including when only one interval was observed.
        p95 = intervals_us[(95 * len(intervals_us) - 1) // 100]
        slow = sum(t > 40000 for t in intervals_us)
        summary += (f"受信間隔の中央値 {median(intervals_us) / 1000:.1f} ミリ秒、"
                    f"95%点 {p95 / 1000:.1f} ミリ秒、40ミリ秒超 {slow} 回。")
    if received < target:
        return False, summary + "時間切れです。接続を確認して再測定してください。"
    if missed:
        return False, summary + "本体の送信やUSB通信が途切れています。"
    if board.damaged_frames:
        return False, summary + "同期後に破損したデータを検出しました。USB接続を確認してください。"
    if stalls:
        return False, summary + "連番は届いていますが受信が遅れています。PCの負荷を下げて再測定してください。"
    return True, summary


def features(stream):
    model, data = query(stream)
    current = model == "SANTAMON4"
    tune = current and data.get("tune") == "1"
    muted = current and data.get("auto_mute") == "1"
    summary = (f"{model}　鼻歌のまね {'対応' if tune else '非対応'}、"
               f"マイクOFF中の自動おしゃべり {'対応' if muted else '非対応'}。")
    if not (tune and muted):
        return False, summary + "必要なら最新版の zunda-santa-v2.hex を入れてください。"
    return True, summary


def microphone(stream):
    print("まず約1秒間、静かにしてください。環境音の音量だけを測ります。", flush=True)
    quiet = []
    samples = []
    playing = 0
    saturation = []
    for index in range(35):
        if index == 10:
            if len(quiet) < 5:
                return False, "再生中またはマイクの準備中です。本体の音声が止まってから再測定してください。"
            print("今から約3秒間、基板から10〜20cmの距離で話してください。音声は録音しません。", flush=True)
        if index:
            time.sleep(.1)
        model, data = query(stream)
        if model != "SANTAMON4" or data.get("mic") not in ("0", "1"):
            return False, "マイク状態を確認できません。最新版のHEXを確認してください。"
        if data["mic"] == "0":
            return False, "マイクはOFFです。AとBを約1.3秒長押ししてオンにしてください。"
        try:
            clip = int(data["clip"])
            level, threshold = map(int, data["lvl"].split("/"))
            # mic.h counts clipped PCM samples in a single 160-sample frame.
            clipped = int(data.get("sat", "0"))
            if (not 0 <= clip < len(NAMES) or min(level, threshold) < 0
                    or not 0 <= clipped <= 160):
                raise ValueError
        except (ValueError, KeyError):
            return False, "本体の音量情報を読み取れません。USB接続とHEXを確認してください。"
        if clip != len(NAMES) - 1:
            playing += 1
        elif threshold:
            if index < 10:
                quiet.append(level)
            else:
                samples.append((level, threshold))
                if "sat" in data:
                    saturation.append(clipped)
    if len(samples) < 3:
        return False, "再生中またはマイクの準備中です。本体の音声が止まってから再測定してください。"
    floor = median(quiet)
    peak, threshold = max(samples)
    # Require a rise over both the board's changing threshold and the ambient level.
    hits = sum(level > max(limit, 1.6 * floor) for level, limit in samples)
    summary = (f"マイクON。環境音の中央値 {floor:g}、最大音量 {peak}（その時のしきい値 {threshold}）。"
               f"環境音の1.6倍としきい値の両方を超えた回数 {hits}/{len(samples)}。"
               f"再生中の {playing} 回を除外。")
    if saturation:
        distorted = sum(count > 0 for count in saturation)
        summary += f"音割れの兆候 {distorted}/{len(saturation)} 回（最大 {max(saturation)}/160 サンプル）。"
        if distorted >= 2:
            return False, summary + "音が繰り返し振り切れています。基板から少し離れて話してください。"
    if hits >= 2:
        return True, summary + "入力を検出しました。音声認識は別に確認してください。"
    if hits == 1:
        return False, summary + "単発の音です。少し長めに話して再測定してください。"
    if any(level > limit for level, limit in samples):
        return False, summary + "環境音との差が小さいため、静かな場所で再測定してください。"
    return False, summary + "静かな場所でマイクに近づいて再測定してください。"


def melody(stream):
    # Query a previous result. Starting the 'D' test would overwrite the user's score.
    _, data = query(stream, b"i", (b"MELODY",))
    try:
        phase = int(data["phase"])
        result = int(data["test"])
        peak, render = int(data["max_us"]), int(data["render_us"])
        notes = [int(note) for note in data["notes"].split(",")] if data["notes"] else []
        if (phase not in range(4) or result not in (-1, 0, 1) or min(peak, render) < 0
                or any(key not in range(40, 85) for key in notes)):
            raise ValueError
    except (KeyError, ValueError):
        return False, "無音テストの結果を読み取れません。最新版のHEXを確認してください。"
    if phase:
        return False, "鼻歌の処理中です。数秒待ってもう一度照会してください。"
    if not result:
        return False, "無音テストの結果がありません。READMEの実機テスト手順を確認してください。"
    summary = f"最長処理時間は採譜 {peak} マイクロ秒、合成 {render} マイクロ秒。"
    if result == 1 and notes == [55, 59, 62, 67]:
        return True, "無音テストの4音が一致しました。" + summary
    return False, f"無音テスト失敗。test={result}、期待値 [55, 59, 62, 67]、実測 {notes}。" + summary


def light(stream):
    """Let the game own the timing, including recovery after a USB stall."""
    game = LightGame(time.monotonic())
    print(f"明るさゲームの練習。{game.hint}目安は55以上です。", flush=True)
    while True:
        _, data = query(stream)
        try:
            value = int(data["light"])
            if not 0 <= value <= 255:
                raise ValueError
        except (KeyError, ValueError):
            return False, "明るさを読み取れません。USB接続とHEXを確認してください。"
        now = time.monotonic()
        reading = f"明るさ {value}/255。"
        if now >= game.deadline:
            return False, f"時間切れです。{reading}{game.hint}"
        previous = game.reference, game.covered
        if game.sample(now, SimpleNamespace(light=value)):
            return True, f"遮光と明るさの復帰を確認しました。{reading}"
        if previous != (game.reference, game.covered):
            if game.covered:
                target = f"目安は {game.reference * .65:g} 以上です。"
            elif game.reference:
                target = f"目安は {game.reference * .25:g} 以下を0.3秒です。"
            else:
                target = "目安は55以上です。"
            print(f"{reading}{game.hint}{target}", flush=True)
        time.sleep(.1)


def touch(stream):
    """Read the firmware's debounced logo state without sending any action command."""
    steps = ((0, "ロゴから指を離してください。"), (1, "ロゴに指を置いてください。"),
             (0, "もう一度ロゴから指を離してください。"))
    for index, (target, hint) in enumerate(steps, 1):
        print(f"{index}/3　{hint}", flush=True)
        deadline = time.monotonic() + 5
        matches = 0
        while True:
            _, data = query(stream)
            try:
                state, times = data["touch"].split(",")
                measured, base = map(int, times.split("/"))
                if state not in ("0", "1") or min(measured, base) < 0:
                    raise ValueError
            except (KeyError, ValueError):
                return False, "ロゴの接触情報を読み取れません。USB接続とHEXを確認してください。"
            detail = f"計測 {measured} マイクロ秒、基準 {base} マイクロ秒。"
            if time.monotonic() >= deadline:
                return False, f"{index}/3 で時間切れです。{detail}{hint}"
            matches = matches + 1 if int(state) == target else 0
            if matches >= 2:
                print(detail, flush=True)
                break
            time.sleep(.1)
    return True, "ロゴへの接触と指を離した後の復帰を確認しました。"


def _vector(data, key, limit):
    values = tuple(map(int, data[key].split(",")))
    if len(values) != 3 or any(abs(v) > limit for v in values):
        raise ValueError
    return values


def magnet(stream):
    """Approximate the per-axis delta in extra.h from successive reports."""
    print("本体を置き、磁石を近づけたり離したりしてください。約8秒間測ります。", flush=True)
    deadline = time.monotonic() + 8
    previous = None
    peak, axis = 0, ""
    while True:
        _, data = query(stream)
        try:
            # Signed 16-bit readings converted at 0.15 microtesla per unit.
            current = _vector(data, "mag", 4915)
        except (KeyError, ValueError):
            return False, "3軸の磁場を読み取れません。USB接続とHEXを確認してください。"
        now = time.monotonic()
        if now >= deadline:
            break
        # Ignore absent sensors and long USB stalls. The firmware samples at
        # 100 ms intervals and triggers on a change strictly greater than 135.
        if previous and any(current) and now - measured <= .2:
            for name, value, last in zip("XYZ", current, previous):
                if abs(value - last) > peak:
                    peak, axis = abs(value - last), name
            if peak > 135:
                return True, (f"最大変化は{axis}軸で {peak} µT。磁石の魔法の目安（135 µT超）に届きました。"
                              "実際の発動は本体の計測時刻と再生状態にもよります。")
        previous = current if any(current) else None
        measured = now
        time.sleep(.08)
    if not peak:
        return False, "磁場が変化しません。本体の磁気センサーと磁石の動きを確認してください。"
    return False, f"最大変化は{axis}軸で {peak} µT。135 µTを超えるように少し速く動かしてください。"


def _gravity_direction(values):
    axis = max(range(3), key=lambda i: abs(values[i]))
    if not 820 <= abs(values[axis]) <= 1180:
        return None
    if any(abs(v) > 250 for i, v in enumerate(values) if i != axis):
        return None
    return "XYZ"[axis] + ("+" if values[axis] > 0 else "-")


def axes(stream):
    """Verify each polarity of all three accelerometer channels under gravity."""
    pending = [axis + sign for axis in "XYZ" for sign in "+-"]
    print("表、裏、左右の側面、上下の側面を順不同で下に向け、各姿勢で少し止めてください。", flush=True)
    deadline = time.monotonic() + 30
    history = []
    while pending:
        _, data = query(stream)
        try:
            if int(data["id"]) not in (0x33, 0xC7):
                return False, "加速度センサーを検出できません。"
            values = _vector(data, "mg", 4096)
        except (KeyError, ValueError):
            return False, "3軸の加速度を読み取れません。USB接続とHEXを確認してください。"
        now = time.monotonic()
        if now >= deadline:
            return False, "時間切れです。未確認の方向は " + "、".join(pending) + " です。"
        direction = _gravity_direction(values)
        if direction not in pending:
            history.clear()
        else:
            if history and (now - previous > .25 or direction != _gravity_direction(history[-1])):
                history.clear()
            history.append(values)
            history = history[-3:]
            if len(history) == 3 and all(max(v) - min(v) <= 100 for v in zip(*history)):
                pending.remove(direction)
                print(f"{6-len(pending)}/6　{direction} を確認。加速度 {values} mg。", flush=True)
                history.clear()
        previous = now
        if pending:
            time.sleep(.1)
    return True, "加速度センサーの6方向をすべて確認しました。"


def balance(stream):
    """Use the game's real thresholds, dwell times and deadline with read-only reports."""
    game = BalanceGame(time.monotonic())
    print(f"バランスゲームの練習。{game.hint}", flush=True)
    while time.monotonic() < game.deadline:
        _, data = query(stream)
        try:
            if int(data["id"]) not in (0x33, 0xC7):  # sensor.h LSM_ID and FXOS_ID
                return False, "加速度センサーを検出できません。本体の電源を入れ直してください。"
            x, y, z = map(int, data["mg"].split(","))
        except (ValueError, KeyError):
            return False, "3軸の加速度を読み取れません。USB接続とHEXを確認してください。"
        now = time.monotonic()
        if now >= game.deadline:
            break
        step = game.step
        if game.sample(now, SimpleNamespace(x=x, y=y, z=z)):
            return True, "水平、傾き、水平の3姿勢を確認しました。"
        if game.step != step:
            print(game.hint, flush=True)
        time.sleep(.08)
    return False, f"時間切れです。次の姿勢を練習してください。{game.hint}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check-wav", metavar="WAV", help="本体をつながずに転送量と再生時間を確認します。")
    modes.add_argument("--check-mic-wav", metavar="WAV",
                       help="10秒以内のWAVで、本体マイクから認識に渡すまでの変換を試します。")
    modes.add_argument("--play", metavar="WAV", help="短いWAVを本体で1回再生します。会話画面は閉じてください。")
    modes.add_argument("--replay-midi", metavar="FILE.mid",
                       help="本体の鼻歌をスピーカーで再演し、原譜を新しいMIDIファイルに保存します。")
    modes.add_argument("--replay-wav", metavar="FILE.wav",
                       help="本体の鼻歌をスピーカーで再演し、原譜から合成した音を新しいWAVに保存します。")
    modes.add_argument("--replay-csv", metavar="FILE.csv",
                       help="本体の鼻歌をスピーカーで再演し、原譜の音名と時刻を新しいCSVに保存します。")
    modes.add_argument("--list", action="store_true", dest="list_boards",
                       help="V2候補のポート名と SANTA_SERIAL 用の識別番号を表示します。")
    modes.add_argument("--latency", action="store_const", const=latency, dest="probe",
                       help="USBの状態照会を10回試して応答の欠落と待ち時間を調べます。")
    modes.add_argument("--mic-stream", action="store_true",
                       help="会話用USBのマイク音声が変化するか確認します。音声は保存しません。")
    modes.add_argument("--stream", action="store_true",
                       help="会話用に150フレームを受信し連番の欠落を調べます。マイク音声は保存しません。")
    modes.add_argument("--light", action="store_const", const=light, dest="probe",
                       help="明るさゲームの遮光と復帰を会場の照明で練習します。")
    modes.add_argument("--magnet", action="store_const", const=magnet, dest="probe",
                       help="磁石の魔法に必要な磁場の変化量を練習します。")
    modes.add_argument("--touch", action="store_const", const=touch, dest="probe",
                       help="ロゴに触れたときと指を離したときの反応を確認します。")
    modes.add_argument("--balance", action="store_const", const=balance, dest="probe",
                       help="水平、傾き、水平の3姿勢を実際のゲーム判定で練習します。")
    modes.add_argument("--axes", action="store_const", const=axes, dest="probe",
                       help="加速度センサーが6方向すべてに反応するか調べます。")
    modes.add_argument("--mic", action="store_const", const=microphone, dest="probe",
                       help="マイクの音量としきい値を数値で確認します。")
    modes.add_argument("--melody", action="store_const", const=melody, dest="probe",
                       help="既に実行した無音テストの結果を照合します。楽譜は変更しません。")
    parser.add_argument("--start", type=float, metavar="秒", help="WAVの開始位置を秒で指定します（既定は先頭）。")
    parser.add_argument("--duration", type=float, metavar="秒", help="WAVの再生時間を秒で指定します（既定は末尾まで）。")
    parser.add_argument("--channel", choices=("mix", "left", "right", "auto"),
                        help="既定は左右の平均。auto は打ち消しや極端な音量差があれば片側を使います。")
    parser.add_argument("--preview", metavar="FILE.wav",
                        help="--check-wav は本体向けの音、--check-mic-wav は認識前の音を新規WAVに保存します。")
    parser.add_argument("--transcribe", action="store_true",
                        help="--check-mic-wav の入力をこのPCのWhisperで文字にします。")
    parser.add_argument("--expect", metavar="セリフ",
                        help="--check-mic-wav の認識結果を指定したセリフと照合します。")
    parser.set_defaults(probe=features)
    args = parser.parse_args(argv)
    if (args.transcribe or args.expect is not None) and args.check_mic_wav is None:
        parser.error("--transcribe と --expect には --check-mic-wav が必要です。")
    if args.preview is not None and args.check_wav is None and args.check_mic_wav is None:
        parser.error("--preview は --check-wav または --check-mic-wav と組み合わせてください。")
    if args.play is None and args.check_wav is None and args.check_mic_wav is None and any(
            value is not None for value in (args.start, args.duration, args.channel)):
        parser.error("--start、--duration、--channel は --play、--check-wav、--check-mic-wav で使えます。")
    selection = dict(start=args.start or 0, duration=args.duration, channel=args.channel or "mix")
    try:
        if args.check_mic_wav is not None:
            from usb_media import check_microphone_wav
            ok, summary = check_microphone_wav(args.check_mic_wav, preview=args.preview,
                                               transcribe=args.transcribe, expect=args.expect, **selection)
            print(summary)
            return 0 if ok else 1
        if args.check_wav is not None:
            from usb_media import check_wav
            print(check_wav(args.check_wav, preview=args.preview, **selection))
            return 0
        if args.list_boards:
            devices = microbit_devices()
            for port, number in devices:
                print(f"{port}  SANTA_SERIAL={number}")
            if not devices:
                print("micro:bit V2 が見つかりません。USB接続を確認してください。")
            return 0 if devices else 1
        port = selected_port()
        if args.mic_stream:
            ok, detail = microphone_stream(port)
        elif args.stream:
            ok, detail = stream_quality(port)
        elif args.play is not None:
            from usb_media import play_file
            ok, detail = play_file(port, args.play, **selection)
        elif args.replay_midi is not None:
            from usb_media import replay_midi
            ok, detail = replay_midi(port, args.replay_midi)
        elif args.replay_wav is not None:
            from usb_media import replay_wav
            ok, detail = replay_wav(port, args.replay_wav)
        elif args.replay_csv is not None:
            from usb_media import replay_csv
            ok, detail = replay_csv(port, args.replay_csv)
        else:
            with closing(serial.Serial(port, 115200, timeout=.4, write_timeout=1)) as stream:
                ok, detail = args.probe(stream)
    except serial.SerialException:
        print("USBポートを使用できません。会話画面やシリアル端末を閉じ、接続を確認してください。")
        return 1
    except (OSError, ValueError, ImportError) as exc:
        print(f"照会できませんでした。{exc}")
        return 1
    print(f"{port}　{detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
