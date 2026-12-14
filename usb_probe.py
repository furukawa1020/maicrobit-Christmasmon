"""会話画面を閉じてから本体の機能を照会します。複数台の場合は SANTA_PORT を指定してください。"""

import argparse
from contextlib import closing

import serial

from board import MODELS, REPORT_LIMIT, selected_port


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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.parse_args(argv)
    try:
        port = selected_port()
        with closing(serial.Serial(port, 115200, timeout=.4, write_timeout=1)) as stream:
            ok, detail = features(stream)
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
