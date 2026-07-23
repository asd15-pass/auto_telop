---
name: telop-accuracy
description: >
  auto_telop プロジェクトのテロップ精度運用スキル。
  エピソードの処理ワークフロー、誤字補正ルールの追加・更新、
  新ゲスト対応、精度診断チェックリスト、コマンドリファレンスを提供する。
  テロップ品質に問題が発生したとき、または新エピソードを処理するときに使う。
license: internal
---

# テロップ精度運用スキル

## いつ使うか

- 新しいエピソードを処理するとき
- テロップの誤字・固有名詞の誤認識を修正するとき
- 新しい出演者やゲストが登場するとき
- 精度が下がったと感じたとき

---

## エピソード処理ワークフロー

### 1. ファイル準備

```bash
# 音声ファイル (.m4a / .wav) と動画ファイル (.mov / .mp4) を用意する
# config.yaml と wordlist.csv が最新であることを確認する
```

### 2. 初回実行（自動同期）

```bash
python auto_telop.py \
  --audio ep01_radio.m4a \
  --video ep01_cam.mov \
  --output ep01_out.mp4 \
  --initial-prompt "アルテルナ。出演: 山田良人、島田泰雅。"
```

- `--offset` を省略すると動画の内蔵音声と相互相関で自動同期する
- 動画に内蔵音声がない場合は `--offset 0` を指定する

### 3. 字幕確認

```bash
# SRT を開いて固有名詞・専門用語の誤認識を確認する
open ep01_out.srt
```

### 4. 誤字補正ルールを追加

`wordlist.csv` に誤字→正字を追記する（長い語から先に書くと安全）:

```csv
# wrong,correct
アルテナ,アルテルナ
やまだりょう,山田良人
しまだたいが,島田泰雅
```

### 5. 再実行

```bash
python auto_telop.py \
  --audio ep01_radio.m4a \
  --video ep01_cam.mov \
  --output ep01_out_v2.mp4 \
  --initial-prompt "アルテルナ。出演: 山田良人、島田泰雅。"
```

### 6. Filmora 向け出力（微修正が必要な場合）

```bash
python auto_telop.py \
  --audio ep01_radio.m4a \
  --video ep01_cam.mov \
  --output ep01_clean.mp4 \
  --no-burn \
  --initial-prompt "アルテルナ。出演: 山田良人、島田泰雅。"
# ep01_clean.mp4 と ep01_clean.srt を Filmora にインポートして微修正する
```

---

## 誤字補正ルール（wordlist.csv）

### 基本ルール

- `wordlist.csv` は **追跡除外**（.gitignore）。個人名が含まれるため。
- `wordlist.example.csv` にテンプレートを置く。
- 長い語が短い語より前に来るように追加する（最長一致保証）。
- `#` で始まる行はコメント。カテゴリ区切りに使う。

### 追加パターン

```csv
# 固有名詞
アルテルナ株式会社,アルテルナ株式会社
アルテナ,アルテルナ

# 人名（ひらがな誤認識 → 漢字）
やまだりょうと,山田良人
しまだたいが,島田泰雅

# 専門用語
マーケッティング,マーケティング
```

---

## 新ゲスト対応

新しい出演者やゲストが登場したとき:

1. `config.yaml` の `initial_prompt` または `--initial-prompt` に氏名を追加する
2. `wordlist.csv` にひらがな → 漢字 のルールを追加する
3. 一度実行して誤認識パターンを確認し、追加ルールを書く

**initial_prompt の例:**
```yaml
whisper:
  initial_prompt: "アルテルナ。出演: 山田良人、島田泰雅。ゲスト: 佐藤花子。"
```

---

## 精度診断チェックリスト

精度が悪いと感じたとき、以下を順番に確認する:

- [ ] `config.yaml` の `model` が `large-v3` になっているか
- [ ] `beam_size` が十分か（推奨: 10）
- [ ] `initial_prompt` に番組名・出演者名・専門用語が入っているか
- [ ] `wordlist.csv` に最新の誤字ルールが入っているか
- [ ] `condition_on_previous_text` が `false` になっているか（連鎖誤認識の原因）
- [ ] 音声ファイルの品質は問題ないか（ノイズ・音割れ）
- [ ] 自動同期のオフセット値は妥当か（口と字幕のずれを目視確認）
- [ ] `hotwords` に頻出固有名詞を追加できるか

---

## コマンドリファレンス

### 基本実行

```bash
python auto_telop.py --audio <音声> --video <動画> --output <出力>
```

### 主要オプション

| オプション | デフォルト | 説明 |
|---|---|---|
| `--offset <秒>` | 省略=自動同期 | 音声オフセット |
| `--offset 0` | — | 補正なし（内蔵音声なし動画向け） |
| `--model <size>` | config.yaml | Whisper モデルサイズ |
| `--initial-prompt <文>` | config.yaml | Whisper ヒントテキスト（CLI優先） |
| `--no-burn` | false | 字幕焼き込みなし（Filmora向け） |
| `--config <path>` | config.yaml | 設定ファイルのパス |
| `--wordlist <path>` | wordlist.csv | 誤字補正辞書のパス |

### WebUI 起動

```bash
.venv/bin/uvicorn web_ui:app --reload --port 8765 --host 127.0.0.1
# → http://127.0.0.1:8765
```

### バッチ処理

```bash
python batch.py --dir ./episodes --initial-prompt "アルテルナ。出演: 山田良人、島田泰雅。"
python batch.py --list batch_list.yaml
```

### テスト実行

```bash
.venv/bin/python -m pytest tests/ -v
```
