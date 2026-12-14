"""会話画面を閉じてから本体の機能を照会します。複数台の場合は SANTA_PORT を指定してください。"""

import argparse
from contextlib import closing
import time

import serial

from board import MODELS, NAMES, REPORT_LIMIT, selected_port


def query(stream, command=b"?", identities=MODELS):
    """Request one bounded text report without enabling microphone streaming."""
    for _ in range(2):
        stream.reset_input_buffer()
        if stream.write(command) != 1:
            raise OSError("照会を送信できません。USB接続を確認してください。")
        line = stream.read_until(b"\n", size=REPORT_LIMIT)
        fields = line.split()
        if not line.endswith(b"\n") or len(fields) < 2 or fields[0] not in identities:
            continue
        try:
            data = dict(field.decode("ascii").split("=", 1) for field in fields[1:])
        except ValueError:
            continue
        return fields[0].decode("ascii"), data
    raise OSError("応答を確認できません。会話画面を閉じ、USB接続と本体のHEXを確認してください。")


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
    print("約3秒間、基板から10〜20cmの距離で話してください。音声は録音しません。", flush=True)
    samples = []
    playing = 0
    for index in range(25):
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
            if not 0 <= clip < len(NAMES) or min(level, threshold) < 0:
                raise ValueError
        except (ValueError, KeyError):
            return False, "本体の音量情報を読み取れません。USB接続とHEXを確認してください。"
        if clip != len(NAMES) - 1:
            playing += 1
        elif threshold:
            samples.append((level, threshold))
    if not samples:
        return False, "再生中またはマイクの準備中です。本体の音声が止まってから再測定してください。"
    peak, threshold = max(samples)
    hits = sum(level > limit for level, limit in samples)
    summary = (f"マイクON。最大音量 {peak}（その時のしきい値 {threshold}）。"
               f"しきい値超過 {hits}/{len(samples)} 回。再生中の {playing} 回を除外。")
    if hits:
        return True, summary + "入力を検出しました。音声認識は別に確認してください。"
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--mic", action="store_const", const=microphone, dest="probe",
                       help="マイクの音量としきい値を数値で確認します。")
    modes.add_argument("--melody", action="store_const", const=melody, dest="probe",
                       help="既に実行した無音テストの結果を照合します。楽譜は変更しません。")
    parser.set_defaults(probe=features)
    args = parser.parse_args(argv)
    try:
        port = selected_port()
        with closing(serial.Serial(port, 115200, timeout=.4, write_timeout=1)) as stream:
            ok, detail = args.probe(stream)
    except serial.SerialException:
        print("USBポートを使用できません。会話画面やシリアル端末を閉じ、接続を確認してください。")
        return 1
    except OSError as exc:
        print(f"照会できませんでした。{exc}")
        return 1
    print(f"{port}　{detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
