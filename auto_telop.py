#!/usr/bin/env python3
"""
auto_telop.py
--------------
別撮りの「音声」と「動画」から、自動文字起こしでテロップ(字幕)付きの動画を作るスクリプト。

やること:
1. 音声を faster-whisper で文字起こし(タイムスタンプ付き)
2. テロップ用に長い文を自動改行
3. ASS字幕ファイルを生成(フォント/色/位置などはASS_HEADERで自由に調整可)
4. (任意) 動画の内蔵マイク音と音声ファイルを相互相関でマッチングし、自動でズレ(オフセット)を検出
5. ffmpegで 動画 + 正式音声 + 字幕 を合成して1本のmp4に書き出す

必要な準備:
  pip install faster-whisper scipy numpy
  ffmpeg を別途インストールし、PATHから呼べるようにしておく

使い方の例:
  # まずは自動同期なしで、手動オフセットを指定して実行
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 --offset 1.3

  # 動画に環境音(マイク音)が入っている場合は自動同期を試す
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 --autosync

  # モデルサイズや1行あたりの文字数を調整
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 \
      --model medium --max-chars 18
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path


# ----------------------------------------------------------------------
# 1. 文字起こし
# ----------------------------------------------------------------------
def transcribe(audio_path: str, model_size: str = "large-v3", language: str = "ja"):
    """faster-whisperで音声を文字起こしし、セグメント一覧を返す"""
    from faster_whisper import WhisperModel

    print(f"[whisper] モデル読み込み中: {model_size}")
    model = WhisperModel(model_size, device="auto", compute_type="auto")

    print("[whisper] 文字起こし中(音声の長さによって数分かかります)...")
    segments, info = model.transcribe(
        audio_path,
        language=language,
        word_timestamps=True,
        vad_filter=True,          # 無音区間をスキップして精度アップ
        vad_parameters=dict(min_silence_duration_ms=400),
    )
    segments = list(segments)
    print(f"[whisper] 完了。検出言語: {info.language} / セグメント数: {len(segments)}")
    return segments


# ----------------------------------------------------------------------
# 2. テロップ整形(長文の自動改行)
# ----------------------------------------------------------------------
def split_long_line(text: str, max_chars: int = 20) -> str:
    """日本語テロップ向けに、句読点や区切りの良いところで改行を入れる"""
    breakpoints = "。、！？」』・ "
    lines = []
    current = ""
    for ch in text:
        current += ch
        if len(current) >= max_chars and ch in breakpoints:
            lines.append(current)
            current = ""
        elif len(current) >= max_chars + 6:
            # 区切り文字が見つからないまま長くなりすぎた場合は強制改行
            lines.append(current)
            current = ""
    if current:
        lines.append(current)
    return "\n".join(lines) if lines else text


# ----------------------------------------------------------------------
# 3. ASS字幕生成
# ----------------------------------------------------------------------
def seconds_to_ass_time(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:01d}:{m:02d}:{s:05.2f}"


# スタイルはここで自由に調整してください
#   Fontsize / PrimaryColour(文字色) / OutlineColour(縁取り) / BackColour(背景ボックス)
#   Alignment: 2=下中央, 8=上中央, 5=中央
ASS_HEADER = """[Script Info]
Title: Auto Telop
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Telop,Noto Sans JP,64,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,4,0,2,40,40,60,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass(segments, max_chars: int = 20) -> str:
    lines = [ASS_HEADER]
    for seg in segments:
        text = seg.text.strip().replace("\n", "")
        if not text:
            continue
        wrapped = split_long_line(text, max_chars).replace("\n", "\\N")
        start = seconds_to_ass_time(seg.start)
        end = seconds_to_ass_time(seg.end)
        lines.append(f"Dialogue: 0,{start},{end},Telop,,0,0,0,,{wrapped}")
    return "\n".join(lines)


