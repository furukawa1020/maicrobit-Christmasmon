"""実機を使わずPythonと4種類のCテストを実行します。"""

import argparse
import math
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
C_TESTS = ("motion", "pitch", "singer", "mimic")
SUITES = ("python", *C_TESTS)


def run_step(label, command, timeout):
    try:
        subprocess.run(command, cwd=ROOT, check=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        sys.exit(f"{label} が制限時間（{timeout:g}秒）を超えました。"
                 "処理が停止していないか確認し、必要なら --timeout を延ばしてください。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--only", choices=SUITES, action="append",
                        help="実行する処理名を指定します。複数選択するには --only を繰り返してください。")
    parser.add_argument("--timeout", type=float, metavar="秒",
                        help="Pythonテスト、各Cのビルド、各Cテストそれぞれの制限時間です。未指定なら無制限です。")
    args = parser.parse_args(argv)
    if args.timeout is not None and (args.timeout <= 0 or not math.isfinite(args.timeout)):
        parser.error("--timeout は0より大きな有限の秒数で指定してください。")
    selected = args.only or SUITES
    targets = [key for key in C_TESTS if key in selected]
    out = ROOT / "build"
    if targets:
        gcc = shutil.which("gcc")
        if not gcc:
            sys.exit("GCC が見つかりません。PATH に追加するか --only python を使ってください。")
        out.mkdir(exist_ok=True)
    if "python" in selected:
        run_step("Pythonテスト", [sys.executable, "-B", "-m", "unittest", "discover"], args.timeout)
    for target in targets:
        name = "test_" + target
        print(f"--- {name}.c ---", flush=True)
        exe = out / f"{name}.exe"
        run_step(f"{name}.c のビルド",
                 [gcc, "-std=c11", "-O2", f"{name}.c", "-lm", "-o", exe], args.timeout)
        run_step(f"{name} の実行", [exe], args.timeout)
    print("実行したテストに成功しました（" + "、".join(key for key in SUITES if key in selected) + "）。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"テストが中断されました。{exc}")
