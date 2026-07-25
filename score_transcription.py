#!/usr/bin/env python3
"""score_transcription.py — テロップ品質スコアリング CLI

使い方:
  python score_transcription.py <hyp.srt> <ref.srt> [オプション]

例:
  # CER を確認する
  python score_transcription.py ep01.srt tests/fixtures/ep01_ref.srt

  # スコアが良ければベースラインを更新する
  python score_transcription.py ep01.srt tests/fixtures/ep01_ref.srt --update-hyp ep01

  # テキストの差分も表示する
  python score_transcription.py ep01.srt tests/fixtures/ep01_ref.srt --diff
"""

import argparse
import difflib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tests"))
from score import ScoreResult, parse_srt_text, score_srt


def show_diff(hyp: str, ref: str, context: int = 3) -> None:
    """文字単位の差分を unified diff 風に表示する"""
    hyp_lines = list(hyp)
    ref_lines = list(ref)

    sm = difflib.SequenceMatcher(None, hyp_lines, ref_lines)
    changes = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        hyp_chunk = "".join(hyp_lines[i1:i2])
        ref_chunk = "".join(ref_lines[j1:j2])
        changes.append((tag, hyp_chunk, ref_chunk))

    if not changes:
        print("  差分なし (完全一致)")
        return

    print(f"  変更箇所: {len(changes)} 件")
    for i, (tag, hyp_chunk, ref_chunk) in enumerate(changes[:30], 1):
        if tag == "replace":
            print(f"  [{i:02d}] 置換: 「{hyp_chunk}」→「{ref_chunk}」")
        elif tag == "delete":
            print(f"  [{i:02d}] 削除: 「{hyp_chunk}」")
        elif tag == "insert":
            print(f"  [{i:02d}] 追加: 「{ref_chunk}」")
    if len(changes) > 30:
        print(f"  ... 他 {len(changes) - 30} 件")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SRT ファイル同士の CER (Character Error Rate) を計算する",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("hyp", help="仮説 SRT (Whisper が生成したファイル)")
    parser.add_argument("ref", help="参照 SRT (人手確認済みのゴールデンファイル)")
    parser.add_argument(
        "--diff", action="store_true", help="文字単位の差分を表示する"
    )
    parser.add_argument(
        "--update-hyp",
        metavar="FIXTURE_STEM",
        help="CER が現在のベースラインより良ければ tests/fixtures/<STEM>_hyp.srt を更新する",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=None,
        help="この CER を超えた場合に終了コード 1 で終了する (例: 0.10)",
    )
    args = parser.parse_args()

    hyp_path = Path(args.hyp)
    ref_path = Path(args.ref)

    if not hyp_path.exists():
        print(f"エラー: 仮説ファイルが見つかりません: {hyp_path}", file=sys.stderr)
        sys.exit(1)
    if not ref_path.exists():
        print(f"エラー: 参照ファイルが見つかりません: {ref_path}", file=sys.stderr)
        sys.exit(1)

    hyp_srt = hyp_path.read_text(encoding="utf-8")
    ref_srt = ref_path.read_text(encoding="utf-8")

    result: ScoreResult = score_srt(hyp_srt, ref_srt)

    print()
    print(f"仮説: {hyp_path}")
    print(f"参照: {ref_path}")
    print()
    print(f"  CER          : {result.cer:.4f} ({result.cer:.2%})")
    print(f"  編集距離      : {result.edit_distance} 文字")
    print(f"  仮説文字数    : {result.hyp_chars}")
    print(f"  参照文字数    : {result.ref_chars}")
    print()

    if args.diff:
        print("--- 差分 ---")
        show_diff(result.hyp_text, result.ref_text)
        print()

    # --update-hyp: 現在のベースラインと比較して改善していれば更新
    if args.update_hyp:
        fixtures_dir = Path(__file__).parent / "tests" / "fixtures"
        current_hyp_path = fixtures_dir / f"{args.update_hyp}_hyp.srt"

        if current_hyp_path.exists():
            current_result = score_srt(
                current_hyp_path.read_text(encoding="utf-8"), ref_srt
            )
            print(f"現在のベースライン CER: {current_result.cer:.4f} ({current_result.cer:.2%})")
            if result.cer < current_result.cer:
                current_hyp_path.write_text(hyp_srt, encoding="utf-8")
                delta = current_result.cer - result.cer
                print(f"更新しました: {current_hyp_path}")
                print(f"改善量: -{delta:.4f} ({delta:.2%})")
            else:
                print("スコアが改善していないため更新しませんでした。")
        else:
            current_hyp_path.write_text(hyp_srt, encoding="utf-8")
            print(f"新規作成しました: {current_hyp_path}")

    # --threshold: 閾値を超えたら失敗
    if args.threshold is not None:
        if result.cer > args.threshold:
            print(
                f"NG: CER {result.cer:.2%} が閾値 {args.threshold:.2%} を超えています",
                file=sys.stderr,
            )
            sys.exit(1)
        else:
            print(f"OK: CER {result.cer:.2%} <= 閾値 {args.threshold:.2%}")


if __name__ == "__main__":
    main()
