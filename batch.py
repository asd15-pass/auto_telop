#!/usr/bin/env python3
"""
batch.py — 複数回分のラジオ収録をまとめて自動テロップ処理する

使い方の例:
  # ディレクトリ内のペアをまとめて処理
  python batch.py --dir ./episodes

  # バッチリスト YAML を使う
  python batch.py --list batch_list.yaml

ディレクトリモードの命名規則:
  episodes/
    ep01_audio.wav   +  ep01_video.mp4  ->  ep01_out.mp4
    ep02_audio.wav   +  ep02_video.mp4  ->  ep02_out.mp4
  ※ ステム名から "_audio" "_voice" "_radio" を除いた文字列で映像ファイルをマッチングします

バッチリスト YAML の形式:
  - audio: ep01_radio.wav
    video: ep01_cam.mp4
    output: out/ep01.mp4
    # offset: 省略 → 動画内蔵音声との相互相関で自動同期
    # offset: 0    → オフセット補正なし（動画に内蔵音声がない場合）
    # offset: 1.3  → 手動指定（秒）
  - audio: ep02_radio.wav
    video: ep02_cam.mp4
    output: out/ep02.mp4
    no_burn: true    # 任意。字幕を焼かずSRT/ASSのみ出力（Filmora向け）
"""

import argparse
import subprocess
import sys
from pathlib import Path

try:
    import yaml as _yaml
    _HAS_YAML = True
except ImportError:
    _HAS_YAML = False


def find_pairs_in_dir(directory: Path, audio_suffix: str, video_suffix: str) -> list[dict]:
    pairs = []
    for af in sorted(directory.glob(f"*{audio_suffix}")):
        stem = af.stem
        for remove in ("_audio", "_voice", "_radio"):
            stem = stem.replace(remove, "")
        candidates = list(directory.glob(f"*{stem}*{video_suffix}"))
        if not candidates:
            print(f"[batch] 対応する映像が見つかりません: {af.name} → スキップ", file=sys.stderr)
            continue
        pairs.append({
            "audio": str(af),
            "video": str(candidates[0]),
            "output": str(directory / f"{stem}_out.mp4"),
        })
    return pairs


def run_pair(pair: dict, common_args: list[str]) -> bool:
    cmd = [
        sys.executable, "auto_telop.py",
        "--audio", pair["audio"],
        "--video", pair["video"],
        "--output", pair["output"],
    ] + common_args

    # offset キーが存在する場合のみ --offset を渡す
    # 省略 → auto_telop.py が自動同期を実行
    # 0    → オフセットなし
    # 数値  → 手動指定
    if "offset" in pair:
        cmd += ["--offset", str(pair["offset"])]

    if pair.get("no_burn"):
        cmd.append("--no-burn")

    print(f"\n{'='*60}")
    print(f"[batch] 処理開始: {Path(pair['audio']).name}")
    print(f"{'='*60}")
    return subprocess.run(cmd).returncode == 0


def main():
    parser = argparse.ArgumentParser(description="複数回分のラジオ収録をまとめてテロップ処理する")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dir", help="エピソードが入ったディレクトリ")
    source.add_argument("--list", help="バッチリスト YAMLファイル")
    parser.add_argument("--audio-suffix", default=".wav", help="音声ファイルの拡張子 (デフォルト: .wav)")
    parser.add_argument("--video-suffix", default=".mp4", help="映像ファイルの拡張子 (デフォルト: .mp4)")
    parser.add_argument("--config", default=None, help="設定ファイルのパス")
    parser.add_argument("--wordlist", default=None, help="誤字補正辞書CSVのパス")
    parser.add_argument("--model", default=None, help="whisperモデルサイズ")
    parser.add_argument("--initial-prompt", default=None, help="Whisper へのヒントテキスト（全エピソード共通）")
    parser.add_argument("--no-burn", action="store_true", help="字幕を焼かずクリーン動画+SRT/ASSを出力（全エピソード共通）")
    parser.add_argument("--diarize", action="store_true", help="話者分離を有効化")
    args = parser.parse_args()

    if args.list:
        if not _HAS_YAML:
            print("[batch] --list を使うには pyyaml が必要です: pip install pyyaml", file=sys.stderr)
            sys.exit(1)
        with open(args.list, encoding="utf-8") as f:
            pairs = _yaml.safe_load(f)
    else:
        pairs = find_pairs_in_dir(Path(args.dir), args.audio_suffix, args.video_suffix)

    if not pairs:
        print("[batch] 処理対象が見つかりませんでした。", file=sys.stderr)
        sys.exit(1)

    print(f"[batch] 対象: {len(pairs)} 件")

    common_args: list[str] = []
    if args.config:
        common_args += ["--config", args.config]
    if args.wordlist:
        common_args += ["--wordlist", args.wordlist]
    if args.model:
        common_args += ["--model", args.model]
    if args.initial_prompt:
        common_args += ["--initial-prompt", args.initial_prompt]
    if args.no_burn:
        common_args.append("--no-burn")
    if args.diarize:
        common_args.append("--diarize")

    results: list[tuple[str, bool]] = []
    for i, pair in enumerate(pairs, 1):
        print(f"\n[batch] {i}/{len(pairs)} 件目...")
        ok = run_pair(pair, common_args)
        results.append((pair["output"], ok))

    print(f"\n{'='*60}")
    print("[batch] 完了レポート")
    print(f"{'='*60}")
    for output, ok in results:
        mark = "✓" if ok else "✗"
        print(f"  {mark} {output}")
    success = sum(1 for _, ok in results if ok)
    print(f"\n  {success}/{len(results)} 件成功")
    if success < len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
