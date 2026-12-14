"""実機を使わずPythonと4種類のCテストを実行します。"""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
C_TESTS = ("motion", "pitch", "singer", "mimic")
SUITES = ("python", *C_TESTS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--only", choices=SUITES, action="append",
                        help="実行する処理名を指定します。複数選択するには --only を繰り返してください。")
    args = parser.parse_args(argv)
    selected = args.only or SUITES
    targets = [key for key in C_TESTS if key in selected]
    out = ROOT / "build"
    if targets:
        gcc = shutil.which("gcc")
        if not gcc:
            sys.exit("GCC が見つかりません。PATH に追加するか --only python を使ってください。")
        out.mkdir(exist_ok=True)
    if "python" in selected:
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover"], cwd=ROOT, check=True)
    for target in targets:
        name = "test_" + target
        print(f"--- {name}.c ---", flush=True)
        exe = out / f"{name}.exe"
        subprocess.run([gcc, "-std=c11", "-O2", f"{name}.c", "-lm", "-o", exe],
                       cwd=ROOT, check=True)
        subprocess.run([exe], cwd=ROOT, check=True)
    print("実行したテストに成功しました（" + "、".join(key for key in SUITES if key in selected) + "）。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"テストが中断されました。{exc}")
