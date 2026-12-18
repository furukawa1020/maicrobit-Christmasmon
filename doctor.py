"""実演前の読み取り専用チェック。録音、モデルのロード、外部通信はしない。"""

import argparse
from http.client import HTTPConnection, HTTPException
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
import json
from pathlib import Path
import re
import struct
import time
import wave
from zipfile import BadZipFile, ZipFile
import zlib

from brain import Brain
from audio_check import audio
from carols import BELLS, SPARK
from firmware_check import firmware, singer, sync
from import_check import imports

SONG_DIR = Path(__file__).resolve().parent / "voices"


def usb():
    try:
        from board import selected_port
        port = selected_port()
    except ImportError:
        return False, "pyserial が必要です。requirements.txt を確認してください。"
    except OSError as exc:
        return False, str(exc) or "ポートを列挙できません。USB接続を確認してください。"
    return True, f"micro:bit V2 の候補を検出しました（{port}）。"


def _model_problem(path, *, check_crc=False):
    """Inspect the index and optionally check archive data. Never unpickle it."""
    try:
        if not path.stat().st_size:
            return "空のファイルです"
        with ZipFile(path) as archive:
            entries = {info.filename for info in archive.infolist() if info.file_size}
            if any(name.endswith("/data.pkl") and name.removesuffix("data.pkl") + "data/0" in entries
                   for name in entries):
                if check_crc:
                    # Read one entry at a time, with CRC verified at EOF.
                    # Pass the ZipInfo itself so duplicate names cannot hide damage.
                    for entry in archive.infolist():
                        with archive.open(entry) as stream:
                            while stream.read(1024 * 1024):
                                pass
                return None
            return "モデルの構成ファイルが不足しています"
    except (BadZipFile, ValueError, EOFError, RuntimeError, zlib.error):
        return "モデルが破損しているかダウンロードが途中です"
    except OSError:
        return "モデルファイルを読み取れません"


def recognition(*, check_crc=False):
    if not check_crc:
        missing = [m for m in ("numpy", "scipy", "torch", "whisper") if find_spec(m) is None]
        if missing:
            return False, "requirements.txt を導入してください。不足モジュール " + ", ".join(missing)
    cache = Path.home() / ".cache" / "whisper"
    models = [path for path in (cache / "base.pt", cache / "small.pt") if path.is_file()]
    if not models:
        return False, "base.pt か small.pt が必要です。READMEのモデル準備手順を確認してください。"
    problems = []
    for path in models:
        problem = _model_problem(path, check_crc=check_crc)
        if problem:
            problems.append(f"{path.name} は{problem}。")
    if problems:
        return False, "".join(problems) + "READMEの手順で該当モデルを再ダウンロードしてください。"
    names = "、".join(path.name for path in models)
    if check_crc:
        return True, f"モデルの構成と内部データのCRCを確認しました（{names}）。"
    vad = all(find_spec(m) is not None for m in ("silero_vad", "onnxruntime", "torchaudio"))
    return True, f"モデルの構成を確認（{names}）。" + (
        "Silero VAD の依存あり。" if vad else "音声検出は音量判定に切り替わる場合があります。")


def torch_pair():
    installed = {}
    for package in ("torch", "torchaudio"):
        try:
            value = version(package)
        except PackageNotFoundError:
            return False, f"{package} がありません。requirements.txt の同じ版の組を導入してください。"
        except (OSError, ValueError):
            return False, f"{package} の配布情報を読み取れません。仮想環境を確認してください。"
        if not value:
            return False, f"{package} のバージョンが不明です。仮想環境を確認してください。"
        installed[package] = value
    summary = f"torch {installed['torch']}、torchaudio {installed['torchaudio']}。"
    releases = set()
    builds = []
    for value in installed.values():
        release, _, local = value.lower().partition("+")
        releases.add(release)
        # Only compare explicit build markers. Untagged wheels can use either backend.
        match = re.match(r"(cpu|cu\d+)(?:[._-]|$)", local)
        if match:
            builds.append(match[1])
    if len(releases) > 1 or len(set(builds)) > 1:
        return False, summary + "同じ配布元から版とCPU・CUDAの種類が一致する組を入れ直してください。"
    if len(builds) != 2:
        return True, summary + "版は一致。CPU・CUDAの種類は判別できません。"
    return True, summary + "配布情報の版と種類が一致しました。"


def gui():
    try:
        import tkinter
        from tkinter import ttk
    except (ImportError, OSError):
        return False, "Tkを読み込めません。PythonのインストーラーでTcl/Tkを追加してください。"
    try:
        # Tcl() does not initialize Tk or create a root window.
        interpreter = tkinter.Tcl()
        patchlevel = interpreter.eval("info patchlevel")
    except (tkinter.TclError, OSError, RuntimeError):
        return False, "Tclを初期化できません。Tcl/Tkの導入先とTCL_LIBRARYの設定を確認してください。"
    return True, f"Tk {tkinter.TkVersion} と {ttk.__name__} を読み込み、Tcl {patchlevel} を初期化しました。"


def voice():
    from make_voice import engine_executable

    try:
        engine_executable()
    except (OSError, ValueError, RuntimeError):
        return False, "VOICEVOX の導入先を確認し、必要なら VOICEVOX_ENGINE_EXE に run.exe のパスを指定してください。"
    return True, "音声合成エンジンが見つかりました。"


