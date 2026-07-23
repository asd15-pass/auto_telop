#!/usr/bin/env python3
"""
auto_telop.py
--------------
別撮りの「音声」と「動画」から、自動文字起こしでテロップ(字幕)付きの動画を作るスクリプト。

やること:
1. 音声を faster-whisper (または --diarize 時は whisperX) で文字起こし
2. テロップ用に長い文を自動改行
3. wordlist.csv の誤字補正辞書を適用
4. ASS字幕ファイル + SRTファイルを生成(スタイルは config.yaml で調整可)
5. (任意) 動画の内蔵マイク音と音声ファイルを相互相関で自動同期
6. ffmpeg で 映像 + 正式音声 + 字幕 を合成して1本のmp4に書き出す

使い方の例:
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 --offset 1.3
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 --autosync
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 --diarize
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 --model medium
  python auto_telop.py --audio radio.wav --video cam.mp4 --output out.mp4 --no-burn
    (Filmora等での微修正用: 字幕を焼かずにクリーン動画 + SRT/ASSを出力)

オフセット符号の規約:
  正 = 音声を遅らせる (音声が映像より先に始まっている)
  負 = 音声を早める   (音声が映像より遅れて始まっている)
"""

import argparse
import csv
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

try:
    import yaml as _yaml
    _HAS_YAML = True
except ImportError:
    _HAS_YAML = False


# ----------------------------------------------------------------------
# 共通データ型
# ----------------------------------------------------------------------
@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: str = ""


