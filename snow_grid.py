"""Voice-driven tic-tac-toe with a deterministic local opponent."""
from functools import lru_cache
import re

from spoken_input import spoken_numbers
from sensor_talk import light_level, shake_count

EMPTY = "." * 9
ORDER = (4, 0, 2, 6, 8, 1, 3, 5, 7)
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6),
         (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
HUMAN, SANTA, DRAW = "雪", "星", "引き分け"
OUTCOME = {HUMAN: "きみの勝ち！", SANTA: "ぼくの勝ち！", DRAW: "引き分け！"}


def other(mark):
    return HUMAN if mark == SANTA else SANTA


def winner(board, reverse=False):
    for i, j, k in LINES:
        if board[i] != "." and board[i] == board[j] == board[k]:
            return other(board[i]) if reverse else board[i]
    return None if "." in board else DRAW


def place(board, index, mark):
    return board[:index] + mark + board[index+1:]


def moves(board):
    return (i for i in ORDER if board[i] == ".")


@lru_cache(maxsize=24000)
def score(board, turn, reverse=False):
    """Evaluate from the side to move, preferring an earlier win."""
    result = winner(board, reverse)
    if result is not None:
        if result == DRAW:
            return 0
        return (1 + board.count(".")) * (1 if result == turn else -1)
    return max(-score(place(board, i, turn), other(turn), reverse) for i in moves(board))


def choose(board, turn, reverse=False):
    return max(moves(board), key=lambda i: -score(place(board, i, turn), other(turn), reverse))


@lru_cache(maxsize=24000)
def outcomes(board, turn, reverse):
    """Count complete move sequences, including subtrees reached in different orders."""
    end = winner(board, reverse)
    if end:
        return (int(end == HUMAN), int(end == SANTA), int(end == DRAW))
    children = (outcomes(place(board, i, turn), other(turn), reverse) for i in moves(board))
    return tuple(map(sum, zip(*children)))


class SnowGrid:
    def __init__(self):
        self.board = None
        self.reverse = False
        self.history = []
        self.clear_selection()

    def clear_selection(self):
        self.start_shakes = None
        self.row = None

    def sensor_move(self, key, context):
        if key in ("影で行を決めて", "影で列を決めて"):
            if winner(self.board):
                return "対局は終わったのだ。"
            light = light_level(context)
            if light is None:
                self.clear_selection()
                return "明るさが読めないよ。行からやり直してね。"
            band = light * 3 // 256
            row = self.row
            self.clear_selection()
            if "行" in key:
                self.row = band
                return f"{band+1}行目だね。次は「影で列を決めて」と言ってね！"
            if row is None:
                return "先に「影で行を決めて」と言ってね。"
            return self.move(3 * row + band + 1)
        if key not in ("振ってマスを選ぶ", "振ってマスを選んで", "マスを決めて"):
            return None
        if winner(self.board):
            return "対局は終わったのだ。"
        count = shake_count(context)
        start = self.start_shakes
        self.clear_selection()
        if count is None:
            return "回数が読めないよ。本体をつないでやり直してね。"
        if key != "マスを決めて":
            self.start_shakes = count
            return "空いたマスの番号だけ振って「マスを決めて」と言ってね！"
        if start is None or count < start or count - start > 9:
            return "「振ってマスを選ぶ」からやり直してね。"
        if count == start:
            self.start_shakes = start
            return "まだ振っていないのだ。"
        return self.move(count - start)

    def show(self):
        # Numbers always refer to the same cell, even after a move.
        cells = [v if v != "." else str(i) for i, v in enumerate(self.board, 1)]
        return "、".join("".join(cells[i:i+3]) for i in (0, 3, 6)) + "。"

    def hint(self):
        if winner(self.board):
            return "対局は終わったのだ。「三目並べを一手戻して」で試してね！"
        pos = choose(self.board, HUMAN, self.reverse)
        result = score(self.board, HUMAN, self.reverse)
        if self.reverse:
            if result < 0:
                return f"一番粘れるのは{pos+1}番。最善でも負ける局面なのだ。"
            aim = "勝ち" if result > 0 else "引き分け以上"
            return f"雪を並べないよう{pos+1}番で{aim}を狙おう！"
        if winner(place(self.board, pos, HUMAN)) == HUMAN:
            return f"{pos+1}番で雪がそろって勝てるよ！"
        if result < 0:
            return f"完璧に返されると負けだけど、{pos+1}番が一番粘れるよ。"
        if winner(place(self.board, pos, SANTA)) == SANTA:
            return f"{pos+1}番で星のリーチを止めよう！"
        aim = "勝ち" if result > 0 else "引き分け以上"
        return f"{pos+1}番で{aim}を狙えるのだ！"

    def move(self, number):
        pos = number - 1
        if not 0 <= pos < 9 or self.board[pos] != ".":
            return "1から9の空いたマスを選んでね。" + self.show()
        self.history.append(self.board)
        self.clear_selection()
        self.board = place(self.board, pos, HUMAN)
        result = winner(self.board, self.reverse)
        reply = f"雪を{number}番。"
        if not result:
            play = choose(self.board, SANTA, self.reverse)
            self.board = place(self.board, play, SANTA)
            reply += f"ぼくの星は{play+1}番。"
            result = winner(self.board, self.reverse)
        return reply + self.show() + OUTCOME.get(result, "")

    def reply(self, key, context):
        # A spoken alternative when 三目 is transcribed as a number.
        key = re.sub(r"^(逆?)(?:まるばつ|マルバツ|丸ばつ|丸バツ)ゲーム",
                     r"\1三目並べ", key)
        key = re.sub(r"^(逆?)(?:サンモク|さんもく)並べ", r"\1三目並べ", key)
        first = re.fullmatch(r"逆?(?:三|3)目並べ(?:は|で)(?:サンタ|さんた)[モも][ンん]が先手", key)
        if first or re.fullmatch(r"逆?(?:三|3)目並べ(?:を?(?:始めて|やろう|しよう))?", key):
            self.reverse = key.startswith("逆")
            rules = "3つ並べた方が負け！" if self.reverse else ""
            self.board = EMPTY
            self.history.clear()
            self.clear_selection()
            if first:
                index = choose(EMPTY, SANTA, self.reverse)
                self.board = place(EMPTY, index, SANTA)
                return rules + f"ぼくが先手！星を{index+1}番に置いたよ。きみは雪だよ。" + self.show()
            return rules + "きみは雪、ぼくは星！左上から横に1から9。「5番に置く」と言ってね。"
        if self.reverse:
            key = key.removeprefix("逆")
        if key in ("三目並べをやめて", "3目並べをやめて"):
            self.board = None
            self.history.clear()
            self.clear_selection()
            return "三目並べはここまでなのだ。"
        if self.board is None:
            return None
        if key in ("三目並べの未来は", "3目並べの未来は"):
            wins, losses, draws = outcomes(self.board, HUMAN, self.reverse)
            return f"全手順で、きみの勝ち{wins}通り、負け{losses}通り、引き分け{draws}通りだよ。"
        action = self.sensor_move(key, context)
        if action:
            return action
        if key in ("三目並べのヒント", "3目並べのヒント", "三目並べのヒントを教えて"):
            return self.hint()
        if re.fullmatch(r"(?:三|3)目並べを(?:一|1)手戻して", key):
            if not self.history:
                return "まだ戻せる手がないのだ。"
            self.board = self.history.pop()
            self.clear_selection()
            return "きみの手の前に戻したよ。" + self.show()
        if key in ("三目並べの盤面は", "3目並べの盤面は", "盤面を見せて"):
            return "きみは雪、ぼくは星。" + self.show() + OUTCOME.get(winner(self.board, self.reverse), "")
        match = re.fullmatch(r"(?:雪を)?([0-9]{1,3})番に(?:置く|置いて)", spoken_numbers(key))
        if match:
            if winner(self.board):
                return "対局は終わったのだ。「三目並べ」で再戦しよう！"
            return self.move(int(match[1]))
        return None