def ollama():
    conn = HTTPConnection("127.0.0.1", 11434, timeout=3)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        if response.status != 200:
            return False, f"HTTP {response.status}。Ollama の起動状態を確認してください。"
        data = json.loads(response.read(1024 * 1024))
        models = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models, list) or not all(
                isinstance(m, dict) and isinstance(m.get("name"), str) for m in models):
            raise ValueError("invalid model list")
    except TimeoutError:
        return False, "応答待ちです。Ollama の起動が終わってから再確認してください。"
    except OSError:
        return False, "PCのOllamaに接続できません。起動して再確認してください。"
    except (ValueError, HTTPException):
        return False, "モデル一覧を読み取れません。ollama list で確認してください。"
    finally:
        conn.close()
    if not any(m["name"] == Brain.model for m in models):
        return False, f"モデルがありません。ollama pull {Brain.model} で導入してください。"
    return True, f"{Brain.model} を一覧で確認しました。"


def _signal_problem(wav):
    # Catch a silent or constant signal and flat-topped peaks. A single peak is OK.
    first = None
    changed = False
    clipped = 0
    while block := wav.readframes(4096):
        for value, in struct.iter_unpack("<h", block):
            if first is None:
                first = value
            changed |= value != first
            clipped = clipped + 1 if value in (-32768, 32767) else 0
            if clipped >= 8:
                return "振幅が8サンプル以上連続で上限または下限に達しています"
    if not changed:
        return "無音または一定値です"
    return None


def _wav_problem(path, *, check_signal=False):
    try:
        with wave.open(str(path), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (24000, 1, 2):
                return "24kHz・モノラル・16ビットPCMが必要です"
            count = wav.getnframes()
            if not count:
                return "音声データがありません"
            # Read just the last frame to catch a truncated data chunk.
            wav.setpos(count - 1)
            if len(wav.readframes(1)) != 2:
                return "音声データが途中で切れています"
            if check_signal:
                wav.rewind()
                return _signal_problem(wav)
    except FileNotFoundError:
        return "ファイルがありません"
    except (OSError, EOFError, wave.Error, struct.error, RuntimeError):
        return "WAVを読み取れません"
    return None


def songs(*, check_signal=False):
    problems = []
    for song in (SPARK, BELLS):
        path = SONG_DIR / (song.stem + ".wav")
        problem = _wav_problem(path, check_signal=check_signal)
        if problem:
            problems.append(f"「{song.title}」（voices/{path.name}）{problem}。")
    if problems:
        return False, "".join(problems) + "該当するWAVを復元してください。"
    if check_signal:
        return True, "持ち歌2曲の波形に無音・一定値や8サンプル以上連続する振り切れはありません。"
    return True, "2曲のWAVを確認しました（24kHz・モノラル・16ビットPCM）。"


def clips():
    from banter import LINES as quips
    from make_voice import LINES as lines

    problems = []
    for folder, names in ((SONG_DIR, lines), (SONG_DIR / "banter", quips)):
        for name in names:
            path = folder / (name + ".wav")
            problem = _wav_problem(path, check_signal=True)
            if problem:
                problems.append(f"{path.relative_to(SONG_DIR).as_posix()} は{problem}。")
    if problems:
        return False, "".join(problems) + "該当する音声を復元または再合成してください。"
    return True, f"操作用のセリフ{len(lines)}本、独り言{len(quips)}本を確認しました。"


def diagnose(checks, wait):
    started = time.monotonic()
    results = {}
    pending = list(checks)
    while pending:
        for key in pending:
            # Always complete the first pass. Do not start another check after the deadline.
            if key in results and time.monotonic() - started >= wait:
                return results
            ok, detail = checks[key][1]()
            results[key] = {"ok": ok, "detail": detail}
        pending = [key for key in pending if not results[key]["ok"]]
        remaining = wait - (time.monotonic() - started)
        if not pending or remaining <= 0:
            break
        time.sleep(min(.5, remaining))
    return results


def main(argv=None):
    checks = {
        "usb": ("USB", usb),
        "whisper": ("Whisper", recognition),
        "voicevox": ("VOICEVOX", voice),
        "ollama": ("Ollama", ollama),
        "songs": ("歌", songs),
    }
    # Leave specialist checks opt-in for a normal conversation demo.
    defaults = tuple(checks)
    checks["whisper-crc"] = ("Whisper内部データ", lambda: recognition(check_crc=True))
    checks["firmware"] = ("配布用HEX", firmware)
    checks["song-signal"] = ("持ち歌の波形", lambda: songs(check_signal=True))
    checks["clips"] = ("収録セリフ", clips)
    checks["torch"] = ("Torchの組み合わせ", torch_pair)
    checks["gui"] = ("会話画面", gui)
    checks["audio"] = ("音声変換の基準音テスト", audio)
    checks["imports"] = ("音声処理ライブラリ", imports)
    checks["singer"] = ("鼻歌の音源とHEXの照合", singer)
    checks["sync"] = ("収録音声とHEXの照合", sync)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--only", action="append", choices=checks,
                        help="指定した項目だけ確認します。複数選ぶには --only を繰り返します。")
    parser.add_argument("--json", action="store_true", help="全体と各項目の診断結果をJSONで出力します。")
    parser.add_argument("--wait", type=int, default=0, metavar="秒",
                        help="指定した秒数の間、要確認の項目だけ再試行します。進行中の確認は完了まで待ちます。")
    args = parser.parse_args(argv)
    if args.wait < 0:
        parser.error("--wait には0以上の秒数を指定してください。")

    if not args.json:
        print("実演前チェック（マイク・スピーカー・モデルの実動作は対象外）")
    selected = {key: item for key, item in checks.items() if key in (args.only or defaults)}
    results = diagnose(selected, args.wait)
    passed = all(result["ok"] for result in results.values())
    if args.json:
        print(json.dumps({"ok": passed, "checks": results}))
    else:
        for key, result in results.items():
            title = checks[key][0]
            print(f"[{'OK' if result['ok'] else '要確認'}] {title}  {result['detail']}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
