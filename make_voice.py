"""サンタもんの音声を作り直す。音声提供 VOICEVOX:ずんだもん"""

import io
from http.client import IncompleteRead
import json
import os
import socket
import struct
import subprocess
import time
import wave
from contextlib import contextmanager
from pathlib import Path
from shutil import copy2
from tempfile import mkdtemp
from threading import Event, Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from audio_check import signal_problem


OUTPUT = Path(__file__).resolve().parent / "voices"
# セリフと話す速さ。1.0 が標準。
LINES = {
    "hello": ("メリークリスマス！ぼくは妖精、サンタもんなのだ！", 1.07),
    "shake1": ("わわっ！プレゼントが落ちちゃうのだ！", 1.08),
    "shake2": ("雪がキラキラなのだ！", 1.00),
    "shake3": ("そりが飛ぶのだー！", 1.00),
    "a": ("きみに、星のベルをプレゼントするのだ！", 1.08),
    "dizzy": ("目が回るのだ、やめてー！", 1.05),
    "angry": ("もう！　振りすぎなのだ！", 1.02),
    "pat": ("なでなで、うれしいのだ！", 1.09),
    "calm": ("もう、仲直りなのだ。", 1.11),
    "listen1": ("はーい、呼んだのだ？", 1.06),
    "listen2": ("うんうん、それで？", 1.02),
    "sleepy": ("おやすみなのだ。", 1.04),
    "magic": ("魔法なのだ！", 1.08),
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LocalEngineClient:
    """Keep the text in audio_query on the loopback connection, even on redirects."""

    def __init__(self):
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def open(self, request, **kwargs):
        address = urlsplit(request.full_url if isinstance(request, Request) else request)
        if (address.scheme != "http" or address.hostname != "127.0.0.1" or not address.port
                or address.username is not None):
            raise ValueError("VOICEVOXの接続先はこのPC内の専用ポートに限ります。")
        try:
            return self.opener.open(request, **kwargs)
        except HTTPError as exc:
            # Do not keep a response open or include the text-bearing URL in the error.
            exc.close()
            raise URLError(f"VOICEVOX の応答エラー（HTTP {exc.code}）") from None


LOCAL = LocalEngineClient()


class EngineURL(str):
    """Keep the installed speech style scoped to one private engine lifetime."""
    def __new__(cls, url, style):
        endpoint = super().__new__(cls, url)
        endpoint.normal_style = style
        return endpoint


def normal_style(url):
    with LOCAL.open(url + "/speakers", timeout=30) as response:
        speakers = json.load(response)
    if not isinstance(speakers, list):
        raise ValueError("VOICEVOXの話者一覧を読み取れません。")
    matches = []
    for voice in speakers:
        if not isinstance(voice, dict) or voice.get("name") != "ずんだもん":
            continue
        if not isinstance(voice.get("styles"), list):
            continue
        for style in voice["styles"]:
            if (isinstance(style, dict) and style.get("name") == "ノーマル"
                    and style.get("type", "talk") == "talk"
                    and type(style.get("id")) is int and style["id"] >= 0):
                matches.append(style["id"])
    if len(matches) != 1:
        raise ValueError("VOICEVOXのずんだもん（ノーマル）を特定できません。話者の導入を確認してください。")
    return matches[0]


def engine_executable():
    """Resolve the same executable for preflight and startup without launching it."""
    configured = os.environ.get("VOICEVOX_ENGINE_EXE")
    if configured is not None:
        exe = Path(configured)
    else:
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise FileNotFoundError("LOCALAPPDATA がありません。VOICEVOX_ENGINE_EXE に run.exe のパスを指定してください。")
        exe = Path(local) / "Programs/VOICEVOX/vv-engine/run.exe"
    exe = exe.resolve()
    if not exe.is_file():
        raise FileNotFoundError(f"{exe} が見つかりません。VOICEVOX_ENGINE_EXE に run.exe のパスを指定してください。")
    return exe


@contextmanager
def engine(stop=None):
    """このスクリプト専用のローカルエンジンを起動して、終了時に止める。"""
    if stop is not None and stop.is_set():
        raise InterruptedError("終了要求のため音声エンジンを起動しません。")
    exe = engine_executable()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(
        [str(exe), "--host", "127.0.0.1", "--port", str(port), "--disable_mutable_api"],
        cwd=exe.parent,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    lock = Lock()
    finished = Event()

    def terminate():
        # The watcher and ExitStack teardown may run at the same time.
        with lock:
            if finished.is_set():
                return
            finished.set()
            if process.poll() is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass  # The engine exited between poll and terminate.

    def watch_window():
        while not finished.is_set():
            if stop.wait(.1):
                terminate()
                return

    try:
        if stop is not None:
            Thread(target=watch_window, daemon=True).start()
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if stop is not None and stop.is_set():
                raise InterruptedError("音声エンジンの起動を中断しました。")
            if process.poll() is not None:
                raise RuntimeError(f"VOICEVOX が起動できませんでした。終了コード {process.returncode}")
            try:
                with LOCAL.open(url + "/version", timeout=2) as response:
                    print("VOICEVOX", json.load(response))
                break
            except (URLError, TimeoutError):
                time.sleep(0.25)
        else:
            raise TimeoutError("VOICEVOX の起動がタイムアウトしました。")
        endpoint = EngineURL(url, normal_style(url))
        if stop is not None and stop.is_set():
            raise InterruptedError("音声エンジンの起動を中断しました。")
        yield endpoint
    finally:
        terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            if process.poll() is None:
                process.kill()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError("専用VOICEVOXの終了を確認できませんでした。") from exc


def checked_voice(data):
    """An OSError lets the chat retry a failed synthesis before playback or caching."""
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (24000, 1, 2):
                raise OSError("合成音声が24kHz・モノラル・16ビットPCMではありません。")
            count = wav.getnframes()
            raw = wav.readframes(count)
    except (wave.Error, EOFError, RuntimeError, struct.error) as exc:
        raise OSError("VOICEVOXのWAVを読み取れません。") from exc
    if len(raw) != 2 * count or int.from_bytes(data[4:8], "little") + 8 > len(data):
        raise OSError("合成した音声が途中で切れています。")
    problem = signal_problem((raw,))
    if problem:
        raise OSError(f"合成した音声に問題があります。{problem}。")
    return data


def synthesize(url, speaker, text, speed):
    # The chat and pre-recorded quips request Zundamon's standard style as 3.
    if speaker == 3 and isinstance(url, EngineURL):
        speaker = url.normal_style
    params = urlencode({"speaker": speaker, "text": text})
    with LOCAL.open(url + "/audio_query?" + params, data=b"", timeout=60) as response:
        try:
            query = json.load(response)
        except (IncompleteRead, ValueError) as exc:
            raise OSError("VOICEVOXの読み上げ設定を最後まで読み取れませんでした。") from exc
    if not isinstance(query, dict):
        raise OSError("VOICEVOXの読み上げ設定の形式が違います。")
    query.update(
        speedScale=speed, intonationScale=1.10,
        prePhonemeLength=0.05, postPhonemeLength=0.10,
        outputSamplingRate=24000, outputStereo=False,
    )
    request = Request(
        f"{url}/synthesis?speaker={speaker}",
        data=json.dumps(query).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with LOCAL.open(request, timeout=120) as response:
            return checked_voice(response.read())
    except IncompleteRead as exc:
        raise OSError("VOICEVOXから音声を最後まで受信できませんでした。") from exc


@contextmanager
def staged_wavs(output):
    """Publish a set of WAVs only after all writes and backups have succeeded."""
    # Keep the directory under our control. Automatic temporary-directory
    # cleanup would destroy the old WAVs if a second lock prevents rollback.
    folder = Path(mkdtemp(prefix="santa-wavs-", dir=output.resolve()))
    paths = []
    backups = {}
    recovering = False

    def stage(stem):
        target = output / f"{stem}.wav"
        source = folder / target.name
        paths.append((source, target))
        return source

    try:
        yield stage
        for _, target in paths:
            if target.exists():
                backups[target] = folder / (target.name + ".bak")
                copy2(target, backups[target])
        replaced = []
        try:
            for source, target in paths:
                source.replace(target)
                replaced.append(target)
        except BaseException as failure:
            recovering = True
            errors = []
            for target in reversed(replaced):
                backup = backups.get(target)
                try:
                    if backup is not None:
                        backup.replace(target)
                    else:
                        target.unlink(missing_ok=True)
                except OSError as error:
                    action = f"旧版を {backup} に残しました。" if backup else "新規ファイルが残っています。"
                    errors.append(f"{target.name} の復旧に失敗しました。{action}（{error}）")
            if errors:
                raise OSError("音声の更新を中断しました。" + "".join(errors)) from failure
            recovering = False
            raise
    finally:
        if not recovering:
            for source, _ in paths:
                source.unlink(missing_ok=True)
            for backup in backups.values():
                backup.unlink(missing_ok=True)
            folder.rmdir()


def main():
    OUTPUT.mkdir(exist_ok=True)
    clips = {}
    total = 0.0
    with engine() as url:
        speaker = url.normal_style
        print(f"VOICEVOX:ずんだもん（ノーマル {speaker}）")
        for name, (text, speed) in LINES.items():
            data = synthesize(url, speaker, text, speed)
            with wave.open(io.BytesIO(data)) as wav:
                if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 24000):
                    raise ValueError(f"{name}.wav の形式が想定と異なります。")
                duration = wav.getnframes() / wav.getframerate()
            total += duration
            print(f"{name}.wav  {duration:.2f} 秒  {text}")
            clips[name] = data
    with staged_wavs(OUTPUT) as stage:
        for name, data in clips.items():
            stage(name).write_bytes(data)
    print(f"合計 {total:.2f} 秒")


if __name__ == "__main__":
    main()
