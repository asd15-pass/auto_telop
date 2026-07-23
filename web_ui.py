#!/usr/bin/env python3
"""
web_ui.py — auto_telop のローカルWebUI

起動:
  .venv/bin/uvicorn web_ui:app --reload --port 8765 --host 127.0.0.1
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

app = FastAPI()
jobs: dict[str, dict] = {}

HERE = Path(__file__).parent

HTML = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>auto_telop</title>
<style>
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

  :root {
    --bg: #0f0f0f;
    --surface: #1a1a1a;
    --border: #2e2e2e;
    --text: #e8e8e8;
    --muted: #888;
    --accent: #7c6ef4;
    --accent-hover: #9585f8;
    --success: #4ade80;
    --error: #f87171;
    --log-bg: #0a0a0a;
    --log-text: #b0ffa0;
  }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: "Helvetica Neue", Arial, sans-serif;
    font-size: 14px;
    min-height: 100vh;
    padding: 32px 16px;
  }

  .container { max-width: 720px; margin: 0 auto; }

  h1 {
    font-size: 20px;
    font-weight: 600;
    letter-spacing: 0.04em;
    color: var(--text);
    margin-bottom: 28px;
  }
  h1 span { color: var(--accent); }

  .section {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 20px;
    margin-bottom: 16px;
  }
  .section-title {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 14px;
  }

  .upload-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }

  .dropzone {
    border: 1.5px dashed var(--border);
    border-radius: 8px;
    padding: 20px 12px;
    text-align: center;
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s;
    position: relative;
  }
  .dropzone:hover, .dropzone.drag { border-color: var(--accent); background: rgba(124,110,244,0.06); }
  .dropzone input[type=file] { position: absolute; inset: 0; opacity: 0; cursor: pointer; width: 100%; }
  .dropzone-icon { font-size: 22px; margin-bottom: 6px; }
  .dropzone-label { font-size: 12px; color: var(--muted); margin-bottom: 4px; }
  .dropzone-types { font-size: 11px; color: #555; }
  .dropzone-name {
    margin-top: 8px;
    font-size: 12px;
    color: var(--accent);
    word-break: break-all;
    font-weight: 500;
  }

  .options-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 16px; }

  .field { display: flex; flex-direction: column; gap: 5px; }
  .field label { font-size: 11px; color: var(--muted); font-weight: 500; }
  .field input[type=text],
  .field input[type=number],
  .field select,
  .field textarea {
    background: var(--log-bg);
    border: 1px solid var(--border);
    border-radius: 6px;
    color: var(--text);
    padding: 7px 10px;
    font-size: 13px;
    outline: none;
    transition: border-color 0.15s;
    font-family: inherit;
  }
  .field input:focus,
  .field select:focus,
  .field textarea:focus { border-color: var(--accent); }
  .field textarea { resize: vertical; min-height: 60px; }
  .field select option { background: var(--surface); }

  .toggle-row {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 0;
  }
  .toggle-row label { font-size: 13px; color: var(--text); cursor: pointer; }
  input[type=checkbox] { accent-color: var(--accent); width: 15px; height: 15px; cursor: pointer; }

  .full-col { grid-column: 1 / -1; }

  .run-btn {
    width: 100%;
    padding: 12px;
    background: var(--accent);
    color: #fff;
    border: none;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.15s, opacity 0.15s;
    margin-top: 4px;
  }
  .run-btn:hover:not(:disabled) { background: var(--accent-hover); }
  .run-btn:disabled { opacity: 0.45; cursor: not-allowed; }

  .log-area {
    background: var(--log-bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px;
    font-family: "Menlo", "Monaco", monospace;
    font-size: 12px;
    color: var(--log-text);
    height: 280px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-all;
    line-height: 1.6;
  }
  .log-area .err { color: var(--error); }

  .status-badge {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 20px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.05em;
    margin-bottom: 10px;
  }
  .badge-running { background: rgba(124,110,244,0.15); color: var(--accent); }
  .badge-done    { background: rgba(74,222,128,0.12); color: var(--success); }
  .badge-error   { background: rgba(248,113,113,0.12); color: var(--error); }

  .download-list { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  .dl-btn {
    padding: 7px 14px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 6px;
    color: var(--text);
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    text-decoration: none;
    transition: border-color 0.15s;
  }
  .dl-btn:hover { border-color: var(--accent); color: var(--accent); }

  #result { display: none; }
</style>
</head>
<body>
<div class="container">
  <h1>auto<span>_telop</span></h1>

  <form id="form">
    <!-- ファイルアップロード -->
    <div class="section">
      <div class="section-title">ファイル</div>
      <div class="upload-grid">
        <div class="dropzone" id="dz-audio">
          <input type="file" name="audio" id="audio-input" accept=".m4a,.wav,.mp3,.aac,.flac">
          <div class="dropzone-icon">🎙️</div>
          <div class="dropzone-label">音声ファイル</div>
          <div class="dropzone-types">m4a / wav / mp3</div>
          <div class="dropzone-name" id="audio-name"></div>
        </div>
        <div class="dropzone" id="dz-video">
          <input type="file" name="video" id="video-input" accept=".mov,.mp4,.m4v,.avi,.mkv">
          <div class="dropzone-icon">🎬</div>
          <div class="dropzone-label">動画ファイル</div>
          <div class="dropzone-types">mov / mp4 / mkv</div>
          <div class="dropzone-name" id="video-name"></div>
        </div>
      </div>
    </div>

    <!-- オプション -->
    <div class="section">
      <div class="section-title">オプション</div>
      <div class="options-grid">
        <div class="field">
          <label>Whisperモデル</label>
          <select name="model" id="model">
            <option value="" selected>config.yaml の設定を使う</option>
            <option value="tiny">tiny（高速・低精度）</option>
            <option value="base">base</option>
            <option value="small">small</option>
            <option value="medium">medium</option>
            <option value="large-v3">large-v3（高精度・低速）</option>
          </select>
        </div>
        <div class="field">
          <label>オフセット（秒・空欄で自動同期）</label>
          <input type="number" name="offset" id="offset" step="0.1" placeholder="空欄=自動同期">
        </div>
        <div class="field full-col">
          <label>initial-prompt（番組名・人名・専門用語を入れると精度が上がる）</label>
          <textarea name="initial_prompt" id="initial-prompt" placeholder="例: 番組名、出演者名、専門用語（精度向上に有効）"></textarea>
        </div>
        <div class="toggle-row">
          <input type="checkbox" name="no_burn" id="no-burn" value="true">
          <label for="no-burn">--no-burn（Filmora向け: 字幕を焼かない）</label>
        </div>
        <div class="toggle-row" style="opacity:0.5; pointer-events:none;">
          <input type="checkbox" id="autosync-info" checked disabled>
          <label>自動同期（オフセット空欄時に有効）</label>
        </div>
      </div>
    </div>

    <button type="submit" class="run-btn" id="run-btn">実行</button>
  </form>

  <!-- 結果 -->
  <div id="result" class="section" style="margin-top:16px;">
    <div id="status-badge" class="status-badge badge-running">実行中...</div>
    <div class="log-area" id="log"></div>
    <div class="download-list" id="downloads"></div>
  </div>
</div>

<script>
const form = document.getElementById('form');
const runBtn = document.getElementById('run-btn');
const result = document.getElementById('result');
const log = document.getElementById('log');
const badge = document.getElementById('status-badge');
const dlList = document.getElementById('downloads');

// ドロップゾーンのファイル名表示
function bindDropzone(dzId, inputId, nameId) {
  const input = document.getElementById(inputId);
  const nameEl = document.getElementById(nameId);
  const dz = document.getElementById(dzId);
  input.addEventListener('change', () => {
    nameEl.textContent = input.files[0]?.name ?? '';
  });
  dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('drag'); });
  dz.addEventListener('dragleave', () => dz.classList.remove('drag'));
  dz.addEventListener('drop', e => {
    e.preventDefault();
    dz.classList.remove('drag');
    if (e.dataTransfer.files[0]) {
      const dt = new DataTransfer();
      dt.items.add(e.dataTransfer.files[0]);
      input.files = dt.files;
      nameEl.textContent = e.dataTransfer.files[0].name;
    }
  });
}
bindDropzone('dz-audio', 'audio-input', 'audio-name');
bindDropzone('dz-video', 'video-input', 'video-name');

form.addEventListener('submit', async e => {
  e.preventDefault();

  const audio = document.getElementById('audio-input').files[0];
  const video = document.getElementById('video-input').files[0];
  if (!audio || !video) { alert('音声と動画の両方を選択してください'); return; }

  const fd = new FormData();
  fd.append('audio', audio);
  fd.append('video', video);
  fd.append('model', document.getElementById('model').value);
  fd.append('offset', document.getElementById('offset').value);
  fd.append('initial_prompt', document.getElementById('initial-prompt').value);
  fd.append('no_burn', document.getElementById('no-burn').checked ? 'true' : 'false');
  // autosync は常に有効（--offset 未指定時に自動発動）

  runBtn.disabled = true;
  runBtn.textContent = 'アップロード中...';
  log.textContent = '';
  dlList.innerHTML = '';
  result.style.display = 'block';
  badge.className = 'status-badge badge-running';
  badge.textContent = '実行中...';

  let res;
  try {
    res = await fetch('/run', { method: 'POST', body: fd });
  } catch (err) {
    badge.className = 'status-badge badge-error';
    badge.textContent = 'エラー';
    log.textContent = String(err);
    runBtn.disabled = false;
    runBtn.textContent = '実行';
    return;
  }

  const { job_id } = await res.json();
  runBtn.textContent = '実行中...';

  const es = new EventSource(`/stream/${job_id}`);
  es.onmessage = ev => {
    const data = JSON.parse(ev.data);
    if (data.line !== undefined) {
      log.textContent += data.line + '\\n';
      log.scrollTop = log.scrollHeight;
    }
    if (data.done) {
      es.close();
      runBtn.disabled = false;
      runBtn.textContent = '実行';
      if (data.returncode === 0) {
        badge.className = 'status-badge badge-done';
        badge.textContent = '完了';
        data.files.forEach(f => {
          const a = document.createElement('a');
          a.href = `/download/${job_id}/${f.name}`;
          a.className = 'dl-btn';
          a.download = f.name;
          a.textContent = `⬇ ${f.name}`;
          dlList.appendChild(a);
        });
      } else {
        badge.className = 'status-badge badge-error';
        badge.textContent = `エラー (終了コード ${data.returncode})`;
      }
    }
  };
  es.onerror = () => {
    es.close();
    runBtn.disabled = false;
    runBtn.textContent = '実行';
  };
});
</script>
</body>
</html>
"""


