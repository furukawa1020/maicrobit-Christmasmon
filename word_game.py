"""サンタもんと一語ずつつなぐ、かなのしりとり。"""

import re


# Only Santa's answers come from this vocabulary. Players can bring new words.
_WORDS = """
あひる あさひ いちご いす うさぎ うめ えんとつ えがお おもちゃ おにぎり
かえる かざり きつね きって くつした くるま けいと けむり こま こたつ
さくら さかな しまうま しろくま すず すいか せかい せなか そり そら
たまご たぬき ちず ちきゅう つりー つくえ てぶくろ てがみ となかい とけい
なす ながぐつ にじ にわとり ぬいぐるみ ぬの ねこ ねずみ のり のいちご
はな はさみ ひつじ ひかり ふくろ ふね へび へや ほし ほうき
まくら まつり みみ みるく むし むら めがね めだか もみのき もり
やね やま ゆき ゆきだるま よぞら よる
らっぱ らくだ りす りんご るびー るーれっと れいぞうこ れたす ろうそく ろけっと わに わたあめ
がっき がらす ぎんが ぎゅうにゅう ぐみ ぐろーぶ げんき げーむ ごりら ごま
ざくろ ざる じてんしゃ じしゃく ずこう ずぼし ぜりー ぜんまい ぞう ぞうり
だるま だいや でんしゃ でんき どあ どんぐり
ばなな ばら びすけっと びーだま ぶどう ぶた べる べんとう ぼうし ぼーる
ぱんだ ぱせり ぴあの ぴざ ぷれぜんと ぷーる ぺんき ぺっと ぽすと ぽてと
""".split()
_KANA = str.maketrans({code: code - 0x60 for code in range(ord("ァ"), ord("ヴ") + 1)})
_LARGE = str.maketrans("ぁぃぅぇぉっゃゅょゎ", "あいうえおつやゆよわ")


def _next_letter(word):
    last = word.rstrip("ー")[-1].translate(_LARGE)
    if word.endswith("ー"):
        for vowel, row in zip("あいうえお", (
                "あかさたなはまやらわがざだばぱ", "いきしちにひみりぎじぢびぴ",
                "うくすつぬふむゆるぐずづぶぷゔ", "えけせてねへめれげぜでべぺ",
                "おこそとのほもよろをごぞどぼぽ")):
            if last in row:
                return vowel
    return last


class WordChain:
    def __init__(self):
        self.used = set()
        self.expected = ""
        self.rounds = []

    def _finish(self):
        self.used.clear()
        self.rounds.clear()
        self.expected = ""

    def reply(self, key):
        word = key.translate(_KANA)
        if re.fullmatch(r"しりとり(?:を?(?:しよう|やろう|始めて|はじめて|開始))?", word):
            self.rounds.clear()
            self.used = {"さんた"}
            self.expected = "た"
            return "しりとり！ぼくは「サンタ」、次は「た」からだよ！"
        if not self.expected:
            return None
        if re.fullmatch(r"(?:しりとりを?)?(?:やめて|おしまい|降参|ぎぶあっぷ|終了)", word):
            self._finish()
            return "しりとりはここまでなのだ。また遊ぼうね！"
        if re.fullmatch(r"しりとりを?(?:一|1|ひと)(?:つ|手)(?:戻して|もどして)(?:ください|ね)?", word):
            if not self.rounds:
                return f"まだ最初だよ。「{self.expected}」から始めてね！"
            player, santa = self.rounds.pop()
            self.used.difference_update((player, santa))
            self.expected = player[0]
            return f"一つ戻ったのだ。「{self.expected}」から言い直してね！"
        if word in ("しりとりの続き", "何から", "次は何から", "何からだっけ"):
            return f"きみの番だよ。「{self.expected}」から始まる言葉を言ってね！"
        if word in ("ひんと", "しりとりのひんと"):
            example = self._pick()
            return f"たとえば「{example}」はどう？" if example else f"「{self.expected}」からだよ！"
        if re.fullmatch(r"[ぁ-ゔー]", word):
            return f"「{self.expected}」から始まる2文字以上の言葉をもう一度お願いね！"
        if not re.fullmatch(r"[ぁ-ゔ][ぁ-ゔー]{1,15}", word):
            return None
        if word in self.used:
            return f"「{word}」はもう出たのだ。「{self.expected}」から別の言葉でどうぞ！"
        if not word.startswith(self.expected):
            return f"惜しい！「{self.expected}」から始まる言葉でお願いね。"
        self.used.add(word)
        self.expected = _next_letter(word)
        if self.expected == "ん":
            self._finish()
            return "最後に「ん」がついたのだ！ぼくの勝ち！"
        answer = self._pick()
        if not answer:
            self._finish()
            return "もう思いつかないのだ。きみの勝ち！"
        self.used.add(answer)
        self.rounds.append((word, answer))
        self.expected = _next_letter(answer)
        return f"ぼくは「{answer}」！次は「{self.expected}」からなのだ！"

    def _pick(self):
        return next((w for w in _WORDS if w.startswith(self.expected) and w not in self.used), None)
