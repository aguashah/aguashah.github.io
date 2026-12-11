import * as ort from './ort/ort.wasm.min.mjs';
ort.env.wasm.wasmPaths = new URL('./ort/', import.meta.url).href;
ort.env.wasm.numThreads = 1;
const $ = (id) => document.getElementById(id);
const SAMPLES = ['Mbote! Ozali malamu?', 'Nkombo na ngai Lala.', 'Matondo mingi, tokomonana lobi.', 'Ntalo ezali 1500 FC.', 'Nalingi koyekola Lingala.'];
$('samples').innerHTML = SAMPLES.map((s) => `<button class="chip">${s}</button>`).join('');
$('samples').onclick = (e) => { if (e.target.tagName === 'BUTTON') { $('text').value = e.target.textContent; speak(); } };
const status = (t) => ($('status').textContent = t);
let sess = null, tok = null, py = null, ctx = null;
async function fetchProgress(url, label) {
  const r = await fetch(url); const total = +r.headers.get('content-length') || 0;
  const reader = r.body.getReader(); const parts = []; let got = 0;
  for (;;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); got += value.length;
    status(`${label} ${total ? Math.round((got / total) * 100) + '%' : Math.round(got / 1048576) + ' MB'}`); }
  const out = new Uint8Array(got); let o = 0; for (const p of parts) { out.set(p, o); o += p.length; } return out;
}
async function load() {
  if (sess) return;
  tok = await (await fetch('voice/tokenizer.json')).json();
  const ext = [];
  for (const f of ['voice1.bin', 'voice2.bin', 'voice3.bin']) ext.push({ path: f, data: await fetchProgress('voice/' + f, `Downloading voice (${ext.length + 1}/3)`) });
  status('Starting the model…');
  sess = await ort.InferenceSession.create(await (await fetch('voice/voice.onnx')).arrayBuffer(), { externalData: ext });
  status('Loading the text normalizer…');
  try {
    const { loadPyodide } = await import(new URL('../widgets/pyodide/pyodide.mjs', import.meta.url).href);
    py = await loadPyodide({ indexURL: new URL('../widgets/pyodide/', import.meta.url).href });
    py.FS.writeFile('/home/pyodide/lingala_text.py', await (await fetch('voice/lingala_text.py')).text());
    py.runPython('import sys; sys.path.insert(0, "/home/pyodide"); from lingala_text import normalize');
  } catch (e) { console.warn('normalizer unavailable, using raw text', e); py = null; }
}
function encode(text) {
  let ids = [...text.normalize('NFC')].map((c) => tok.char_to_id[c]).filter((x) => x !== undefined);
  if (tok.add_blank && tok.blank_id != null) { const o = new Array(ids.length * 2 + 1).fill(tok.blank_id); ids.forEach((v, i) => (o[2 * i + 1] = v)); ids = o; }
  return ids;
}
function wav(samples, rate) {
  const b = new ArrayBuffer(44 + samples.length * 2), v = new DataView(b), w = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  w(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, 'data'); v.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 0x7fff, true));
  return new Blob([b], { type: 'audio/wav' });
}
let busy = false;
async function speak() {
  if (busy) return; busy = true; $('speak').disabled = true;
  try {
    ctx ||= new AudioContext();
    await load();
    const raw = $('text').value.trim(); if (!raw) return;
    const norm = py ? py.globals.get('normalize')(raw) : raw.toLowerCase();
    $('norm').textContent = norm !== raw ? 'Read as: ' + norm : '';
    const ids = encode(norm); if (!ids.length) { status('Nothing to say: no Lingala letters in that text.'); return; }
    status('Speaking…'); await new Promise((r) => setTimeout(r, 30));
    const t0 = performance.now();
    const r = await sess.run({ input: new ort.Tensor('int64', BigInt64Array.from(ids.map(BigInt)), [1, ids.length]),
      input_lengths: new ort.Tensor('int64', BigInt64Array.from([BigInt(ids.length)]), [1]),
      scales: new ort.Tensor('float32', Float32Array.from([0.667, 1 / +$('speed').value, 0.8]), [3]) });
    const pcm = r[sess.outputNames[0]].data;
    const buf = ctx.createBuffer(1, pcm.length, 22050); buf.copyToChannel(pcm, 0);
    const src = ctx.createBufferSource(); src.buffer = buf; src.connect(ctx.destination); src.start();
    const dl = $('dl'); dl.href = URL.createObjectURL(wav(pcm, 22050)); dl.style.display = '';
    status(`${(pcm.length / 22050).toFixed(1)} s of audio, made in ${((performance.now() - t0) / 1000).toFixed(1)} s on your device.`);
  } catch (e) { console.error(e); status('Error: ' + e.message); }
  finally { busy = false; $('speak').disabled = false; }
}
$('speak').onclick = speak;
