/* SimSpace Viewer —— 极简 2D 场景渲染 + 证书展示(无外部依赖) */
const $ = (s) => document.querySelector(s);
const API = "";

let state = { model: null, run: null, traj: null, scene: null, frame: 0, playing: false, timer: null };

/* ------------------------------------------------------------------ 工具 */
async function api(path, opts) {
  const r = await fetch(API + path, opts);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
function fmt(v, n = 4) {
  if (v === null || v === undefined) return "—";
  if (typeof v !== "number") return esc(v);
  if (!isFinite(v)) return "∞";
  return Math.abs(v) >= 1e4 || (Math.abs(v) < 1e-3 && v !== 0) ? v.toExponential(2) : v.toFixed(n);
}

/* ------------------------------------------------------------------ 示例 */
async function loadExamples() {
  const { examples } = await api("/api/v1/examples");
  const sel = $("#exampleSel");
  sel.innerHTML = examples.map(e => `<option value="${esc(e)}">${esc(e)}</option>`).join("");
  sel.onchange = () => loadModel(sel.value);
  // 支持 ?run=<example> 直接加载并运行(便于演示/截图/Agent 调用)
  const q = new URLSearchParams(location.search);
  const want = q.get("run") || q.get("example");
  if (want && examples.includes(want)) {
    sel.value = want;
    await loadModel(want);
    if (q.get("run")) setTimeout(() => doRun(), 300);
    return;
  }
  if (examples.length) await loadModel(examples[0]);
  if (q.get("plan")) setTimeout(() => doPlan(), 300);
}
async function loadModel(name) {
  const m = await api(`/api/v1/examples/${encodeURIComponent(name)}`);
  $("#editor").value = JSON.stringify(m, null, 2);
  state.model = m;
  $("#certBox").innerHTML = '<div class="dim">尚未运行</div>';
  $("#diagBox").innerHTML = '<div class="dim">—</div>';
  $("#artBox").innerHTML = '<div class="dim">—</div>';
  $("#planBox").classList.add("hidden");
}

/* ------------------------------------------------------------------ 静态检查 */
async function doPlan() {
  let model;
  try { model = JSON.parse($("#editor").value); }
  catch (e) { showDiag([{ level: "L1", code: "JSON_ERROR", path: "$", message: "JSON 解析失败: " + e.message, fatal: true }]); return; }
  const r = await api("/api/v1/plan", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model })
  });
  $("#planBox").classList.remove("hidden");
  if (!r.ok) {
    $("#planOut").innerHTML = `<div class="dim">静态检查未通过(L${(r.level_reached || "L1").slice(-1)})</div>`;
    showDiag(r.errors || r.diagnostics || []);
    return;
  }
  const rows = Object.entries(r.plan.selections).map(([rid, s]) =>
    `<tr><td class="mono">${esc(rid)}</td><td class="mono">${esc(s.impl)}</td><td>tier ${s.tier}</td><td>${esc(s.reason)}</td></tr>`).join("");
  const unsat = (r.plan.unsatisfied || []).map(u =>
    `<div class="diag warn"><span class="lvl">?</span><span class="path">${esc(u.predicate)}</span>${esc(u.hint)}</div>`).join("");
  $("#planOut").innerHTML = `
    <div class="kv"><b>引擎</b><span class="mono">${esc(r.engine)}</span>
    <b>层级</b><span>L${(r.level_reached || "L1").slice(-1)}</span>
    <b>耗时</b><span>${fmt(r.elapsed_ms, 1)} ms</span></div>
    <table style="margin-top:6px"><tr><th>关系</th><th>实现</th><th>保真度</th><th>选择理由</th></tr>${rows}</table>
    ${unsat ? `<div style="margin-top:6px">${unsat}</div>` : ""}`;
  $("#engineBadge").textContent = "engine: " + r.engine;
  showDiag(r.warnings || []);
}

function showDiag(list) {
  if (!list || !list.length) { $("#diagBox").innerHTML = '<div class="dim">无</div>'; return; }
  $("#diagBox").innerHTML = list.map(d => `
    <div class="diag ${d.fatal ? "" : "warn"}">
      <span class="lvl">[${esc(d.level)}:${esc(d.code)}]</span><span class="path">${esc(d.path)}</span>${esc(d.message)}
      ${d.expected ? `<div class="exp">期望: ${esc(d.expected)}${d.actual ? " · 实际: " + esc(d.actual) : ""}</div>` : ""}
      ${d.hint ? `<div class="hint">提示: ${esc(d.hint)}</div>` : ""}
    </div>`).join("");
}

