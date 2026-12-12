"""サンタもんの独り言を事前合成する。音声提供 VOICEVOX:ずんだもん"""

import io
import wave
from pathlib import Path

import make_voice


OUTPUT = Path(__file__).resolve().parent / "voices" / "banter"
LINES: dict[str, str] = {
    "hey": "ねえねえ、ひまなのだ！",
    "look": "こっち、こっちも見るのだー！",
    "poke": "つんつん。かまうのだ！",
    "miss": "もう、さみしいのだー。",
    "bell": "ちりんちりん！ぼくなのだ！",
    "star": "お星さま、取ってくれる？",
    "hush": "静かにするのだ。いち、に、もう無理なのだ！",
    "garage": "スパークガレージの、どこにぼくの家があると思う？",
    "sleigh": "スパークガレージで、そりにタイヤをつけちゃったのだ！",
    "chimney": "ここ、えんとつある？ぼく、ドアから来たのだ。",
    "sock": "でっかい靴下、貸してほしいのだ。両方ね！",
    "letter": "サンタさんに何を頼んだのだ？こっそり教えて？",
    "snowman": "雪だるまの鼻、にんじんとエビフライ、どっちがいい？",
    "cake": "クリスマスケーキのいちご、もう予約したのだ。ぼくの分！",
    "antlers": "トナカイの角に、洗濯物を干したら怒られたのだ。",
    "gift": "プレゼントの箱から、ぼくが出てきたらうれしい？",
    "echo": "メリーって言ったら、クリスマスって言ってね。メリー！",
    "season": "クリスマスだけの妖精だから、今のうちに遊ぶのだ！",
    "cookie": "クッキーが一枚消えたのだ。もぐもぐ。不思議なのだ。",
    "song": "そろそろ、ぼくの歌が聞きたいころなのだ？",
    "solo": "歌のリクエスト、募集中なのだ！一曲どう？",
    "hum": "らららー。声はばっちり！あとは拍手なのだ！",
}


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    clips = {}
    with make_voice.engine() as url:
        for name, text in LINES.items():
            speed = 1.02 if name in {"hey", "look", "poke", "miss", "bell", "star"} else 1.09
            data = make_voice.synthesize(url, 3, text, speed)
            with wave.open(io.BytesIO(data)) as wav:
                if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 24000):
                    raise ValueError(f"{name}.wav の形式が想定と異なります。")
                duration = wav.getnframes() / wav.getframerate()
            print(f"{name}.wav  {duration:.2f} 秒  {text}")
            clips[name] = data
    for name, data in clips.items():
        (OUTPUT / f"{name}.wav").write_bytes(data)


if __name__ == "__main__":
    main()
