"""Play locally through Brain without network calls."""
from unittest import TestCase
from unittest.mock import Mock

from brain import Brain
from snow_grid import EMPTY, HUMAN, SANTA, DRAW, choose, moves, place, winner


class SnowTests(TestCase):
    def test_undo_including_last_turn(self):
        undo = "三目並べを一手戻して"
        self.ask("三目並べ")
        self.assertIn("まだ", self.ask(undo))
        self.ask("1番に置く")
        first = self.game.board
        self.ask("2番に置く")
        self.ask("2番に置く")
        self.assertIn("戻した", self.ask(undo))
        self.assertEqual(first, self.game.board)
        while not winner(self.game.board):
            before = self.game.board
            self.ask(f"{self.game.board.index('.')+1}番に置く")
        self.assertIn("終わった", self.ask("2番に置く"))
        self.assertIn("戻した", self.ask(undo))
        self.assertEqual(before, self.game.board)
        self.ask("三目並べ")
        self.assertIn("まだ", self.ask(undo))

    def test_coach_reasons_about_positions_without_playing(self):
        self.ask("三目並べ")
        for board, reason in [(EMPTY, "引き分け以上"), ("雪雪.星星....", "3番で雪"),
                              ("星星..雪...雪", "3番で星のリーチ"),
                              ("星星.星雪...雪", "負け"), ("雪雪雪......", "終わった")]:
            self.game.board = board
            self.assertIn(reason, self.ask("三目並べのヒント"))
            self.assertEqual(self.game.board, board)
            self.assertFalse(self.game.history)

    def test_santa_first_keeps_opening_through_undo(self):
        self.assertIn("負け", self.ask("逆まるばつゲーム"))
        self.assertIn("きみは雪", self.ask("マルバツゲームを始めて"))
        self.assertFalse(self.game.reverse)
        self.assertIn("きみは雪", self.ask("サンモク並べ"))
        self.assertIsNone(self.game.reply("まるばつゲームは始めないで", ""))
        first = "三目並べはサンタもんが先手"
        self.assertIn("星を5番", self.ask(first))
        self.ask("五番に置く")
        self.ask("1番に置く")
        self.ask("三目並べを1手戻して")
        self.assertEqual(self.game.board, "....星....")
        self.ask("三目並べを一手戻して")
        self.assertEqual(self.game.board, "....星....")
        self.ask("三目並べを始めて")
        self.assertEqual(self.game.board, EMPTY)

    def test_shake_uses_delta_and_clears_on_move(self):
        self.ask("三目並べ")
        start, end = "振ってマスを選ぶ", "マスを決めて"
        ctx = lambda n: f"振られた回数は{n}回。"
        self.assertIn("本体", self.ask(start))
        for value in (43, 68, 255):
            self.ask(start, ctx(50))
            self.assertIn("やり直して", self.ask(end, ctx(value)))
        self.ask(start, ctx(50))
        self.assertIn("まだ", self.ask(end, ctx(50)))
        self.assertIn("雪を5番", self.ask(end, ctx(55)))
        self.assertIn("やり直して", self.ask(end, ctx(56)))
        self.ask(start, ctx(50))
        self.ask("2番に置く")
        self.assertIn("やり直して", self.ask(end, ctx(56)))

    def test_light_grid_spans_nine_cells(self):
        row, col = "影で行を決めて", "影で列を決めて"
        lamp = lambda n: f"明るさは{n}/255。"
        for i, x in enumerate((0, 86, 171)):
            for j, y in enumerate((85, 170, 255)):
                self.ask("三目並べ")
                self.assertIn(f"{i+1}行目", self.ask(row, lamp(x)))
                self.assertIn(f"雪を{i*3+j+1}番", self.ask(col, lamp(y)))
                self.assertIn("先に", self.ask(col, lamp(y)))
        self.ask(row, lamp(0))
        self.assertIn("読めない", self.ask(col))
        self.assertIn("先に", self.ask(col, lamp(0)))
        self.ask(row, lamp(0))
        self.ask("振ってマスを選ぶ", "振られた回数は1回。")
        self.assertIn("先に", self.ask(col, lamp(0)))

    def test_three_in_a_row_loses_in_reverse(self):
        self.assertIn("並べた方が負け", self.ask("逆三目並べ"))
        self.game.board = "雪雪.星星...."
        self.assertNotIn("3番で", self.ask("逆三目並べのヒント"))
        self.assertIn("ぼくの勝ち", self.ask("3番に置く"))
        self.assertIn("ぼくの勝ち", self.ask("盤面を見せて"))
        self.assertNotEqual(choose("星星.雪雪....", SANTA, True), 2)
        self.ask("三目並べ")
        self.game.board = "雪雪.星星...."
        self.assertIn("きみの勝ち", self.ask("3番に置く"))

    def test_all_lines_count_order_and_stop_at_first_win(self):
        self.ask("三目並べ")
        query = "三目並べの未来は"
        self.assertIn("勝ち131184通り、負け77904通り、引き分け46080通り", self.ask(query))
        self.assertEqual(self.game.board, EMPTY)
        self.ask("逆三目並べ")
        self.assertIn("勝ち77904通り、負け131184通り、引き分け46080通り", self.ask(query))
        self.game.board = "雪雪雪星星...."
        self.assertIn("勝ち0通り、負け1通り、引き分け0通り", self.ask(query))

    def setUp(self):
        self.bot = Brain()
        self.bot._request = Mock(side_effect=AssertionError("unexpected model call"))
        self.ask = self.bot.reply
        self.game = self.bot._snow_grid

    def test_chat_accepts_only_legal_moves(self):
        self.assertIn("きみは雪", self.ask("三目並べ"))
        for i in (0, 10):
            self.assertIn("空いたマス", self.ask(f"{i}番に置く"))
        self.assertIn("ぼくの星は1番", self.ask("五番に置いて"))
        self.assertIn("空いたマス", self.ask("1番に置く"))
        self.assertIn("星23、4雪6、789", self.ask("盤面を見せて"))
        self.assertIn("妖精", self.ask("自己紹介して"))
        self.assertEqual(self.game.board, "星...雪....")
        self.ask("三目並べをやめて")
        self.assertIsNone(self.game.reply("5番に置く", ""))
        self.ask("3目並べ")
        self.bot.clear()
        self.assertIsNone(self.bot._snow_grid.board)

    def test_santa_never_loses_as_second_player(self):
        outcomes = set()

        def play(board):
            if (end := winner(board)):
                outcomes.add(end)
                return
            for i in moves(board):
                next_board = place(board, i, HUMAN)
                if not winner(next_board):
                    next_board = place(next_board, choose(next_board, SANTA), SANTA)
                play(next_board)
        play(EMPTY)
        self.assertEqual(outcomes, {SANTA, DRAW})
