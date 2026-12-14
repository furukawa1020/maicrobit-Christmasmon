"""Run the Python suite and the four desktop C tests without a board."""

from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
C_TESTS = ("test_motion", "test_pitch", "test_singer", "test_mimic")


def main():
    gcc = shutil.which("gcc")
    if not gcc:
        sys.exit("GCC が見つかりません。gcc を PATH に追加してから再実行してください。")
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    subprocess.run([sys.executable, "-m", "unittest", "discover"], cwd=ROOT, check=True)
    for name in C_TESTS:
        print(f"--- {name}.c ---", flush=True)
        exe = out / f"{name}.exe"
        subprocess.run([gcc, "-std=c11", "-O2", f"{name}.c", "-lm", "-o", exe],
                       cwd=ROOT, check=True)
        subprocess.run([exe], cwd=ROOT, check=True)
    print("Python と C の全テストに成功しました。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"テストが中断されました。{exc}")
