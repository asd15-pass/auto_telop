"""tests/score.py — テロップ品質スコアリングユーティリティ

CER (Character Error Rate) を使って仮説 SRT と参照 SRT を比較する。
日本語はスペース区切りがないため WER より CER の方が適切。

CER = edit_distance(hyp, ref) / len(ref)
"""
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


# ----------------------------------------------------------------------
# Levenshtein 距離
# ----------------------------------------------------------------------
def levenshtein(a: str, b: str) -> int:
    """文字単位の編集距離(Wagner-Fischer DP、O(n) 空間)"""
    m, n = len(a), len(b)
    if m == 0:
        return n
    if n == 0:
        return m
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, n + 1):
            temp = dp[j]
            if a[i - 1] == b[j - 1]:
                dp[j] = prev
            else:
                dp[j] = 1 + min(prev, dp[j], dp[j - 1])
            prev = temp
    return dp[n]


# ----------------------------------------------------------------------
# SRT テキスト抽出
# ----------------------------------------------------------------------
_TIMING_RE = re.compile(r"^\d{1,2}:\d{2}:\d{2}[,.:]\d{2,3}\s*-->")
_INDEX_RE = re.compile(r"^\d+$")


def parse_srt_text(srt_content: str) -> str:
    """SRT ファイルから字幕テキストだけを取り出して結合する。

    インデックス行・タイムコード行・空行を除外し、
    句読点・改行は保持した上で全セグメントのテキストを連結する。
    """
    result: list[str] = []
    state = "index"  # index → timing → text → (blank→index)

    for raw_line in srt_content.splitlines():
        line = raw_line.strip()

        if not line:
            state = "index"
            continue

        if state == "index" and _INDEX_RE.match(line):
            state = "timing"
            continue

        if state == "timing" and _TIMING_RE.match(line):
            state = "text"
            continue

        if state == "text":
            result.append(line)

    return "".join(result)


# ----------------------------------------------------------------------
# 正規化(比較前の前処理)
# ----------------------------------------------------------------------
_NORMALIZE_RE = re.compile(r"[\s\u3000]+")  # 全角スペース含む空白


def normalize(text: str) -> str:
    """比較用に空白を除去し、全角ASCII → 半角に正規化する。"""
    text = _NORMALIZE_RE.sub("", text)
    # 全角英数字 → 半角
    text = text.translate(str.maketrans(
        "０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ",
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
    ))
    return text


# ----------------------------------------------------------------------
# スコア結果
# ----------------------------------------------------------------------
@dataclass
class ScoreResult:
    cer: float
    edit_distance: int
    hyp_chars: int
    ref_chars: int
    hyp_text: str
    ref_text: str

    def summary(self) -> str:
        return (
            f"CER={self.cer:.3f} ({self.cer:.1%})  "
            f"edit={self.edit_distance}  "
            f"hyp={self.hyp_chars}chars  ref={self.ref_chars}chars"
        )


# ----------------------------------------------------------------------
# SRT 同士のスコアリング
# ----------------------------------------------------------------------
def score_srt(hyp_srt: str, ref_srt: str, *, normalize_text: bool = True) -> ScoreResult:
    """仮説 SRT と参照 SRT の CER を計算して返す。"""
    hyp = parse_srt_text(hyp_srt)
    ref = parse_srt_text(ref_srt)

    if normalize_text:
        hyp = normalize(hyp)
        ref = normalize(ref)

    dist = levenshtein(hyp, ref)
    cer = dist / len(ref) if ref else (0.0 if not hyp else 1.0)

    return ScoreResult(
        cer=cer,
        edit_distance=dist,
        hyp_chars=len(hyp),
        ref_chars=len(ref),
        hyp_text=hyp,
        ref_text=ref,
    )


# ----------------------------------------------------------------------
# プレーンテキスト同士のスコアリング(SRT でない場合)
# ----------------------------------------------------------------------
def score_text(hyp: str, ref: str, *, normalize_text: bool = True) -> ScoreResult:
    if normalize_text:
        hyp = normalize(hyp)
        ref = normalize(ref)
    dist = levenshtein(hyp, ref)
    cer = dist / len(ref) if ref else (0.0 if not hyp else 1.0)
    return ScoreResult(
        cer=cer,
        edit_distance=dist,
        hyp_chars=len(hyp),
        ref_chars=len(ref),
        hyp_text=hyp,
        ref_text=ref,
    )
