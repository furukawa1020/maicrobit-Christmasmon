"""Check native audio modules in disposable child processes without loading models."""

from importlib import import_module
from pathlib import Path
import subprocess
import sys

# Check the functions used by hearing.py, including the common whisper name collision.
REQUIRED = {
    "numpy": "frombuffer",
    "scipy.signal": "resample_poly",
    "torch": "from_numpy",
    "whisper": "load_model",
    "torchaudio": "load",
    "onnxruntime": "InferenceSession",
    "silero_vad": "load_silero_vad",
}


def verify(name):
    try:
        module = import_module(name)
    except ModuleNotFoundError:
        return 10
    except (ImportError, OSError):
        return 11
    if not callable(getattr(module, REQUIRED[name], None)):
        return 12
    return 0


def imports():
    problems = []
    for name, function in REQUIRED.items():
        try:
            result = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), name],
                                    timeout=45, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            problems.append(f"{name} の読み込みが45秒で完了しませんでした。")
            continue
        except OSError:
            return False, "検査用のPythonを起動できません。仮想環境を確認してください。"
        if result.returncode == 10:
            problems.append(f"{name} または依存モジュールがありません。")
        elif result.returncode == 11:
            problems.append(f"{name} の読み込み失敗。DLLや依存パッケージの組み合わせを確認してください。")
        elif result.returncode == 12:
            source = "openai-whisper" if name == "whisper" else name
            problems.append(f"{name}.{function} がありません。{source} と同名ファイルの混入を確認してください。")
        elif result.returncode:
            problems.append(f"{name} の読み込みが異常終了しました（終了コード {result.returncode}）。")
    if problems:
        return False, "".join(problems) + "requirements.txt の導入手順を確認してください。"
    return True, f"音声処理に使う{len(REQUIRED)}モジュールと必要な機能を確認しました。"


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in REQUIRED:
        sys.exit("doctor.py --only imports から実行してください。")
    sys.exit(verify(sys.argv[1]))
