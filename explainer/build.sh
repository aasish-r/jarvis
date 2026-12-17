#!/usr/bin/env bash
# Rebuilds jarvis-explainer.mp4 and captions.vtt from index.html.
#   ./build.sh                 full render
#   ./build.sh stills 3 41 60  render PNG stills at those seconds into $WORK/stills
# Needs: python3, node (Playwright from ../frontend/node_modules), ffmpeg + ffprobe, network to PyPI, npm and GitHub.
# Voice: Kokoro v0.19 (Apache-2.0) via sherpa-onnx; downloads (~330 MB) go to $WORK, never into the repo.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${WORK:-${TMPDIR:-/tmp}/jarvis-explainer-work}"
VOICE_SID="${VOICE_SID:-1}"   # 1 = af_bella
mkdir -p "$WORK/fonts" "$WORK/audio" "$WORK/models"
MODE="${1:-full}"

# 1. tools: TTS (sherpa-onnx 1.12.40 still reads Kokoro v0.19 through espeak-ng) and fonts
if [ ! -x "$WORK/venv/bin/python" ]; then
  python3 -m venv "$WORK/venv"
  "$WORK/venv/bin/pip" install -q "sherpa-onnx==1.12.40" soundfile numpy
fi
if [ ! -f "$WORK/models/kokoro-en-v0_19/model.onnx" ]; then
  curl -sSLf -o "$WORK/models/kokoro.tar.bz2" \
    https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-en-v0_19.tar.bz2
  tar xjf "$WORK/models/kokoro.tar.bz2" -C "$WORK/models" && rm "$WORK/models/kokoro.tar.bz2"
fi
if [ ! -d "$WORK/node_modules/@fontsource/jetbrains-mono" ]; then
  (cd "$WORK" && [ -f package.json ] || echo '{"private":true}' > "$WORK/package.json"
   cd "$WORK" && npm i -s --no-audit --no-fund @fontsource/bricolage-grotesque @fontsource/hanken-grotesk @fontsource/jetbrains-mono)
fi
F="$WORK/node_modules/@fontsource"
cp "$F/bricolage-grotesque/files/bricolage-grotesque-latin-600-normal.woff2" "$WORK/fonts/bricolage-600.woff2"
cp "$F/bricolage-grotesque/files/bricolage-grotesque-latin-700-normal.woff2" "$WORK/fonts/bricolage-700.woff2"
for w in 400 500 600; do cp "$F/hanken-grotesk/files/hanken-grotesk-latin-$w-normal.woff2" "$WORK/fonts/hanken-$w.woff2"; done
cp "$F/jetbrains-mono/files/jetbrains-mono-latin-500-normal.woff2" "$WORK/fonts/mono-500.woff2"
cp "$HERE/index.html" "$WORK/index.html"

# 2. speak every line, measure it, lay out the timeline
cat > "$WORK/tts.py" <<'PY'
import json, os, re, sys
import numpy as np, soundfile as sf, sherpa_onnx
html, model_dir, out_dir, sid = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
scenes = json.loads(re.search(r'<script type="application/json" id="narration">(.*?)</script>', open(html).read(), re.S).group(1))
tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
    kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(model=f"{model_dir}/model.onnx", voices=f"{model_dir}/voices.bin",
        tokens=f"{model_dir}/tokens.txt", data_dir=f"{model_dir}/espeak-ng-data"), num_threads=4)))
SAY = {"AI": "A.I."}                      # spoken spelling; captions keep the written one
LINE_GAP, SCENE_GAP, LEAD, TAIL = 0.35, 0.9, 0.6, 1.4
pieces, timeline, t, SR = [], [], LEAD, 24000
for sc in scenes:
    lines = []
    for i, item in enumerate(sc["lines"]):
        line = item if isinstance(item, str) else item["text"]
        extra = 0 if isinstance(item, str) else item.get("pauseAfter", 0)
        text = line
        for k, v in SAY.items(): text = re.sub(rf"\b{k}\b", v, text)
        a = tts.generate(text, sid=sid, speed=1.0); SR = a.sample_rate
        x = np.array(a.samples, dtype=np.float32)
        nz = np.where(np.abs(x) > 0.004)[0]
        x = x[max(0, nz[0] - int(0.03 * SR)): nz[-1] + int(0.08 * SR)]
        d = len(x) / SR
        sf.write(os.path.join(out_dir, f"s{sc['scene']:02d}_{i}.wav"), x, SR)
        lines.append({"text": line, "start": round(t, 3), "end": round(t + d, 3)})
        pieces.append((t, x)); t += d + LINE_GAP + extra
    t += SCENE_GAP - LINE_GAP
    timeline.append({"scene": sc["scene"], "lines": lines})
