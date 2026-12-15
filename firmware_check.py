"""Check the Intel HEX layout emitted by build.py, without touching the board."""

import binascii
from pathlib import Path
import struct


IMAGE = Path(__file__).with_name("zunda-santa-v2.hex")
FLASH_SIZE = 512 * 1024
RESET_ADDR = 0x10001200
RESET_DATA = struct.pack("<4I", 18, 18, 0xffffffff, 0xfffffffe)


def _record(line):
    if not line.startswith(b":"):
        raise ValueError("行頭の記号がありません")
    try:
        raw = binascii.unhexlify(line[1:])
    except binascii.Error as exc:
        raise ValueError("16進データが不正です") from exc
    if len(raw) < 5 or raw[0] != len(raw) - 5:
        raise ValueError("データ長が一致しません")
    if sum(raw) & 255:
        raise ValueError("チェックサムが一致しません")
    return raw[3], int.from_bytes(raw[1:3], "big"), raw[4:-1]


def read_image(path):
    """Validate the complete file and return just the contiguous flash data."""
    flash = bytearray()
    base = None
    reset = ended = False
    with path.open("rb") as source:
        for number, line in enumerate(source, 1):
            try:
                if ended:
                    raise ValueError("終端の後にデータがあります")
                kind, address, data = _record(line.rstrip(b"\r\n"))
                if kind == 4 and address == 0 and len(data) == 2:
                    base = int.from_bytes(data, "big") << 16
                elif kind == 1 and not address and not data:
                    ended = True
                elif kind == 0 and base is not None and 1 <= len(data) <= 16:
                    if base + address == RESET_ADDR and not reset and data == RESET_DATA:
                        reset = True
                    elif not reset and base + address == len(flash) and len(flash) + len(data) <= FLASH_SIZE:
                        flash.extend(data)
                    else:
                        raise ValueError("データの配置・連続性またはV2のリセット設定が不正です")
                else:
                    raise ValueError("配布用HEXで想定していないレコードです")
            except ValueError as exc:
                raise ValueError(f"{number}行目で{exc}") from exc
    if not ended:
        raise ValueError("終端レコードがありません")
    if not reset:
        raise ValueError("V2のリセット設定がありません")
    if len(flash) < 28:
        raise ValueError("起動ベクターが不足しています")
    stack, start, *handlers = struct.unpack_from("<II8x3I", flash)
    if stack != 0x20020000 or not all(pc & 1 and pc < len(flash) for pc in [start, *handlers]):
        raise ValueError("起動ベクターがV2向けの範囲外です")
    return bytes(flash)


def check_image(path):
    return len(read_image(path))


def sync():
    """Compare each recompressed waveform with the checked HEX without emitting build files."""
    try:
        from build import CLIPS, clip_path, encode, make_clip
    except (ImportError, OSError):
        return False, "音声の照合にはNumPyとSciPyが必要です。requirements-test.txt を確認してください。"
    try:
        image = read_image(IMAGE)
    except (OSError, ValueError) as exc:
        return False, f"HEXを確認できません。先に配布用HEXを検査してください。{exc}"
    problems = []
    for name in CLIPS:
        path = clip_path(name)
        label = f"{path.parent.name}/{path.name}"
        try:
            packed = encode(make_clip(name))
        except (OSError, ValueError, EOFError, struct.error):
            problems.append(f"{label} を変換できません。")
            continue
        if not packed or packed not in image:
            problems.append(f"{label} の圧縮データがHEXに見つかりません。")
    if problems:
        return False, "".join(problems) + "素材とビルド環境を確認し、必要に応じてHEXを作り直してください。"
    return True, f"{len(CLIPS)}本分のADPCMデータを配布用HEX内で確認しました。"


def firmware():
    try:
        size = check_image(IMAGE)
    except OSError:
        return False, f"{IMAGE.name} を読み取れません。配布ファイルを確認してください。"
    except ValueError as exc:
        return False, f"{IMAGE.name} の{exc}。配布ファイルを取り直すか再ビルドしてください。"
    return True, f"{IMAGE.name} の配置とチェックサムを確認しました（{size} / {FLASH_SIZE} バイト）。"
