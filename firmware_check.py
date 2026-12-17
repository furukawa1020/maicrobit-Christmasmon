"""Check the Intel HEX layout emitted by build.py, without touching the board."""

import binascii
from pathlib import Path
import re
import struct


IMAGE = Path(__file__).with_name("zunda-santa-v2.hex")
SINGER_BANK = Path(__file__).with_name("singer_bank.h")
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


def _singer_integer(token):
    # make_singer emits decimal literals. A leading zero changes the base in C.
    token = token.strip()
    if not re.fullmatch(r"-?(?:0|[1-9][0-9]*)", token):
        raise ValueError("音源の数値を生成時と同じ10進表記にしてください。")
    return int(token)


def _singer_data(path):
    """Read only the two integer arrays emitted by make_singer.write_bank."""
    text = re.sub(r"//[^\n]*", "", path.read_text(encoding="utf-8"))
    arrays = re.fullmatch(
        r"\s*static const uint16_t singer_splits\[\]\s*=\s*\{([^{}]*)\};\s*"
        r"static const int8_t singer_bank\[(\d+)\]\[(\d+)\]\s*=\s*\{(.*)\};\s*",
        text, re.DOTALL)
    if not arrays:
        raise ValueError("音域境界と音源の配列を読み取れません。")
    split_text, rows, width, body = arrays.groups()
    # singer.h uses 384 attack samples followed by 19 cycles of 64 samples.
    rows, width = _singer_integer(rows), _singer_integer(width)
    if (rows, width) != (9, 384 + 19 * 64):
        raise ValueError("音源の配列サイズが本体の仕様と一致しません。")
    splits = [_singer_integer(token) for token in split_text.split(",")]
    if (len(splits) != 8 or min(splits) <= 0 or max(splits) >= 640
            or splits != sorted(set(splits))):
        raise ValueError("音域境界の数、順序または値が不正です。")
    instruments = body.strip().split("},")
    if instruments.pop().strip():
        raise ValueError("音源の配列が閉じていません。")
    if len(instruments) != 9:
        raise ValueError("音源の数が9個ではありません。")
    bank = bytearray()
    for index, row in enumerate(instruments, 1):
        row = row.strip()
        if not row.startswith("{"):
            raise ValueError(f"音源 {index} の配列が不正です。")
        values = [_singer_integer(token) for token in row[1:].strip().removesuffix(",").split(",")]
        if len(values) != width or min(values) < -128 or max(values) > 127:
            raise ValueError(f"音源 {index} の長さまたは振幅が不正です。")
        bank.extend(struct.pack("<1600b", *values))
    return struct.pack("<8H", *splits), bytes(bank)


def singer():
    try:
        splits, bank = _singer_data(SINGER_BANK)
    except (OSError, ValueError) as exc:
        return False, f"singer_bank.h を確認してください。{exc}"
    try:
        image = read_image(IMAGE)
    except (OSError, ValueError) as exc:
        return False, f"配布用HEXを確認できません。{exc}"
    missing = [name for name, data in (("音域境界", splits), ("鼻歌の音源", bank)) if data not in image]
    if missing:
        return False, "と".join(missing) + "が配布用HEXと一致しません。素材とビルドを確認してください。"
    return True, "鼻歌用の9音源と8つの音域境界を配布用HEX内で確認しました。"


def firmware():
    try:
        size = check_image(IMAGE)
    except OSError:
        return False, f"{IMAGE.name} を読み取れません。配布ファイルを確認してください。"
    except ValueError as exc:
        return False, f"{IMAGE.name} の{exc}。配布ファイルを取り直すか再ビルドしてください。"
    return True, f"{IMAGE.name} の配置とチェックサムを確認しました（{size} / {FLASH_SIZE} バイト）。"