/* ------------------------------------------------------------------ 运行 */
async function doRun() {
  let model;
  try { model = JSON.parse($("#editor").value); }
  catch (e) { showDiag([{ level: "L1", code: "JSON_ERROR", path: "$", message: "JSON 解析失败: " + e.message, fatal: true }]); return; }
  const btn = $("#btnRun"); btn.disabled = true; btn.textContent = "运行中…";
  try {
    const r = await api("/api/v1/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model, options: {} })
    });
    state.run = r;
    renderRun(r);
    state.traj = await api(`/api/v1/runs/${r.run_id}/trajectory`).catch(() => null);
    state.scene = await api(`/api/v1/runs/${r.run_id}/scene`).catch(() => null);
    state.frame = 0;
    drawScene();
    drawCurves();
    $("#costBadge").textContent = `${fmt(r.cost?.elapsed_ms, 0)} ms`;
  } catch (e) {
    showDiag([{ level: "L5", code: "HTTP_ERROR", path: "$", message: String(e), fatal: true }]);
  } finally { btn.disabled = false; btn.textContent = "运行仿真 (run)"; }
}

function renderRun(r) {
  const certs = (r.certificates || []).map(c => `
    <div class="cert ${c.verdict}">
      <div class="head"><span class="name">${esc(c.predicate)}</span>
        <span><span class="verdict ${c.verdict}">${esc(c.verdict)}</span></span></div>
      <div class="mono small dim">${esc(c.expr)}</div>
      <table style="margin-top:4px">
        <tr><td>实测</td><td class="mono">${fmt(c.value)}</td><td>阈值</td><td class="mono">${fmt(c.threshold)}</td>
            <td>裕度</td><td class="mono">${fmt(c.margin, 3)}</td></tr>
      </table>
      ${c.reason ? `<div class="attrib">${esc(c.reason)}</div>` : ""}
      ${(c.attribution || []).map(a => `<div class="attrib"><span class="cause">${esc(a.cause)}</span> — ${esc(a.because)}
          ${a.suggest ? `<div class="dim">建议: ${esc(a.suggest)}</div>` : ""}</div>`).join("")}
      ${c.witness && Object.keys(c.witness).length ? `<div class="attrib dim">见证: ${esc(JSON.stringify(c.witness))}</div>` : ""}
    </div>`).join("");
  $("#certBox").innerHTML = certs || '<div class="dim">无谓词</div>';

  const tl = (r.timeline || []).map(t => `<tr><td>${esc(t.level || "")}</td><td>${esc(t.message || (t.ok ? "ok" : "fail"))}</td>
      <td class="mono">${fmt(t.elapsed_ms, 1)} ms</td></tr>`).join("");
  const plan = r.plan || {};
  const sel = Object.entries(plan.selections || {}).map(([k, s]) =>
    `<tr><td class="mono">${esc(k)}</td><td class="mono">${esc(s.impl)}</td><td>t${s.tier}</td></tr>`).join("");
  $("#diagBox").innerHTML = `
    <table><tr><th>阶段</th><th>说明</th><th>耗时</th></tr>${tl}</table>
    <div class="dim small" style="margin-top:6px">实现选择</div>
    <table><tr><th>关系</th><th>实现</th><th>保真度</th></tr>${sel}</table>
    ${(r.diagnostics || []).map(d => `<div class="diag"><span class="lvl">[${esc(d.level)}:${esc(d.code)}]</span>${esc(d.message)}</div>`).join("")}`;

  const art = r.artifacts || {};
  const links = Object.entries(art).map(([k, v]) =>
    `<tr><td>${esc(k)}</td><td><a class="link" href="/artifacts/${v}" target="_blank">${esc(v)}</a></td></tr>`).join("");
  $("#artBox").innerHTML = links ? `<table>${links}</table>` : '<div class="dim">无</div>';
}

/* ------------------------------------------------------------------ 场景渲染 */
function drawScene() {
  const cv = $("#scene"), ctx = cv.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#0b0f15"; ctx.fillRect(0, 0, W, H);
  if (!state.traj || !state.traj.frames || !state.traj.frames.length) {
    ctx.fillStyle = "#7d8590"; ctx.font = "13px sans-serif"; ctx.textAlign = "center";
    ctx.fillText("运行一次仿真以查看回放", W / 2, H / 2);
    return;
  }
  const frames = state.traj.frames;
  state.frame = Math.min(state.frame, frames.length - 1);
  const fr = frames[state.frame];
  const spec = (state.scene && state.scene.spec) || {};
  const bodySpec = {};
  (spec.bodies || []).forEach(b => bodySpec[b.id] = b);

  // 视野
  let xs = [], ys = [];
  for (const id in fr.bodies) { const b = fr.bodies[id]; xs.push(b.x); ys.push(b.y); }
  (fr.particles || []).forEach(p => { xs.push(p[0]); ys.push(p[1]); });
  if (!xs.length) return;
  let x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const pad = 0.12;
  const span = Math.max(x1 - x0, y1 - y0, 0.2) * (1 + pad);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const s = Math.min(W, H) / span * 0.9;
  const P = (x, y) => [W / 2 + (x - cx) * s, H / 2 - (y - cy) * s];

  // 网格
  ctx.strokeStyle = "#161c26"; ctx.lineWidth = 1;
  for (let g = -20; g <= 20; g++) {
    const [gx] = P(cx + g * 0.1, 0), [gy] = P(0, cy + g * 0.1);
    ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, H); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(W, gy); ctx.stroke();
  }
  // 地面
  if (spec.floor !== undefined) {
    const [, gy] = P(0, spec.floor);
    ctx.strokeStyle = "#3a4453"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(W, gy); ctx.stroke();
  }
  // 质点(布料)
  if (fr.particles) {
    ctx.fillStyle = "#e8d44d";
    for (const p of fr.particles) { const [px, py] = P(p[0], p[1]); ctx.beginPath(); ctx.arc(px, py, 2.4, 0, 6.3); ctx.fill(); }
  }
  // 刚体
  for (const id in fr.bodies) {
    const b = fr.bodies[id], sp = bodySpec[id] || {};
    const [px, py] = P(b.x, b.y);
    const r = (sp.radius || 0.05) * s;
    ctx.save(); ctx.translate(px, py); ctx.rotate(-b.theta);
    ctx.fillStyle = sp.color || "#4f9cff"; ctx.strokeStyle = "#cfe3ff"; ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.arc(0, 0, Math.max(4, r), 0, 6.3); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = "rgba(255,255,255,.75)";
    ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.max(4, r) * 0.8, 0); ctx.stroke();
    ctx.restore();
    ctx.fillStyle = "#9fb0c0"; ctx.font = "10px ui-monospace,monospace"; ctx.textAlign = "center";
    ctx.fillText(id, px, py - r - 4);
  }
  $("#tLabel").textContent = "t = " + (fr.t ?? 0).toFixed(3) + " s   frame " + (state.frame + 1) + "/" + frames.length;
  $("#scrub").value = frames.length > 1 ? Math.round(state.frame / (frames.length - 1) * 100) : 0;
}

