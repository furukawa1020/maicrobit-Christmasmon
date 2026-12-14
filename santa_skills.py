"""クリスマスの短いやりとり。状態は会話ごとにメモリだけで保持する。"""

import re


_LIST = r"(?:(?:欲しい|ほしい)(?:物|もの)|プレゼント)(?:の)?リスト"
_ADD = r"(?:追加して|入れて|書いて)"
_REMOVE = r"(?:消して|外して|削除して)"


def wish_reply(key, wishes):
    if re.fullmatch(rf"{_LIST}(?:は|を?(?:教えて|見せて|読んで|読み上げて))?", key):
        if not wishes:
            return "空っぽなのだ。「欲しいものリストに本を追加して」と言ってね！"
        return "欲しいものは" + "、".join(wishes) + "なのだ！"
    if re.fullmatch(rf"{_LIST}を?(?:全部)?(?:消して|空にして|リセットして)", key):
        wishes.clear()
        return "欲しいものリストを空にしたのだ。"
    # Require a complete list command. Never infer a wish from general chat.
    for adding, particle, action in ((True, "に", _ADD), (False, "から", _REMOVE)):
        match = (re.fullmatch(rf"{_LIST}{particle}(.+?)を{action}(?:ください|ね)?", key)
                 or re.fullmatch(rf"(.+?)を{_LIST}{particle}{action}(?:ください|ね)?", key))
        if not match:
            continue
        item = match[1]
        if not re.fullmatch(r"[ぁ-んァ-ヶー一-龥々A-Za-z0-9・]{1,8}", item):
            return "プレゼントの名前を8文字以内で教えてね。"
        if not adding:
            if item not in wishes:
                return f"リストに{item}は入っていないのだ。"
            wishes.remove(item)
            return f"{item}をリストから外したのだ。"
        if item in wishes:
            return f"{item}はもうリストにあるのだ。"
        if len(wishes) >= 3:
            return "リストは3つまでなのだ。どれか外す？"
        wishes.append(item)
        return f"{item}をリストに入れたのだ！"
    return None