# ----------------------------------------------------------------------
# 1. 設定読み込み
# ----------------------------------------------------------------------
_DEFAULT_CONFIG: dict = {
    "whisper": {
        "model": "large-v3",
        "language": "ja",
        "max_chars": 20,
        "condition_on_previous_text": False,
        "initial_prompt": "",
        "hotwords": "",
    },
    "style": {
        "resolution": {"width": 1920, "height": 1080},
        "font": "Noto Sans JP",
        "font_size": 64,
        "primary_color": "&H00FFFFFF",
        "outline_color": "&H00000000",
        "back_color": "&H64000000",
        "bold": True,
        "border_style": 1,
        "outline_width": 4,
        "alignment": 2,
        "margin_v": 60,
        "fade_ms": 0,
    },
    "diarize": {
        "hf_token": "",
        "speaker_colors": {
            "SPEAKER_00": "&H00FFFFFF",
            "SPEAKER_01": "&H0000FFFF",
            "SPEAKER_02": "&H00FF00FF",
            "default":    "&H00FFFFFF",
        },
    },
    "encode": {
        "preset": "medium",
        "crf": 20,
        "audio_bitrate": "192k",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    result = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def load_config(config_path: str | None = None) -> dict:
    path = Path(config_path) if config_path else Path("config.yaml")
    if not path.exists():
        return _DEFAULT_CONFIG
    if not _HAS_YAML:
        print("[config] config.yaml が見つかりましたが pyyaml が未インストールです。デフォルト設定を使用します。", file=sys.stderr)
        return _DEFAULT_CONFIG
    with path.open(encoding="utf-8") as f:
        user_cfg = _yaml.safe_load(f) or {}
    cfg = _deep_merge(_DEFAULT_CONFIG, user_cfg)
    print(f"[config] {path} を読み込みました")
    return cfg


# ----------------------------------------------------------------------
# 2. 誤字補正辞書
# ----------------------------------------------------------------------
def load_wordlist(wordlist_path: str | None = None) -> list[tuple[str, str]]:
    path = Path(wordlist_path) if wordlist_path else Path("wordlist.csv")
    if not path.exists():
        return []
    corrections: list[tuple[str, str]] = []
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if len(row) >= 2 and not row[0].startswith("#"):
                corrections.append((row[0].strip(), row[1].strip()))
    corrections.sort(key=lambda x: len(x[0]), reverse=True)
    print(f"[wordlist] {len(corrections)} 件の補正ルールを読み込みました")
    return corrections


def correct_text(text: str, corrections: list[tuple[str, str]]) -> str:
    for wrong, right in corrections:
        text = text.replace(wrong, right)
    return text


# ----------------------------------------------------------------------
# 3. 文字起こし (faster-whisper)
# ----------------------------------------------------------------------
def transcribe(audio_path: str, cfg: dict, initial_prompt: str | None = None) -> list[Segment]:
    """faster-whisper で音声を文字起こしし、セグメント一覧を返す"""
    from faster_whisper import WhisperModel

    wcfg = cfg["whisper"]
    model_size = wcfg["model"]
    language = wcfg["language"]
    beam_size = int(wcfg.get("beam_size", 5))
    temperature = wcfg.get("temperature", 0)
    repetition_penalty = float(wcfg.get("repetition_penalty", 1.0))
    vad_min_silence_ms = int(wcfg.get("vad_min_silence_ms", 400))
    condition_on_previous_text = bool(wcfg.get("condition_on_previous_text", False))
    # CLI --initial-prompt が指定されていればそちらを優先、なければ config の値を使う
    if initial_prompt is None:
        initial_prompt = wcfg.get("initial_prompt") or None
    hotwords = wcfg.get("hotwords") or None

    print(f"[whisper] モデル読み込み中: {model_size} (beam={beam_size})")
    model = WhisperModel(model_size, device="auto", compute_type="auto")

    if initial_prompt:
        print(f"[whisper] initial_prompt 使用 ({len(initial_prompt)} 文字)")
    if hotwords:
        print(f"[whisper] hotwords 使用: {hotwords}")

    print("[whisper] 文字起こし中(音声の長さによって数分かかります)...")
    raw_segments, info = model.transcribe(
        audio_path,
        language=language,
        beam_size=beam_size,
        temperature=temperature,
        repetition_penalty=repetition_penalty,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=vad_min_silence_ms),
        condition_on_previous_text=condition_on_previous_text,
        initial_prompt=initial_prompt,
        hotwords=hotwords,
    )
    segments = [Segment(start=s.start, end=s.end, text=s.text) for s in raw_segments]
    print(f"[whisper] 完了。検出言語: {info.language} / セグメント数: {len(segments)}")
    return segments


# ----------------------------------------------------------------------
# 3b. 文字起こし + 話者分離 (whisperX)
# ----------------------------------------------------------------------
def transcribe_with_diarize(audio_path: str, cfg: dict) -> list[Segment]:
    """whisperX で文字起こし + 話者分離を行う。HuggingFace token が必要。"""
    try:
        import whisperx
    except ImportError:
        print(
            "[diarize] whisperx が未インストールです。\n"
            "  pip install whisperx",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        device = "cpu"
    compute_type = "float16" if device == "cuda" else "int8"

    model_size = cfg["whisper"]["model"]
    language = cfg["whisper"]["language"]
    hf_token = cfg["diarize"]["hf_token"]

    if not hf_token:
        print(
            "[diarize] config.yaml の diarize.hf_token に HuggingFace アクセストークンを設定してください。\n"
            "  取得先: https://huggingface.co/settings/tokens\n"
            "  また pyannote/speaker-diarization-3.1 の利用規約への同意も必要です。",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"[whisperX] モデル読み込み中: {model_size} (device={device})")
    model = whisperx.load_model(model_size, device, compute_type=compute_type, language=language)

    print("[whisperX] 文字起こし中...")
    audio = whisperx.load_audio(audio_path)
    result = model.transcribe(audio, language=language)

    print("[whisperX] アライメント中...")
    model_a, metadata = whisperx.load_align_model(language_code=language, device=device)
    result = whisperx.align(result["segments"], model_a, metadata, audio, device=device)

    print("[whisperX] 話者分離中...")
    diarize_model = whisperx.DiarizationPipeline(use_auth_token=hf_token, device=device)
    diarize_segments = diarize_model(audio)
    result = whisperx.assign_word_speakers(diarize_segments, result)

    segments = [
        Segment(
            start=s["start"],
            end=s["end"],
            text=s.get("text", ""),
            speaker=s.get("speaker", "SPEAKER_00"),
        )
        for s in result["segments"]
    ]
    print(f"[whisperX] 完了。セグメント数: {len(segments)}")
    return segments


# ----------------------------------------------------------------------
# 4. テロップ整形(長文の自動改行)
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
# 5. ASS字幕生成
# ----------------------------------------------------------------------
def seconds_to_ass_time(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:01d}:{m:02d}:{s:05.2f}"


def _make_style_line(name: str, s: dict, primary_color: str) -> str:
    bold = "1" if s.get("bold", True) else "0"
    return (
        f"Style: {name},{s['font']},{s['font_size']},"
        f"{primary_color},&H000000FF,"
        f"{s['outline_color']},{s['back_color']},"
        f"{bold},0,0,0,100,100,0,0,"
        f"{s['border_style']},{s['outline_width']},0,"
        f"{s['alignment']},40,40,{s['margin_v']},1"
    )


def build_ass_header(cfg: dict, speakers: list[str]) -> str:
    s = cfg["style"]
    res = s["resolution"]
    lines = [
        "[Script Info]",
        "Title: Auto Telop",
        "ScriptType: v4.00+",
        f"PlayResX: {res['width']}",
        f"PlayResY: {res['height']}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
    ]

    if speakers:
        # 話者ごとに色違いのスタイルを生成
        speaker_colors = cfg["diarize"]["speaker_colors"]
        for sp in speakers:
            color = speaker_colors.get(sp, speaker_colors.get("default", "&H00FFFFFF"))
            lines.append(_make_style_line(sp, s, color))
    else:
        lines.append(_make_style_line("Telop", s, s["primary_color"]))

    lines += [
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        "",
    ]
    return "\n".join(lines)


def build_ass(segments: list[Segment], cfg: dict, corrections: list[tuple[str, str]], time_offset: float = 0.0) -> str:
    max_chars = cfg["whisper"]["max_chars"]
    fade_ms = cfg["style"]["fade_ms"]
    fade_tag = f"{{\\fad({fade_ms},{fade_ms})}}" if fade_ms > 0 else ""

    speakers = sorted({s.speaker for s in segments if s.speaker})
    header = build_ass_header(cfg, speakers)

    lines = [header]
    for seg in segments:
        text = correct_text(seg.text.strip().replace("\n", ""), corrections)
        if not text:
            continue
        wrapped = split_long_line(text, max_chars).replace("\n", "\\N")
        style = seg.speaker if seg.speaker else "Telop"
        start = seconds_to_ass_time(max(0.0, seg.start + time_offset))
        end = seconds_to_ass_time(max(0.0, seg.end + time_offset))
        lines.append(f"Dialogue: 0,{start},{end},{style},,0,0,0,,{fade_tag}{wrapped}")
    return "\n".join(lines)


# ----------------------------------------------------------------------
# 6. 音声と動画の自動同期(オプション)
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
        a = a.astype(float)
        b = b.astype(float)

        corr = correlate(b, a, mode="full")
        lag = corr.argmax() - (len(a) - 1)
        return lag / sr


# ----------------------------------------------------------------------
# 5b. SRT字幕生成 (Filmora等の編集ソフト向け)
# ----------------------------------------------------------------------
def seconds_to_srt_time(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec % 1) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(segments: list[Segment], cfg: dict, corrections: list[tuple[str, str]], time_offset: float = 0.0) -> str:
    """Filmora等の編集ソフトにインポートできるSRT形式の字幕を生成する"""
    max_chars = cfg["whisper"]["max_chars"]
    lines = []
    idx = 1
    for seg in segments:
        text = correct_text(seg.text.strip().replace("\n", ""), corrections)
        if not text:
            continue
        wrapped = split_long_line(text, max_chars)
        start = seconds_to_srt_time(max(0.0, seg.start + time_offset))
        end = seconds_to_srt_time(max(0.0, seg.end + time_offset))
        lines.append(f"{idx}\n{start} --> {end}\n{wrapped}\n")
        idx += 1
    return "\n".join(lines)


# ----------------------------------------------------------------------
# 7. ffmpegで合成
# ----------------------------------------------------------------------
def mux_with_ffmpeg(video_path: str, audio_path: str, ass_path: str,
                    output_path: str, offset: float, cfg: dict):
    """
    video_path: 映像(この動画自体の音声は使わず、字幕だけ焼き込む)
    audio_path: 正式に使う音声(ラジオ音源)
    offset: audio_path を何秒ずらして合わせるか(正=音声を遅らせる)
    """
    enc = cfg["encode"]
    ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")

    cmd = ["ffmpeg", "-y", "-i", str(video_path)]

    if offset > 0:
        cmd += ["-itsoffset", str(offset), "-i", str(audio_path)]
    elif offset < 0:
        cmd += ["-ss", str(-offset), "-i", str(audio_path)]
    else:
        cmd += ["-i", str(audio_path)]

    cmd += [
        "-filter_complex", f"[0:v]format=yuv420p,ass={ass_escaped}[v]",
        "-map", "[v]", "-map", "1:a",
        "-c:v", "libx264", "-preset", enc["preset"], "-crf", str(enc["crf"]),
        "-c:a", "aac", "-b:a", enc["audio_bitrate"],
        "-shortest",
        str(output_path),
    ]
    print("[ffmpeg] 合成コマンド:", " ".join(cmd))
    subprocess.run(cmd, check=True)


def mux_clean_with_ffmpeg(video_path: str, audio_path: str,
                           output_path: str, offset: float, cfg: dict):
    """
    --no-burn 用: 字幕を焼き込まずに映像+音声だけを合成する。
    Filmora 等の編集ソフトで SRT を読み込んで微修正する用途向け。
    動画の内蔵音声(0:a)もトラック2として保持し、ラジオ音声(1:a)をトラック1とする。
    """
    enc = cfg["encode"]
    cmd = ["ffmpeg", "-y", "-i", str(video_path)]

    if offset > 0:
        cmd += ["-itsoffset", str(offset), "-i", str(audio_path)]
    elif offset < 0:
        cmd += ["-ss", str(-offset), "-i", str(audio_path)]
    else:
        cmd += ["-i", str(audio_path)]

    cmd += [
        "-map", "0:v",
        "-map", "1:a",       # ラジオ音声 → トラック1(メイン)
        "-map", "0:a?",      # 動画内蔵音声 → トラック2(任意、なければスキップ)
        "-c:v", "libx264", "-preset", enc["preset"], "-crf", str(enc["crf"]),
        "-pix_fmt", "yuv420p",  # 10bit HDR → 8bit SDR変換（QuickTime/Filmora互換）
        "-c:a", "aac", "-b:a", enc["audio_bitrate"],
        "-shortest",
        str(output_path),
    ]
    print("[ffmpeg] クリーン合成コマンド:", " ".join(cmd))
    subprocess.run(cmd, check=True)


# ----------------------------------------------------------------------
# main
# ----------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="音声からテロップを自動生成し動画に合成する")
    parser.add_argument("--audio", required=True, help="ラジオ音声ファイル(wav/mp3等)")
    parser.add_argument("--video", required=True, help="映像ファイル(mp4等)")
    parser.add_argument("--output", required=True, help="出力先mp4パス")
    parser.add_argument("--offset", type=float, default=None,
                        help="音声を動画に対して何秒ずらすか。省略時は動画内蔵音声との相互相関で自動検出する")
    parser.add_argument("--autosync", action="store_true",
                        help="(後方互換) 自動同期を明示的に有効化。--offset 未指定時はデフォルトで有効")
    parser.add_argument("--diarize", action="store_true",
                        help="話者分離を有効化(whisperX + HuggingFace token が必要)")
    parser.add_argument("--model", default=None,
                        help="whisperモデルサイズ (config.yaml の値を上書き)")
    parser.add_argument("--max-chars", type=int, default=None,
                        help="テロップ1行あたりの目安文字数 (config.yaml の値を上書き)")
    parser.add_argument("--config", default=None,
                        help="設定ファイルのパス (デフォルト: config.yaml)")
    parser.add_argument("--wordlist", default=None,
                        help="誤字補正辞書CSVのパス (デフォルト: wordlist.csv)")
    parser.add_argument("--initial-prompt", default=None,
                        help="Whisper へのヒントテキスト。番組名・人名・専門用語を含む文章を渡すと精度が上がる")
    parser.add_argument("--no-burn", action="store_true",
                        help="字幕を動画に焼き込まない。クリーン動画+SRT+ASSを出力し、Filmora等で微修正する用途向け")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.model:
        cfg["whisper"]["model"] = args.model
    if args.max_chars:
        cfg["whisper"]["max_chars"] = args.max_chars

    corrections = load_wordlist(args.wordlist)

    if args.offset is not None:
        # 手動指定を優先
        offset = args.offset
        print(f"[sync] 手動オフセット: {offset:+.2f}秒")
    else:
        # --offset 未指定なら常に自動検出
        print("[sync] 動画内蔵音声との相互相関でオフセットを自動検出中...")
        try:
            offset = find_offset(args.video, args.audio)
            print(f"[sync] 検出オフセット: {offset:+.2f}秒")
        except Exception as e:
            print(f"[sync] 自動同期に失敗しました: {e}", file=sys.stderr)
            print("[sync] 動画に内蔵音声がない可能性があります。--offset 0 を指定して再実行してください。", file=sys.stderr)
            sys.exit(1)

    if args.diarize:
        segments = transcribe_with_diarize(args.audio, cfg)
    else:
        segments = transcribe(args.audio, cfg, initial_prompt=args.initial_prompt)

    output_path = Path(args.output)

    print("[ass] ASS字幕ファイル生成中...")
    ass_content = build_ass(segments, cfg, corrections, time_offset=offset)
    ass_path = output_path.with_suffix(".ass")
    ass_path.write_text(ass_content, encoding="utf-8")
    print(f"[ass] 出力: {ass_path}")

    print("[srt] SRT字幕ファイル生成中...")
    srt_content = build_srt(segments, cfg, corrections, time_offset=offset)
    srt_path = output_path.with_suffix(".srt")
    srt_path.write_text(srt_content, encoding="utf-8")
    print(f"[srt] 出力: {srt_path}")

    print("[ffmpeg] 動画に合成中...")
    if args.no_burn:
        mux_clean_with_ffmpeg(args.video, args.audio, str(output_path), offset, cfg)
        print(f"[done] クリーン動画: {output_path}")
        print(f"[done] Filmora に {output_path} と {srt_path} をインポートしてください")
    else:
        mux_with_ffmpeg(args.video, args.audio, str(ass_path), str(output_path), offset, cfg)
        print(f"[done] 完成: {output_path}")


if __name__ == "__main__":
    main()