@app.get("/")
async def index():
    return HTMLResponse(HTML)


@app.post("/run")
async def run_job(
    audio: UploadFile = File(...),
    video: UploadFile = File(...),
    no_burn: str = Form("false"),
    offset: str = Form(""),
    model: str = Form(""),
    initial_prompt: str = Form(""),
):
    # GC: 1時間以上前のジョブのtmpdirを削除
    now = time.time()
    for jid, job in list(jobs.items()):
        if now - job.get("created_at", now) > 3600:
            shutil.rmtree(job["tmpdir"], ignore_errors=True)
            jobs.pop(jid, None)

    job_id = str(uuid.uuid4())[:8]
    tmpdir = tempfile.mkdtemp(prefix=f"auto_telop_{job_id}_")

    audio_path = Path(tmpdir) / audio.filename
    video_path = Path(tmpdir) / video.filename
    output_path = Path(tmpdir) / "output.mp4"

    audio_path.write_bytes(await audio.read())
    video_path.write_bytes(await video.read())

    cmd = [
        sys.executable, str(HERE / "auto_telop.py"),
        "--audio", str(audio_path),
        "--video", str(video_path),
        "--output", str(output_path),
    ]
    if no_burn == "true":
        cmd.append("--no-burn")
    if offset.strip():
        cmd += ["--offset", offset.strip()]
    if model:
        cmd += ["--model", model]
    if initial_prompt:
        cmd += ["--initial-prompt", initial_prompt]

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        cwd=str(HERE),
    )

    jobs[job_id] = {
        "process": process,
        "tmpdir": tmpdir,
        "output_path": str(output_path),
        "created_at": now,
    }

    return {"job_id": job_id}


