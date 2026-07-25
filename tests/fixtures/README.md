# tests/fixtures/ — テロップ品質テスト用ゴールデンファイル

## ファイル構成

```
tests/fixtures/
    ep01_ref.srt      ← 人手確認済みの正解字幕 (ゴールデン)
    ep01_hyp.srt      ← Whisper が生成した字幕 (直近のベースライン)
    ep01.json         ← (任意) 閾値・説明
```

## 初回登録手順

```bash
# 1. エピソードを処理する
python auto_telop.py --audio ep01.wav --video ep01.mp4 --output ep01.mp4
#    → ep01.srt が生成される

# 2. 参照ファイルとして保存 (必要なら誤字を手修正してから)
cp ep01.srt tests/fixtures/ep01_ref.srt

# 3. 仮説ファイルとして保存 (初回ベースライン)
cp ep01.srt tests/fixtures/ep01_hyp.srt

# 4. テストを実行して現在の CER を確認
pytest tests/test_quality.py -v -s
```

## ep01.json の書き方

```json
{
  "cer_threshold": 0.08,
  "description": "第1回 ゲスト:○○さん 45分収録"
}
```

`cer_threshold` を省略すると 0.10 (10%) が使われる。

## 再処理後のワークフロー

```bash
# Whisper/config を変更して再処理
python auto_telop.py --audio ep01.wav --video ep01.mp4 --output ep01_new.mp4

# スコアを確認
python score_transcription.py ep01_new.srt tests/fixtures/ep01_ref.srt

# CER が改善していたらベースラインを更新
cp ep01_new.srt tests/fixtures/ep01_hyp.srt
git add tests/fixtures/ep01_hyp.srt
git commit -m "quality: ep01 CER 0.08 → 0.05"
```

## 注意

- `*_ref.srt` は人手確認した正解なので、Whisper 再実行では更新しない
- `*_hyp.srt` のみ更新対象。CER が悪化した場合はテストが失敗する
- 両ファイルとも git で管理する (バイナリではないので diff で確認できる)
