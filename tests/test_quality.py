"""tests/test_quality.py — テロップ品質リグレッションテスト

## 仕組み

tests/fixtures/ 以下のファイルペアを自動探索して CER を計算し、
閾値を超えたらテスト失敗にする。

### フィクスチャ構成

    tests/fixtures/
        ep01_ref.srt      ← 人手確認済みの正解 SRT (ゴールデン)
        ep01_hyp.srt      ← 最後に Whisper が生成した SRT (git 管理)
        ep01.json         ← (任意) { "cer_threshold": 0.08, "description": "..." }

    ↑ ep01_hyp.srt が存在しない場合、そのフィクスチャはスキップされる。
    ↑ ep01_ref.srt だけ置いて ep01_hyp.srt を置かない = "参照のみ登録" 状態。

## ワークフロー

1. エピソードを処理する:
       python auto_telop.py --audio ep01.wav --video ep01.mp4 --output ep01.mp4
   → ep01.srt が生成される

2. 初回: 生成された SRT を人手で確認し、正解ファイルとして保存:
       cp ep01.srt tests/fixtures/ep01_ref.srt
   必要なら誤字を修正してから保存する。

3. 同じ生成物を仮説ファイルとしても保存 (初回ベースライン):
       cp ep01.srt tests/fixtures/ep01_hyp.srt

4. テストを実行:
       pytest tests/test_quality.py -v

5. 設定変更・Whisper バージョン更新後に再処理したら:
       python score_transcription.py ep01_new.srt tests/fixtures/ep01_ref.srt
   で CER を確認し、改善していれば ep01_hyp.srt を更新してコミット。
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from score import ScoreResult, score_srt

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CER_THRESHOLD_DEFAULT = 0.10  # デフォルト閾値: 10%


# ----------------------------------------------------------------------
# フィクスチャ探索
# ----------------------------------------------------------------------
def _discover_fixture_cases() -> list[tuple[str, Path, Path, float, str]]:
    """(name, hyp_path, ref_path, threshold, description) のリストを返す"""
    if not FIXTURES_DIR.exists():
        return []

    cases = []
    for ref_path in sorted(FIXTURES_DIR.glob("*_ref.srt")):
        stem = ref_path.stem[:-4]  # "_ref" を除いたベース名
        hyp_path = FIXTURES_DIR / f"{stem}_hyp.srt"
        meta_path = FIXTURES_DIR / f"{stem}.json"

        if not hyp_path.exists():
            # hyp がない = 参照のみ登録済み、まだベースラインなし → スキップ
            continue

        threshold = CER_THRESHOLD_DEFAULT
        description = ""
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            threshold = float(meta.get("cer_threshold", threshold))
            description = meta.get("description", "")

        cases.append((stem, hyp_path, ref_path, threshold, description))

    return cases


_FIXTURE_CASES = _discover_fixture_cases()


# ----------------------------------------------------------------------
# パラメータ化テスト
# ----------------------------------------------------------------------
def _fixture_id(case):
    return case[0]  # stem を ID として使う


@pytest.mark.parametrize(
    "name,hyp_path,ref_path,threshold,description",
    _FIXTURE_CASES if _FIXTURE_CASES else [("_no_fixtures", None, None, None, None)],
    ids=[c[0] for c in _FIXTURE_CASES] if _FIXTURE_CASES else ["_no_fixtures"],
)
def test_transcription_quality(
    name: str,
    hyp_path: "Path | None",
    ref_path: "Path | None",
    threshold: "float | None",
    description: "str | None",
):
    if hyp_path is None:
        pytest.skip(
            "tests/fixtures/ にフィクスチャがありません。"
            "README.md の手順で ep01_ref.srt / ep01_hyp.srt を追加してください。"
        )

    hyp_srt = hyp_path.read_text(encoding="utf-8")
    ref_srt = ref_path.read_text(encoding="utf-8")

    result: ScoreResult = score_srt(hyp_srt, ref_srt)

    info = f"[{name}]"
    if description:
        info += f" {description}"
    print(f"\n{info} {result.summary()}")

    assert result.cer <= threshold, (
        f"\n{info}\n"
        f"  CER {result.cer:.3%} が閾値 {threshold:.3%} を超えました\n"
        f"  編集距離: {result.edit_distance} / 参照文字数: {result.ref_chars}\n"
        f"  hyp: {hyp_path.name}\n"
        f"  ref: {ref_path.name}\n"
        f"  改善した場合は ep01_hyp.srt を更新してコミットしてください。"
    )


# ----------------------------------------------------------------------
# 追加: フィクスチャが存在するときだけ実行する結果サマリ
# ----------------------------------------------------------------------
def test_fixture_summary(capsys):
    """全フィクスチャの CER を一覧表示する(失敗しない情報テスト)"""
    if not _FIXTURE_CASES:
        pytest.skip("フィクスチャなし")

    rows = []
    for name, hyp_path, ref_path, threshold, description in _FIXTURE_CASES:
        result = score_srt(
            hyp_path.read_text(encoding="utf-8"),
            ref_path.read_text(encoding="utf-8"),
        )
        status = "OK" if result.cer <= threshold else "NG"
        rows.append(
            f"  {status}  {name:<20s}  CER={result.cer:.3f} ({result.cer:.1%})"
            f"  threshold={threshold:.1%}  edit={result.edit_distance}"
        )

    with capsys.disabled():
        print("\n=== テロップ品質サマリ ===")
        for row in rows:
            print(row)
        print("=========================")