total = lines[-1]["end"] + TAIL
audio = np.zeros(int(total * SR), dtype=np.float32)
for st, x in pieces: i = int(st * SR); audio[i:i + len(x)] += x
audio = audio / max(1e-6, np.abs(audio).max()) * 0.89
sf.write(os.path.join(out_dir, "narration.wav"), audio, SR)
json.dump({"duration": round(total, 3), "scenes": timeline}, open(os.path.join(out_dir, "timeline.json"), "w"), indent=1)
def ts(s): return f"{int(s//3600):02d}:{int(s%3600//60):02d}:{s%60:06.3f}"
with open(os.path.join(out_dir, "captions.vtt"), "w") as f:
    f.write("WEBVTT\n")
    flat = [l for s in timeline for l in s["lines"]]
    for i, l in enumerate(flat):
        nxt = flat[i + 1]["start"] if i + 1 < len(flat) else total
        end = min(nxt, l["end"] + 0.6) if nxt - l["end"] > 0.6 else nxt
        f.write(f"\n{i+1}\n{ts(l['start'])} --> {ts(end)}\n{l['text']}\n")
print("narration", round(total, 2), "s")
PY
if [ ! -f "$WORK/audio/timeline.json" ] || [ "$HERE/index.html" -nt "$WORK/audio/timeline.json" ]; then
  "$WORK/venv/bin/python" "$WORK/tts.py" "$WORK/index.html" "$WORK/models/kokoro-en-v0_19" "$WORK/audio" "$VOICE_SID"
fi

# 3. render frames with Chromium and encode
cat > "$WORK/render.mjs" <<'JS'
import { createRequire } from 'module'; import { spawn } from 'child_process'; import fs from 'fs';
const [,, work, frontend, mode, out, ...times] = process.argv;
const { chromium } = createRequire(frontend + '/')('playwright');
const TL = JSON.parse(fs.readFileSync(work + '/audio/timeline.json', 'utf8'));
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
await page.addInitScript(tl => { window.TIMELINE = tl; }, TL);
await page.goto('file://' + work + '/index.html');
await page.waitForFunction(() => window.READY === true);
const shot = async t => { await page.evaluate(t => window.seek(t), t); return page.screenshot({ type: 'png' }); };
if (mode === 'stills') {
  fs.mkdirSync(out, { recursive: true });
  for (const t of times) fs.writeFileSync(`${out}/t${(+t).toFixed(2).padStart(7, '0')}.png`, await shot(+t));
} else {
  const fps = 30, n = Math.ceil(TL.duration * fps);
  const ff = spawn(process.env.FFMPEG || 'ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-',
    '-i', work + '/audio/narration.wav', '-c:v', 'libx264', '-preset', 'slow', '-crf', '24', '-tune', 'animation',
    '-pix_fmt', 'yuv420p', '-r', String(fps), '-c:a', 'aac', '-b:a', '96k', '-ar', '48000', '-shortest', '-movflags', '+faststart', out],
    { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let i = 0; i < n; i++) {
    const buf = await shot(i / fps);
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if (i % 300 === 0) console.log(`frame ${i}/${n}`);
  }
  ff.stdin.end(); await new Promise(r => ff.on('close', r));
}
await browser.close();
JS
FRONTEND="${FRONTEND:-$HERE/../frontend}"
if [ "$MODE" = stills ]; then
  shift; node "$WORK/render.mjs" "$WORK" "$FRONTEND" stills "$WORK/stills" "$@"
else
  node "$WORK/render.mjs" "$WORK" "$FRONTEND" video "$HERE/jarvis-explainer.mp4"
  cp "$WORK/audio/captions.vtt" "$HERE/captions.vtt"
  ffprobe -v error -show_entries format=duration,size -of default=nw=1 "$HERE/jarvis-explainer.mp4"
fi
