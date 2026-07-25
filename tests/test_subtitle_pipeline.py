"""tests/test_subtitle_pipeline.py — パイプライン関数のユニットテスト

Whisper を使わず、テキスト処理・字幕生成の純粋関数だけを対象にする。
これらは決定論的なので、変更によるリグレッションをすぐ検出できる。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from auto_telop import (
    Segment,
    _DEFAULT_CONFIG,
    _deep_merge,
    build_ass,
    build_srt,
    correct_text,
    seconds_to_ass_time,
    seconds_to_srt_time,
    split_long_line,
)

# ----------------------------------------------------------------------
# ヘルパー
# ----------------------------------------------------------------------
def _cfg(**whisper_overrides) -> dict:
    """テスト用に一部だけ上書きした設定を返す"""
    override = {"whisper": whisper_overrides} if whisper_overrides else {}
    return _deep_merge(_DEFAULT_CONFIG, override)


def _seg(text: str, start: float = 0.0, end: float = 1.0, speaker: str = "") -> Segment:
    return Segment(start=start, end=end, text=text, speaker=speaker)


# ======================================================================
# split_long_line
# ======================================================================
class TestSplitLongLine:
    def test_short_text_unchanged(self):
        text = "こんにちは"
        assert split_long_line(text, max_chars=20) == text

    def test_breaks_at_kuten(self):
        # max_chars=9 のとき、10文字目の「。」で break → 1行目末尾が「。」
        text = "今日はいい天気です。明日も晴れるでしょう。"
        result = split_long_line(text, max_chars=9)
        lines = result.split("\n")
        assert len(lines) >= 2
        assert lines[0].endswith("。")

    def test_breaks_at_touten(self):
        text = "うん、それでいいと思うよ、たぶん大丈夫。"
        result = split_long_line(text, max_chars=10)
        lines = result.split("\n")
        assert len(lines) >= 2

    def test_force_break_when_no_breakpoint(self):
        # 区切り文字がなく max_chars+6 を超えたら強制改行
        text = "アイウエオカキクケコサシスセソタチツ"  # 18文字
        result = split_long_line(text, max_chars=10)
        # 何らかの改行が入っていること
        assert "\n" in result

    def test_empty_string(self):
        assert split_long_line("", 20) == ""

    def test_exactly_max_chars_no_breakpoint(self):
        # max_chars ちょうどで区切り文字なし → まだ改行しない
        text = "アイウエオカキクケコ"  # 10文字
        result = split_long_line(text, max_chars=10)
        # 区切り文字がないので1行のまま
        assert "\n" not in result

    def test_newline_in_result_only_from_logic(self):
        # 入力テキスト自体には改行なし
        text = "ありがとうございます。よろしくお願いします。"
        result = split_long_line(text, max_chars=14)
        assert result.count("\n") >= 1


# ======================================================================
# seconds_to_ass_time / seconds_to_srt_time
# ======================================================================
class TestTimeFormatters:
    def test_ass_zero(self):
        assert seconds_to_ass_time(0.0) == "0:00:00.00"

    def test_ass_typical(self):
        # 1h 23m 45.67s
        assert seconds_to_ass_time(3600 + 23 * 60 + 45.67) == "1:23:45.67"

    def test_ass_sub_second(self):
        assert seconds_to_ass_time(0.5) == "0:00:00.50"

    def test_srt_zero(self):
        assert seconds_to_srt_time(0.0) == "00:00:00,000"

    def test_srt_typical(self):
        # 2m 3.456s
        assert seconds_to_srt_time(2 * 60 + 3.456) == "00:02:03,456"

    def test_srt_milliseconds(self):
        # 1.456 → ms=456
        result = seconds_to_srt_time(1.456)
        assert result == "00:00:01,456"


# ======================================================================
# build_srt
# ======================================================================
class TestBuildSrt:
    def test_single_segment(self):
        segs = [_seg("こんにちは", 0.0, 2.0)]
        srt = build_srt(segs, _cfg(max_chars=20), corrections=[])
        assert "1\n" in srt
        assert "こんにちは" in srt
        assert "-->" in srt

    def test_empty_text_skipped(self):
        segs = [_seg("", 0.0, 1.0), _seg("テスト", 1.0, 2.0)]
        srt = build_srt(segs, _cfg(max_chars=20), corrections=[])
        # 空テキストのセグメントはスキップ → インデックスは 1 だけ
        assert "\n1\n" in srt or srt.startswith("1\n")
        assert "2\n" not in srt

    def test_corrections_applied(self):
        segs = [_seg("まちがい", 0.0, 1.0)]
        srt = build_srt(segs, _cfg(max_chars=20), corrections=[("まちがい", "正解")])
        assert "正解" in srt
        assert "まちがい" not in srt

    def test_time_offset(self):
        segs = [_seg("テスト", 10.0, 12.0)]
        srt_no_offset = build_srt(segs, _cfg(max_chars=20), corrections=[], time_offset=0.0)
        srt_with_offset = build_srt(segs, _cfg(max_chars=20), corrections=[], time_offset=5.0)
        # オフセット有りの開始時刻は 15s
        assert "00:00:15,000" in srt_with_offset
        assert "00:00:10,000" in srt_no_offset

    def test_negative_offset_clamped_to_zero(self):
        segs = [_seg("テスト", 1.0, 2.0)]
        # offset=-5 → start=max(0, 1-5)=0
        srt = build_srt(segs, _cfg(max_chars=20), corrections=[], time_offset=-5.0)
        assert "00:00:00,000" in srt

    def test_multiple_segments_sequential_index(self):
        segs = [_seg("一つ目", 0.0, 1.0), _seg("二つ目", 1.0, 2.0), _seg("三つ目", 2.0, 3.0)]
        srt = build_srt(segs, _cfg(max_chars=20), corrections=[])
        assert "\n1\n" in srt or srt.startswith("1\n")
        assert "\n2\n" in srt
        assert "\n3\n" in srt

    def test_long_text_wrapped(self):
        long_text = "今日はとても良い天気で、気持ちよく過ごせました。"
        segs = [_seg(long_text, 0.0, 5.0)]
        srt = build_srt(segs, _cfg(max_chars=12), corrections=[])
        # max_chars=12 → 改行が入るはず
        # SRT は \n を改行として使う
        lines_after_timing = srt.split("\n")[2:]  # index行とtiming行をスキップ
        text_block = "\n".join(lines_after_timing).strip()
        assert "\n" in text_block or len(long_text) <= 12


# ======================================================================
# build_ass
# ======================================================================
class TestBuildAss:
    def test_header_contains_script_info(self):
        segs = [_seg("テスト")]
        ass = build_ass(segs, _cfg(), corrections=[])
        assert "[Script Info]" in ass
        assert "ScriptType: v4.00+" in ass

    def test_header_contains_style(self):
        ass = build_ass([_seg("テスト")], _cfg(), corrections=[])
        assert "[V4+ Styles]" in ass
        assert "Style: Telop," in ass

    def test_dialogue_line_present(self):
        ass = build_ass([_seg("こんにちは", 0.0, 2.0)], _cfg(), corrections=[])
        assert "Dialogue:" in ass
        assert "こんにちは" in ass

    def test_empty_segment_skipped(self):
        segs = [_seg("", 0.0, 1.0), _seg("内容あり", 1.0, 2.0)]
        ass = build_ass(segs, _cfg(), corrections=[])
        dialogue_lines = [l for l in ass.splitlines() if l.startswith("Dialogue:")]
        assert len(dialogue_lines) == 1

    def test_speaker_style_in_header(self):
        segs = [_seg("台詞", 0.0, 1.0, speaker="SPEAKER_00")]
        ass = build_ass(segs, _cfg(), corrections=[])
        assert "Style: SPEAKER_00," in ass
        assert "Dialogue: 0," in ass
        assert "SPEAKER_00,," in ass

    def test_newline_encoded_as_backslash_n(self):
        # split_long_line の \n → ASS の \N
        long_text = "今日はとても良い天気で、気持ちよく過ごせました。"
        segs = [_seg(long_text, 0.0, 5.0)]
        ass = build_ass(segs, _cfg(max_chars=12), corrections=[])
        dialogue = next(l for l in ass.splitlines() if l.startswith("Dialogue:"))
        # \N があるか、またはテキストが短くて改行不要か確認
        text_part = dialogue.split(",,")[-1]
        # \N が入っていれば改行済み、なければ元テキストが短かった
        assert "\\N" in text_part or len(long_text) <= 12

    def test_fade_tag_when_fade_ms_set(self):
        cfg = _deep_merge(_DEFAULT_CONFIG, {"style": {"fade_ms": 200}})
        ass = build_ass([_seg("フェード", 0.0, 2.0)], cfg, corrections=[])
        assert "\\fad(200,200)" in ass

    def test_no_fade_tag_when_zero(self):
        cfg = _deep_merge(_DEFAULT_CONFIG, {"style": {"fade_ms": 0}})
        ass = build_ass([_seg("フェードなし", 0.0, 2.0)], cfg, corrections=[])
        assert "\\fad" not in ass

    def test_resolution_in_header(self):
        cfg = _deep_merge(_DEFAULT_CONFIG, {"style": {"resolution": {"width": 1280, "height": 720}}})
        ass = build_ass([_seg("テスト")], cfg, corrections=[])
        assert "PlayResX: 1280" in ass
        assert "PlayResY: 720" in ass

    def test_corrections_applied_in_ass(self):
        segs = [_seg("まちがい", 0.0, 1.0)]
        ass = build_ass(segs, _cfg(), corrections=[("まちがい", "正解")])
        assert "正解" in ass
        assert "まちがい" not in ass


# ======================================================================
# score モジュール自体のテスト
# ======================================================================
class TestScoreModule:
    def test_levenshtein_identical(self):
        from score import levenshtein
        assert levenshtein("abc", "abc") == 0

    def test_levenshtein_empty(self):
        from score import levenshtein
        assert levenshtein("", "abc") == 3
        assert levenshtein("abc", "") == 3

    def test_levenshtein_one_edit(self):
        from score import levenshtein
        assert levenshtein("kitten", "sitten") == 1

    def test_parse_srt_text_basic(self):
        from score import parse_srt_text
        srt = "1\n00:00:00,000 --> 00:00:02,000\nこんにちは\n\n2\n00:00:02,000 --> 00:00:04,000\n世界\n"
        text = parse_srt_text(srt)
        assert text == "こんにちは世界"

    def test_parse_srt_text_multiline_segment(self):
        from score import parse_srt_text
        srt = "1\n00:00:00,000 --> 00:00:02,000\n行一\n行二\n"
        text = parse_srt_text(srt)
        assert text == "行一行二"

    def test_score_srt_identical(self):
        from score import score_srt
        srt = "1\n00:00:00,000 --> 00:00:02,000\nテスト\n"
        result = score_srt(srt, srt)
        assert result.cer == 0.0

    def test_score_srt_one_char_diff(self):
        from score import score_srt
        hyp = "1\n00:00:00,000 --> 00:00:02,000\nテスト\n"
        ref = "1\n00:00:00,000 --> 00:00:02,000\nテスツ\n"
        result = score_srt(hyp, ref)
        assert result.edit_distance == 1
        assert result.cer == pytest.approx(1 / 3, abs=1e-6)

    def test_normalize_strips_spaces(self):
        from score import normalize
        assert normalize("テ ス ト") == "テスト"

    def test_normalize_fullwidth_ascii(self):
        from score import normalize
        assert normalize("ＡＢＣ") == "ABC"


import pytest