/* ------------------------------------------------------------------ 曲线 */
function drawCurves() {
  const cv = $("#curves"), ctx = cv.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#0b0f15"; ctx.fillRect(0, 0, W, H);
  if (!state.run) { $("#curveLegend").innerHTML = ""; return; }
  const obs = state.run.observables || {};
  const keys = Object.keys(obs).filter(k => isFinite(obs[k])).slice(0, 8);
  if (!keys.length) { $("#curveLegend").innerHTML = ""; return; }
  const vals = keys.map(k => obs[k]);
  let lo = Math.min(0, ...vals), hi = Math.max(...vals);
  if (hi - lo < 1e-9) { hi = lo + 1; }
  if (hi <= 0) hi = 1;
  const L = 42, R = 12, T = 12, B = 22;
  const colors = ["#4f9cff", "#f0a35e", "#3fb950", "#a371f7", "#f85149", "#d29922", "#39c5cf", "#db61a2"];
  ctx.strokeStyle = "#20262f"; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = T + (H - T - B) * i / 4;
    ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(W - R, y); ctx.stroke();
    ctx.fillStyle = "#7d8590"; ctx.font = "10px ui-monospace,monospace"; ctx.textAlign = "right";
    ctx.fillText((hi - (hi - lo) * i / 4).toPrecision(3), L - 4, y + 3);
  }
  const barW = (W - L - R) / keys.length;
  keys.forEach((k, i) => {
    const v = obs[k];
    const frac = Math.max(0, Math.min(1, (v - lo) / (hi - lo)));
    const x = L + i * barW + barW * 0.25;
    const h = (H - T - B) * frac;
    const y = H - B - h;
    ctx.fillStyle = colors[i % colors.length];
    ctx.fillRect(x, y, barW * 0.5, h);
    ctx.fillStyle = "#9fb0c0"; ctx.font = "9px ui-monospace,monospace"; ctx.textAlign = "center";
    ctx.fillText(k.slice(0, 12), x + barW * 0.25, H - 7);
  });
  $("#curveLegend").innerHTML = keys.map((k, i) =>
    `<div><span style="color:${colors[i % colors.length]}">■</span> ${esc(k)} = ${fmt(obs[k])}</div>`).join("");
}

/* ------------------------------------------------------------------ 播放 */
function togglePlay() {
  state.playing = !state.playing;
  $("#btnPlay").textContent = state.playing ? "❚❚ 暂停" : "▶ 播放";
  if (state.timer) { clearInterval(state.timer); state.timer = null; }
  if (state.playing) {
    state.timer = setInterval(() => {
      if (!state.traj) return;
      const n = state.traj.frames.length;
      state.frame = (state.frame + 1) % n;
      drawScene();
    }, 33);
  }
}

/* ------------------------------------------------------------------ 启动 */
$("#btnPlan").onclick = () => doPlan().catch(e => showDiag([{ level: "L1", code: "ERROR", path: "$", message: String(e), fatal: true }]));
$("#btnRun").onclick = () => doRun();
$("#btnPlay").onclick = togglePlay;
$("#scrub").oninput = (e) => {
  if (!state.traj) return;
  const n = state.traj.frames.length;
  state.frame = Math.min(n - 1, Math.max(0, Math.round(e.target.value / 100 * (n - 1))));
  drawScene();
};
window.addEventListener("resize", () => { drawScene(); drawCurves(); });
loadExamples().catch(e => showDiag([{ level: "L1", code: "BOOT", path: "$", message: String(e), fatal: true }]));