# ----------------------------------------------------------------------
# 4. 音声と動画の自動同期(オプション)
# ----------------------------------------------------------------------
def find_offset(video_path: str, audio_path: str, sr: int = 16000, max_sec: int = 60) -> float:
    """
    動画に内蔵されている音声(マイク音等)と、別録りの音声ファイルを
    相互相関でマッチングし、音声ファイルを動画に対して何秒ずらすべきかを返す。

    戻り値が正: 音声ファイルは動画より「進んでいる」→ 音声を遅らせる必要がある
    戻り値が負: 音声ファイルは動画より「遅れている」→ 音声を早める必要がある

    前提: 動画側にも(小さくてよい)音が録れていること。無音撮りの動画では使えません。
    """
    import numpy as np
    from scipy.io import wavfile
    from scipy.signal import correlate

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_video_audio = str(Path(tmpdir) / "video_audio.wav")
        tmp_audio = str(Path(tmpdir) / "audio.wav")

        subprocess.run(
            ["ffmpeg", "-y", "-i", str(video_path), "-t", str(max_sec),
             "-ar", str(sr), "-ac", "1", tmp_video_audio],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(audio_path), "-t", str(max_sec),
             "-ar", str(sr), "-ac", "1", tmp_audio],
            check=True, capture_output=True,
        )

        _, a = wavfile.read(tmp_video_audio)  # 動画側(基準)
        _, b = wavfile.read(tmp_audio)        # 音声ファイル側(ずらす対象)
        a = a.astype(np.float32)
        b = b.astype(np.float32)

        corr = correlate(b, a, mode="full")
        lag = corr.argmax() - (len(a) - 1)
        offset = lag / sr
        return offset


# ----------------------------------------------------------------------
# 5. ffmpegで合成
# ----------------------------------------------------------------------
def mux_with_ffmpeg(video_path: str, audio_path: str, ass_path: str,
                     output_path: str, offset: float = 0.0):
    """
    video_path: 映像(この動画自体の音声は使わず、字幕だけ焼き込む)
    audio_path: 正式に使う音声(ラジオ音源)
    offset: audio_path を何秒ずらして合わせるか(正=音声を遅らせる)
    """
    ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")

    cmd = ["ffmpeg", "-y", "-i", str(video_path)]

    if offset > 0:
        cmd += ["-itsoffset", str(offset), "-i", str(audio_path)]
    elif offset < 0:
        # 音声を早めたい場合は音声側の頭をトリムする
        cmd += ["-ss", str(-offset), "-i", str(audio_path)]
    else:
        cmd += ["-i", str(audio_path)]

    cmd += [
        "-filter_complex", f"[0:v]ass='{ass_escaped}'[v]",
        "-map", "[v]", "-map", "1:a",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(output_path),
    ]
    print("[ffmpeg] 合成コマンド:", " ".join(cmd))
    subprocess.run(cmd, check=True)


# ----------------------------------------------------------------------
# main
# ----------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="音声からテロップを自動生成し動画に合成する")
    parser.add_argument("--audio", required=True, help="ラジオ音声ファイル(wav/mp3等)")
    parser.add_argument("--video", required=True, help="映像ファイル(mp4等)")
    parser.add_argument("--output", required=True, help="出力先mp4パス")
    parser.add_argument("--offset", type=float, default=0.0,
                         help="音声を動画に対して何秒ずらすか(--autosyncを使わない場合に手動指定)")
    parser.add_argument("--autosync", action="store_true",
                         help="動画の内蔵音声を使って自動でオフセットを検出する")
    parser.add_argument("--model", default="large-v3",
                         help="whisperモデルサイズ (tiny/base/small/medium/large-v3 など)")
    parser.add_argument("--max-chars", type=int, default=20,
                         help="テロップ1行あたりの目安文字数")
    args = parser.parse_args()

    offset = args.offset
    if args.autosync:
        print("[sync] 自動同期を試みます...")
        try:
            offset = find_offset(args.video, args.audio)
            print(f"[sync] 検出オフセット: {offset:+.2f}秒")
        except Exception as e:
            print(f"[sync] 自動同期に失敗しました: {e}", file=sys.stderr)
            print("[sync] --offset を手動で指定して再実行してください。", file=sys.stderr)
            sys.exit(1)

    segments = transcribe(args.audio, model_size=args.model)

    print("[ass] 字幕ファイル生成中...")
    ass_content = build_ass(segments, max_chars=args.max_chars)
    ass_path = Path(args.output).with_suffix(".ass")
    ass_path.write_text(ass_content, encoding="utf-8")
    print(f"[ass] 出力: {ass_path}")

    print("[ffmpeg] 動画に合成中...")
    mux_with_ffmpeg(args.video, args.audio, str(ass_path), args.output, offset=offset)
    print(f"[done] 完成: {args.output}")


if __name__ == "__main__":
    main()
