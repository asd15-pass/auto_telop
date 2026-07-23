"""tests/test_wordlist.py — load_wordlist / correct_text のユニットテスト"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from auto_telop import correct_text, load_wordlist


def test_load_wordlist_empty(tmp_path):
    """wordlist.csv が存在しない場合は空リストを返す"""
    result = load_wordlist(str(tmp_path / "nonexistent.csv"))
    assert result == []


def test_load_wordlist_sorted_longest_first(tmp_path):
    """長い語が短い語より先に並ぶことを確認"""
    csv_path = tmp_path / "wordlist.csv"
    csv_path.write_text("東京,東京\n東京タワー,東京タワー\nタワー,タワー\n", encoding="utf-8")
    result = load_wordlist(str(csv_path))
    # 長さ: 東京タワー(5) > タワー(3) > 東京(2)
    assert result[0][0] == "東京タワー"
    assert result[1][0] == "タワー"
    assert result[2][0] == "東京"


def test_correct_text_longest_match_wins():
    """短い語が先に適用されて長い語の補正が壊れないことを確認"""
    corrections = [("東京タワー", "TOWER"), ("東京", "TOKYO")]
    text = "東京タワーに行った"
    result = correct_text(text, corrections)
    assert result == "TOWERに行った", f"想定外: {result}"


def test_correct_text_short_key_only():
    """短い語だけ含む文字列は短い語で補正される"""
    corrections = [("東京タワー", "TOWER"), ("東京", "TOKYO")]
    text = "東京に行った"
    result = correct_text(text, corrections)
    assert result == "TOKYOに行った", f"想定外: {result}"


def test_correct_text_empty_corrections():
    """補正ルールが空のとき元のテキストがそのまま返る"""
    assert correct_text("テスト", []) == "テスト"


def test_load_wordlist_skips_comments(tmp_path):
    """# で始まる行はスキップされる"""
    csv_path = tmp_path / "wordlist.csv"
    csv_path.write_text("# コメント行\n誤字,正字\n", encoding="utf-8")
    result = load_wordlist(str(csv_path))
    assert len(result) == 1
    assert result[0] == ("誤字", "正字")