@app.get("/stream/{job_id}")
async def stream_logs(job_id: str):
    job = jobs.get(job_id)
    if not job:
        return {"error": "job not found"}

    def generate():
        import queue
        import threading

        process = job["process"]
        q: queue.Queue = queue.Queue()

        def _reader():
            for line in process.stdout:
                q.put(line)
            q.put(None)  # 終端マーカー

        threading.Thread(target=_reader, daemon=True).start()

        while True:
            try:
                line = q.get(timeout=15)
            except queue.Empty:
                yield ": ping\n\n"  # 接続維持のためのハートビート
                continue
            if line is None:
                break
            yield f"data: {json.dumps({'line': line.rstrip()})}\n\n"

        process.wait()
        output_path = Path(job["output_path"])
        files = []
        for suffix in [".mp4", ".srt", ".ass"]:
            p = output_path.with_suffix(suffix)
            if p.exists():
                files.append({"name": p.name})
        yield f"data: {json.dumps({'done': True, 'returncode': process.returncode, 'files': files})}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.get("/download/{job_id}/{filename}")
async def download(job_id: str, filename: str):
    job = jobs.get(job_id)
    if not job:
        return {"error": "job not found"}
    output_path = Path(job["output_path"])
    for suffix in [".mp4", ".srt", ".ass"]:
        p = output_path.with_suffix(suffix)
        if p.name == filename and p.exists():
            return FileResponse(str(p), filename=filename)
    return {"error": "file not found"}
