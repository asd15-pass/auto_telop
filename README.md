# auto_telop

別撮りの音声ファイルと動画ファイルから、faster-whisper で自動文字起こしし、テロップ付き動画を生成するツールです。

## 機能

- faster-whisper による高精度な日本語音声認識
- 動画内蔵音声との相互相関による**自動音声同期**（デフォルト有効）
- ASS / SRT 字幕ファイルの自動生成
- ffmpeg による字幕焼き込み合成
- `--no-burn` で Filmora などの編集ソフト向けにクリーン動画 + SRT を出力
- `wordlist.csv` による誤字補正辞書（最長一致順で適用）
- ローカル WebUI（ブラウザからファイルを選んで実行）

## セットアップ

```bash
# リポジトリのクローン
git clone https://github.com/asd15-pass/auto_telop.git
cd auto_telop

# 仮想環境の作成とパッケージのインストール
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 設定ファイルのコピー
cp config.example.yaml config.yaml
# config.yaml を編集（フォント・モデル・スタイル等）
```

ffmpeg が必要です（macOS: `brew install ffmpeg`）。

## 使い方

### コマンドライン

```bash
# 基本（自動同期）
python auto_telop.py --audio radio.m4a --video cam.mov --output out.mp4

# オフセット手動指定（動画に内蔵音声がない場合）
python auto_telop.py --audio radio.m4a --video cam.mov --output out.mp4 --offset 0

# Filmora向け（字幕を焼かずSRT出力）
python auto_telop.py --audio radio.m4a --video cam.mov --output out.mp4 --no-burn

# ヒントテキストで精度向上
python auto_telop.py --audio radio.m4a --video cam.mov --output out.mp4 \
  --initial-prompt "アルテルナ。出演: 山田良人、島田泰雅。"
```

### WebUI（ブラウザ）

```bash
.venv/bin/uvicorn web_ui:app --reload --port 8765 --host 127.0.0.1
```

ブラウザで `http://127.0.0.1:8765` を開き、音声と動画をアップロードして「実行」をクリックします。

### バッチ処理

```bash
# ディレクトリ内のファイルをまとめて処理
python batch.py --dir ./episodes

# バッチリスト YAML で詳細指定
python batch.py --list batch_list.yaml
```

## 設定

`config.yaml`（`config.example.yaml` をコピーして作成）で動作をカスタマイズできます。

| セクション | 主な設定項目 |
|---|---|
| `whisper` | `model`, `language`, `max_chars`, `beam_size`, `initial_prompt`, `hotwords`, `condition_on_previous_text` |
| `style` | `font`, `font_size`, `primary_color`, `resolution`, `fade_ms` |
| `encode` | `preset`, `crf`, `audio_bitrate` |
| `diarize` | `hf_token`（話者分離使用時） |

`config.yaml` と `wordlist.csv` は `.gitignore` で追跡除外されています（個人情報・秘密鍵を含む可能性があるため）。

## 誤字補正辞書

`wordlist.csv` に誤字と正字のペアを記載します（1行 = 1ルール）。長い語から優先して適用されます。

```csv
# wrong,correct
アルテナ,アルテルナ
やまだりょう,山田良人
東京タワー,東京タワー
```

## ファイル構成

```
auto_telop/
├── auto_telop.py        # メインスクリプト
├── web_ui.py            # FastAPI WebUI
├── batch.py             # バッチ処理
├── config.example.yaml  # 設定ファイルのテンプレート
├── wordlist.example.csv # 誤字補正辞書のテンプレート
├── requirements.txt
└── tests/
    └── test_wordlist.py
```

## オフセット（音声同期）の動作

| 指定方法 | 動作 |
|---|---|
| `--offset` を省略（デフォルト） | 動画の内蔵音声と相互相関で**自動検出** |
| `--offset 0` | 補正なし（動画に内蔵音声がない場合） |
| `--offset 1.5` | 音声を 1.5 秒遅らせる |
| `--offset -0.8` | 音声を 0.8 秒早める |

WebUI ではオフセット欄を**空欄のまま**にすると自動同期が実行されます。
