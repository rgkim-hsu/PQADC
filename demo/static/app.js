/* 의사결정 통제형 SQA 데모 — 바닐라 JS (빌드 도구 없음) */
"use strict";

// ── 유틸 ────────────────────────────────────────────────────────────
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const api = async (p, opt) => {
  const r = await fetch(p, opt);
  if (!r.ok) throw new Error((await r.text()) || r.status);
  return r.json();
};
const post = (p, body) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const f = (v, d = 4) => (v === null || v === undefined || Number.isNaN(v) ? "–" : Number(v).toFixed(d));
const pct = (v, d = 1) => (v === null || v === undefined ? "–" : Number(v).toFixed(d) + "%");
// SSE 이어받기: 연결이 끊기면 받은 개수(start)부터 다시 연결 ('end' 를 받으면 종료). 서버는 start 이후 이벤트를 다시 보낸다.
function sseFollow(url, onMsg) {
  const h = { n: 0, closed: false, es: null, close() { this.closed = true; if (this.es) this.es.close(); } };
  let fails = 0;
  const open = () => {
    if (h.closed) return;
    const es = (h.es = new EventSource(`${url}${url.includes("?") ? "&" : "?"}start=${h.n}`));
    es.onmessage = (m) => { fails = 0; h.n++; const e = JSON.parse(m.data); if (e.type === "end") h.closed = true; onMsg(e); };
    es.onerror = () => { es.close(); if (!h.closed) setTimeout(open, Math.min(10000, 1000 * ++fails)); };
  };
  open();
  return h;
}
const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}, kids = []) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) e.setAttribute(k, v);
  for (const k of [].concat(kids)) if (k !== null && k !== undefined) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
}
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const PATH_KO = { accept: "Accept", retry1: "Retry(1회)", retry2: "Retry(2회)", retry: "Retry", ensemble: "Ensemble", escalate: "Escalate", escalate_hard: "Escalate(hard)", input: "입력 ADR", pass: "통과", revise: "보완 요청" };
const MODEL_KO = { gemma: "Gemma", qwen: "Qwen", ministral: "Ministral", input: "입력 ADR", norm: "형식 정규화본" };

// 툴팁: data-tip 속성
const tip = $("#tip");
document.addEventListener("mousemove", (e) => {
  const t = e.target.closest?.("[data-tip]");
  if (!t) { tip.hidden = true; return; }
  tip.textContent = t.getAttribute("data-tip");
  tip.hidden = false;
  const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8);
  tip.style.left = x + "px"; tip.style.top = e.clientY + 14 + "px";
});

let THESIS = null;

// ── 상태 표시줄 ─────────────────────────────────────────────────────
async function refreshStatus() {
  try {
    const s = await api("/api/status");
    const set = (id, cls, html, t) => { const e = $(id); e.className = "chip " + cls; e.innerHTML = html; if (t) e.setAttribute("data-tip", t); };
    if (s.config_error) set("#st-host", "warn", `${esc(s.host.node)} · 설정 오류`, s.config_error);
    else set("#st-host", "ok", esc(s.host.node), `${s.host.os}\nPython ${s.host.python}`);
    if (s.gpu) set("#st-gpu", "ok", `${esc(s.gpu.name.replace("NVIDIA GeForce ", ""))} · ${(s.gpu.mem_used_mb / 1024).toFixed(1)}/${(s.gpu.mem_total_mb / 1024).toFixed(0)} GB`, "nvidia-smi 실측");
    else set("#st-gpu", "warn", "GPU 정보 없음", "nvidia-smi 를 찾지 못함 (풀 재생은 GPU 없이도 동작)");
    if (s.ollama.ok) {
      const miss = Object.entries(s.ollama.models).filter(([, v]) => !v.installed).map(([k]) => k);
      const run = s.ollama.running.map((m) => `${m.name} (${m.size_vram_mb} MB)`).join("\n") || "로드된 모델 없음";
      set("#st-ollama", miss.length ? "warn" : "ok", `Ollama ${esc(s.ollama.version || "")} · ${miss.length ? "모델 누락 " + miss.join(",") : "3계열 준비"}`,
        `${s.ollama.url}\n필요 모델: ${Object.values(s.ollama.models).map((v) => v.tag + (v.installed ? " ✓" : " ✗")).join(", ")}\n실행 중: ${run}`);
    } else set("#st-ollama", "bad", "Ollama 미연결", s.ollama.error + "\nLIVE 생성 불가 — 풀 재생은 가능");
    if (s.net.available) set("#st-net", s.net.external.length ? "warn" : "ok", `외부 연결 ${s.net.external.length}건`,
      (s.net.external.length ? "활성 연결:\n" + s.net.external.join("\n") : "데모 앱 프로세스의 활성 원격 연결 없음 (Ollama 는 127.0.0.1)") +
      "\n탭 2 ‘온라인 확인’ 중에는 GitHub·SonarCloud 공개 API(읽기 전용) 연결이 잠시 잡힌다" +
      (s.net.closed && s.net.closed.length ? "\n종료 대기 중인 과거 연결:\n" + s.net.closed.join("\n") : ""));
    else set("#st-net", "", "외부 연결 확인 불가", "psutil 미설치");
    const sc = s.scripts.replay_rq2;
    const allOrig = Object.values(s.scripts).every((v) => v.source.startsWith("원본"));
    set("#st-engine", allOrig ? "ok" : "", `엔진 ${allOrig ? "원본" : "번들 사본"} · RAG ${s.rag.startsWith("준비") ? "준비" : "대기"}`,
      Object.entries(s.scripts).map(([k, v]) => `${k}.py — ${v.source}, sha ${v.sha256}${v.same_as_vendor ? " (사본과 동일)" : " (사본과 다름!)"}`).join("\n") + `\nRAG: ${s.rag}\n예열: ${s.warm}`);
    STATUS = s;
  } catch (e) { /* 서버 재시작 중 */ }
}
let STATUS = null;

// ── 탭 ──────────────────────────────────────────────────────────────
const inited = {};
function showTab(n) {
  $$(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab == n));
  $$(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab" + n));
  history.replaceState(null, "", "#t" + n);
  if (!inited[n]) { inited[n] = true; [initT0, initT1, initT2, initT3, initT4][n](); }
  else if (n == 2 && t2pool === "run") fillTraceDocs();
}
$$(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
addEventListener("hashchange", () => { const m = location.hash.match(/#t(\d)/); if (m) showTab(m[1]); });
document.addEventListener("keydown", (e) => {
  if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
  const KEY = { "1": "0", "2": "4", "3": "1", "4": "2", "5": "3" };   // 화면 번호 → 내부 탭 id
  if (KEY[e.key]) showTab(KEY[e.key]);
});

// ── ADR 출력 보기: 마크다운 렌더링 (외부 라이브러리 없음, 원문은 먼저 이스케이프) ──
function mdInline(t) {
  let h = esc(t);
  h = h.replace(/&lt;br\s*\/?&gt;/gi, "<br>");
  h = h.replace(/`([^`]+)`/g, "<code>$1</code>");
  h = h.replace(/\*\*([^*]+?)\*\*/g, "<strong>$1</strong>");
  return h;
}
function mdToHtml(src) {
  const L = String(src || "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  const isSep = (l) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l || "");
  const cells = (l) => { let x = l.trim(); if (x.startsWith("|")) x = x.slice(1); if (x.endsWith("|")) x = x.slice(0, -1); return x.split("|").map((c) => c.trim()); };
  const LIST = /^\s*([-*+]|\d+[.)])\s+/, HR = /^\s*(-{3,}|\*{3,}|_{3,})\s*$/;
  let i = 0;
  while (i < L.length) {
    const l = L[i];
    if (!l.trim()) { i++; continue; }
    let m;
    if ((m = l.match(/^\s*(#{1,6})\s+(.*)$/))) { const n = m[1].length; out.push(`<h${n}>${mdInline(m[2])}</h${n}>`); i++; continue; }
    if (HR.test(l)) { out.push("<hr>"); i++; continue; }
    if (/^\s*```/.test(l)) {
      const buf = []; i++;
      while (i < L.length && !/^\s*```/.test(L[i])) buf.push(L[i++]);
      i++; out.push(`<pre class="mdcode">${esc(buf.join("\n"))}</pre>`); continue;
    }
    if (l.trim().startsWith("|") && isSep(L[i + 1])) {
      const head = cells(l); i += 2;
      const rows = [];
      while (i < L.length && L[i].trim().startsWith("|")) rows.push(cells(L[i++]));
      out.push(`<table class="mdt"><thead><tr>${head.map((c) => `<th>${mdInline(c)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${mdInline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    if (LIST.test(l)) {
      const ord = /^\s*\d+[.)]\s+/.test(l), items = [];
      while (i < L.length && LIST.test(L[i])) items.push(L[i++].replace(LIST, ""));
      out.push(`<${ord ? "ol" : "ul"}>${items.map((t) => `<li>${mdInline(t)}</li>`).join("")}</${ord ? "ol" : "ul"}>`);
      continue;
    }
    if (/^\s*>/.test(l)) {
      const buf = [];
      while (i < L.length && /^\s*>/.test(L[i])) buf.push(L[i++].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${buf.map(mdInline).join("<br>")}</blockquote>`); continue;
    }
    const buf = [];
    while (i < L.length && L[i].trim() && !/^\s*(#{1,6}\s|```|>|\|)/.test(L[i]) && !LIST.test(L[i]) && !HR.test(L[i])) buf.push(L[i++]);
    if (!buf.length) buf.push(L[i++]);
    out.push(`<p>${buf.map(mdInline).join("<br>")}</p>`);
  }
  return out.join("");
}
const GEN = { view: (() => { try { return localStorage.getItem("sqa.genView") || "md"; } catch (e) { return "md"; } })(), big: false, pending: {} };
function genTextOf(sel) {
  const S = sel === "#t4-gen" ? T4 : T0;
  const c = S.cands[S.cur];
  return c ? c.text : "";
}
function renderGen(sel, follow = false) {
  const el = $(sel); if (!el) return;
  const md = GEN.view === "md", text = genTextOf(sel);
  el.classList.toggle("md", md); el.classList.toggle("raw", !md);
  const S = sel === "#t4-gen" ? T4 : T0, c = S.cands[S.cur];
  if (!text && c && c.end) {   // 생성이 끝났는데 본문이 없음 — 사유를 보여 준다 (빈 칸으로 두지 않음)
    const e = c.end;
    el.innerHTML = `<div class="genempty"><b>출력 없음 (0자)</b><br>` +
      (e.error ? `Ollama 오류: <code>${esc(e.error)}</code><br>` : "") +
      (e.done_reason ? `종료 사유: ${esc(e.done_reason)}<br>` : "") +
      (e.thinking_chars ? `내부 추론만 ${e.thinking_chars.toLocaleString()}자 생성하고 본문을 내지 않음<br>` : "") +
      (e.error ? "생성 호출이 실패해 이 실행을 끝냈습니다 — 실패한 호출은 후보로 계측하지 않습니다." : "모델이 빈 응답을 돌려줬습니다. 신호 Q·S=0 은 이 빈 출력을 계측한 결과입니다.") +
      `<br><span class="small">흔한 원인: VRAM 부족으로 모델 로드 실패(앞선 모델이 메모리에 남음) · 이미지+프롬프트가 컨텍스트 한도 초과. <code>ollama ps</code> 로 확인</span></div>`;
    return;
  }
  if (md) el.innerHTML = mdToHtml(text); else el.textContent = text;
  if (follow) el.scrollTop = el.scrollHeight;
}
function queueGen(sel) {   // 스트리밍 중에는 화면 갱신을 프레임 단위로 묶는다
  if (GEN.pending[sel]) return;
  GEN.pending[sel] = true;
  requestAnimationFrame(() => { GEN.pending[sel] = false; renderGen(sel, true); });
}
function initGenBars() {
  const sync = () => {
    $$(".genview button").forEach((b) => b.classList.toggle("on", b.dataset.v === GEN.view));
    $$(".genbig").forEach((b) => { b.classList.toggle("on", GEN.big); b.textContent = GEN.big ? "작게 ⤡" : "크게 ⤢"; });
    $$(".gen").forEach((g) => g.classList.toggle("big", GEN.big));
  };
  $$(".genview button").forEach((b) => b.addEventListener("click", () => {
    GEN.view = b.dataset.v;
    try { localStorage.setItem("sqa.genView", GEN.view); } catch (e) { }
    sync(); renderGen("#t0-gen"); renderGen("#t4-gen");
  }));
  $$(".genbig").forEach((b) => b.addEventListener("click", () => { GEN.big = !GEN.big; sync(); }));
  sync();
}

// ═════════════════════ 탭 0: 파이프라인 실행 ═════════════════════
const STAGE_NAMES = ["입력 수집", "컨텍스트 구성", "후보 생성", "신호 계측·분기", "의미 검증", "검토 큐", "확정"];
const T0 = { mode: "live", run: null, es: null, cands: {}, order: [], cur: null, stageT: {}, tau: null, t: 0,
  replaying: false, gpuPeak: null, gens: 0, recorded: 0, timer: null, chosen: null };

async function loadT0Docs(pick) {
  const m = $("#t0-model").value, k = +$("#t0-k").value;
  const [docs, st, adrs] = await Promise.all([api("/api/docs?model=" + m), api("/api/intake/status").catch(() => ({ uploads: [] })), api("/api/adrcheck/list").catch(() => [])]);
  T0.adrs = adrs || [];
  const sel = $("#t0-doc"), prev = pick || sel.value;
  const pathOf = (d) => d.paths[k - 1] ? PATH_KO[d.paths[k - 1]] : "?";
  docs.sort((a, b) => (b.in_bundle - a.in_bundle));
  T0.uploads = st.uploads || [];
  const up = T0.uploads.map((u) => `<option value="upload:${esc(u.doc)}">✚ ${esc(u.doc)} — 신규 입력 · ${u.images}장 ${u.classified ? `(개념도 ${u.concept.length}) ` : "(미분류) "}${u.selected ? "선택 " + esc(u.selected) : "개념도 미선택"} · LIVE 전용</option>`).join("");
  const ad = T0.adrs.map((a) => `<option value="adr:${esc(a.id)}">✔ ${esc(a.name)} — 입력 ADR 검증 · ${esc(a.format_ko.split(" (")[0])} · 항목 ${a.n_items}${a.origin ? " · " + esc(a.origin) : ""}</option>`).join("");
  sel.innerHTML = (ad ? `<optgroup label="입력 ADR (문서 검증 · 생성 없음)">${ad}</optgroup>` : "") + (up ? `<optgroup label="신규 입력 문서 (runs/uploads)">${up}</optgroup>` : "") +
    ((ad || up) ? `<optgroup label="실험 문서 (RQ2 65건)">` : "") +
    docs.map((d) => `<option value="${esc(d.doc)}">${d.in_bundle ? "★ " : ""}${esc(d.doc)} — ${MODEL_KO[m]}·회전${k} 기록: ${pathOf(d)}</option>`).join("") + ((ad || up) ? "</optgroup>" : "");
  if (prev && [...sel.options].some((o) => o.value === prev)) sel.value = prev;
  onT0DocChange();
}
function onT0DocChange() {
  const v = $("#t0-doc").value, isUp = v.startsWith("upload:"), isAdr = v.startsWith("adr:");
  const poolBtn = $('#t0-mode button[data-mode="pool"]');
  poolBtn.disabled = isUp;
  $("#t0-mode").hidden = isAdr; $("#t0-k-l").hidden = isAdr; $("#t0-basis-l").hidden = !isAdr;
  $("#t0-model-lt").textContent = isAdr ? "τ 작동점 계열 (판정 임계값)" : "기본 생성 모델 M_default";
  if (isAdr) { setMode(T0.mode); renderAdrList(); return; }
  if (isUp && T0.mode === "pool") setMode("live");
  // 신규 입력 문서를 고르면 썸네일·분류 결과를 펼쳐 보여 준다 (진행 중 작업과 같은 문서면 그대로 둔다)
  if (isUp && !(T0.job && T0.intake && T0.intake.doc === v.slice(7))) { $("#t0-intake").hidden = false; loadIntakeDoc(v.slice(7)); }
}

async function initT0() {
  await loadT0Docs();
  $("#t0-model").addEventListener("change", () => { loadT0Docs(); setMode(T0.mode); });
  $("#t0-k").addEventListener("change", () => loadT0Docs());
  $("#t0-doc").addEventListener("change", onT0DocChange);
  $("#t0-new").addEventListener("click", async () => {
    $("#t0-intake").hidden = false; loadIntakeStatus();
    if (!(await resumeIntake()) && !T0.job) { const v = $("#t0-doc").value; if (v.startsWith("upload:")) loadIntakeDoc(v.slice(7)); }
  });
  resumeIntake();
  $("#t0-intake-close").addEventListener("click", () => { $("#t0-intake").hidden = true; });
  $("#t0-adrnew").addEventListener("click", () => { $("#t0-adrbox").hidden = false; renderAdrList(); });
  $("#t0-adr-close").addEventListener("click", () => { $("#t0-adrbox").hidden = true; });
  $("#t0-adrup").addEventListener("click", uploadAdrT0);
  $("#t0-basis").addEventListener("change", () => setMode(T0.mode));
  $("#t0-ingest").addEventListener("click", startIngest);
  $("#t0-ingest-stop").addEventListener("click", () => T0.job && post(`/api/intake/job/${T0.job}/cancel`, {}));
  $$("#t0-mode button").forEach((b) => b.addEventListener("click", () => { if (!b.disabled) setMode(b.dataset.mode); }));
  $("#t0-run").addEventListener("click", startRun);
  $("#t0-stop").addEventListener("click", () => T0.run && post(`/api/run/${T0.run}/cancel`, {}));
  $("#t0-runs").addEventListener("change", (e) => e.target.value && replayRecorded(e.target.value));
  setMode(STATUS && STATUS.ollama && STATUS.ollama.ok ? "live" : "pool");
  loadRuns();
  resetT0();
}

function setMode(m) {
  T0.mode = m;
  $$("#t0-mode button").forEach((b) => b.classList.toggle("on", b.dataset.mode === m));
  if ($("#t0-doc") && $("#t0-doc").value.startsWith("adr:")) {
    const a = (T0.adrs || []).find((x) => "adr:" + x.id === $("#t0-doc").value) || {};
    const md = $("#t0-model").value;
    $("#t0-modenote").innerHTML = `<b>ADR 문서 검증</b> — <b>${esc(a.name || "")}</b>(${esc(a.format_ko || "")}${a.origin ? " · 출처 " + esc(a.origin) : ""})을 생성 없이 판정합니다: 1 입력 → 2 형식 진단 → 3 (생성 없음) → 4 신호 계측·<b>관문</b>(정의 3.5 Acc(D), 재시도·앙상블 없음) → 5 의미 규칙 v1.0 → 6 검토 큐 → 7 검증 보고서 저장.
      <br>판정 기준 <b>${$("#t0-basis").value === "norm" ? "형식 정규화본 (내용 중심)" : "원문 그대로 (논문 계측기)"}</b> · 임계값 ${MODEL_KO[md]} τ* 작동점(논문 생성 풀에서 정한 값을 외삽) · 귀결: <span class="path pass">통과</span> / <span class="path revise">보완 요청</span> / <span class="path escalate_hard">상향 위임</span>
      <br><span class="muted">이 검증은 문서에 기록된 의사결정의 품질(형식·분량·의미 규칙)만 봅니다. 결정이 코드에서 지켜지는지는 탭 2 GitHub 폐쇄 루프(정적 분석 대조)에서 확인합니다.</span>`;
    return;
  }
  $("#t0-modenote").innerHTML = m === "live"
    ? "<b>LIVE</b> — 이 PC의 Ollama(127.0.0.1)로 실제 생성합니다. 생성할 때마다 결과가 달라질 수 있고, 그 비결정성이 통제가 필요한 이유입니다."
    : "<b>실험 풀 재생</b> — ‘후보 생성’ 단계만 RQ2 생성 풀(실험 당시 출력)에서 읽고, 신호 계측·규칙 검증·PQADC 분기·검토·저장은 지금 계산합니다. 목록의 ‘기록’ 경로는 선택한 M_default·회전으로 재생했을 때의 결과입니다.";
  if ($("#t0-doc") && $("#t0-doc").value.startsWith("upload:")) $("#t0-modenote").innerHTML = "<b>신규 입력 문서</b> — 실험 기록이 없으므로 LIVE 생성만 가능합니다. 입력·컨텍스트 단계는 업로드한 PDF 에서 추출한 개념도와 분류 근거(reasoning)를 쓰고, 검색·생성·분기·검토는 실험 문서와 동일합니다. 임계값 τ* 는 실험 분포에서 정한 값을 그대로 적용합니다(운영 적용 가정).";
  const md = $("#t0-model") ? $("#t0-model").value : "qwen";
  const others = ["gemma", "qwen", "ministral"].filter((f) => f !== md).map((f) => MODEL_KO[f]).join("·");
  $("#t0-modenote").innerHTML += ` <br>M_default = <b>${MODEL_KO[md]}</b> — 첫 생성·재시도 담당 · 앙상블 분기에서만 ${others} 추가 호출 · 임계값: ${MODEL_KO[md]} 자체 이력의 τ* 작동점`;
}

async function loadRuns() {
  try {
    const rs = await api("/api/runs");
    $("#t0-runs").innerHTML = `<option value="">— 선택하면 기록을 재생 (${rs.length}건) —</option>` +
      rs.map((r) => `<option value="${r.run_id}">${r.run_id} · ${r.mode === "input" ? "ADR 검증" : r.mode === "live" ? "LIVE" : "풀"} · ${MODEL_KO[r.m_default] || ""} · ${esc(r.mode === "input" ? (((T0.adrs || []).find((a) => "adr:" + a.id === r.doc) || {}).name || r.doc) : r.doc)} · ${PATH_KO[r.path] || r.path} · ${r.review}</option>`).join("");
  } catch (e) { }
}

function resetT0() {
  Object.assign(T0, { cands: {}, order: [], cur: null, stageT: {}, gens: 0, gpuPeak: null, recorded: 0, chosen: null, meta: null, finalPath: null });
  $("#t0-steps").innerHTML = STAGE_NAMES.map((n, i) => `<li data-n="${i + 1}"><div class="n">${i + 1}단계</div><div class="nm">${n}</div><div class="tm"></div></li>`).join("");
  $("#t0-input").innerHTML = '<span class="muted">실행하면 개념도와 검색 컨텍스트가 표시됩니다.</span>';
  $("#t0-ctabs").innerHTML = ""; $("#t0-gen").innerHTML = ""; $("#t0-genmeta").textContent = "";
  $("#t0-signals").innerHTML = '<span class="muted">후보가 생성될 때마다 Q·S·C·hard 와 수용 조건 Acc(D)를 계산합니다.</span>';
  $("#t0-declog").innerHTML = "";
  $("#t0-sem").innerHTML = '<span class="muted">채택 후보에 적용된 규칙과 위반 근거가 표시됩니다.</span>';
  $("#t0-queue").innerHTML = '<span class="muted">분기 결과가 검토 큐로 들어오면 승인/반려할 수 있습니다.</span>';
  renderMetrics();
}

function renderMetrics(extra = {}) {
  const m = [
    ["총 경과", T0.t ? `${T0.t.toFixed(1)}<small> 초</small>` : "–", T0.replaying ? "기록 재생" : "데모 실측"],
    (T0.meta && T0.meta.input) ? ["생성 호출", `0<small> 회</small>`, "입력 ADR — 생성 없이 검증"] : ["생성 호출", `${T0.gens}<small> 회</small>`, ({ qwen: "논문 평균 1.63회 (표 4-3)", gemma: "논문 평균 1.54회 (제6장 제1절)", ministral: "재생 평균 1.92회 (엔진 재계산)" })[(T0.meta && T0.meta.m_default) || $("#t0-model").value]],
    ["GPU 최대 사용", T0.gpuPeak ? `${(T0.gpuPeak / 1024).toFixed(1)}<small> GB</small>` : "–", "nvidia-smi · 데모 실측"],
  ];
  if (T0.recorded) m.push(["실험 당시 생성 시간 합", `${T0.recorded.toFixed(0)}<small> 초</small>`, "pool_manifest 기록"]);
  if (extra.path) m.push([(T0.meta && T0.meta.input) ? "관문 결과" : "분기 결과", `<span class="path ${extra.path}">${PATH_KO[extra.path]}</span>`, ""]);
  $("#t0-metrics").innerHTML = m.map(([k, v, t]) => `<div class="metric"><div class="k">${k}</div><div class="v">${v}</div><div class="tag">${t}</div></div>`).join("");
}

async function startRun() {
  if (T0.timer) { clearTimeout(T0.timer); T0.timer = null; }
  resetT0(); T0.replaying = false;
  $("#t0-run").disabled = true; $("#t0-stop").disabled = false;
  try {
    const isAdr = $("#t0-doc").value.startsWith("adr:");
    const r = await post("/api/run", { doc: $("#t0-doc").value, mode: isAdr ? "input" : T0.mode, k: +$("#t0-k").value, m_default: $("#t0-model").value, basis: $("#t0-basis").value });
    T0.run = r.run_id;
    T0.es = sseFollow(`/api/run/${r.run_id}/events`, onEvent);
  } catch (e) {
    alert("실행 시작 실패: " + e.message);
    $("#t0-run").disabled = false; $("#t0-stop").disabled = true;
  }
}

async function replayRecorded(id) {
  if (T0.timer) clearTimeout(T0.timer);
  resetT0(); T0.replaying = true; T0.run = null;
  const evs = await api(`/api/runs/${id}`);
  $("#t0-modenote").innerHTML = `<b>기록 재생</b> — 저장된 실행 ${esc(id)} 의 이벤트를 시간 순서대로 다시 보여 줍니다(대기 구간은 최대 0.6초로 압축). 결정·신호 값은 당시 기록 그대로입니다.`;
  let i = 0;
  const step = () => {
    if (i >= evs.length) { T0.timer = null; return; }
    const e = evs[i++];
    onEvent(e, true);
    const next = evs[i];
    const dt = next ? Math.min(0.6, Math.max(0, next.t - e.t)) : 0;
    T0.timer = setTimeout(step, dt * 1000);
  };
  step();
}

function stageEl(n) { return $(`#t0-steps li[data-n="${n}"]`); }

function onEvent(e, recorded = false) {
  T0.t = e.t || T0.t;
  switch (e.type) {
    case "meta": T0.tau = e.tau; T0.meta = e;
      if (e.stage_names) Object.entries(e.stage_names).forEach(([n, nm]) => { const li = stageEl(n); if (li) $(".nm", li).textContent = nm; });
      $("#t0-sig-h").innerHTML = e.input ? "신호 계측·관문 <small>4단계 · 정의 3.5 Acc(D) · 재시도·앙상블 없음</small>" : "신호 계측·분기 <small>4단계 · PQADC</small>";
      if (e.calib) $("#t0-sig-h").innerHTML += ` <small class="${e.calib.env_match ? "" : "ng"}" data-tip="${esc(e.calib.note || "")}">· 보정 프로파일: ${esc(e.calib.label || e.calib.name)} (W_ref ${e.w_ref})${e.calib.env_match ? "" : " · 미보정: 실행 환경과 불일치"}</small>`;
      break;
    case "adr_doc": renderAdrDoc(e); break;
    case "adr_format": renderAdrFormat(e); break;
    case "stage": {
      const li = stageEl(e.n);
      if (e.state === "start") { li.classList.add("run"); li.classList.remove("done"); T0.stageT[e.n] = T0.stageT[e.n] ?? e.t; T0.stageStart = e.t; li.dataset.s = e.t; li.dataset.open = "1"; }
      else { li.classList.remove("run"); li.classList.add("done");
        const acc = (+li.dataset.acc || 0) + (li.dataset.open === "1" ? e.t - (+li.dataset.s || e.t) : 0); li.dataset.acc = acc; li.dataset.open = "";
        $(".tm", li).textContent = e.skipped ? "건너뜀" : `${acc.toFixed(1)}초` + (e.n === 4 && e.path ? ` · ${PATH_KO[e.path]}` : ""); }
      break;
    }
    case "input": renderInput(e); break;
    case "context": renderContext(e); break;
    case "gen_start": {
      T0.cands[e.cand] = { text: "", meta: e, sig: null };
      T0.order.push(e.cand); if (e.source !== "input" && e.source !== "norm") T0.gens++;
      if (e.recorded_elapsed) T0.recorded += +e.recorded_elapsed;
      selectCand(e.cand); renderCtabs(); break;
    }
    case "token": {
      const c = T0.cands[e.cand]; if (!c) break;
      c.text += e.text;
      if (T0.cur === e.cand) queueGen("#t0-gen");
      break;
    }
    case "thinking": { const c = T0.cands[e.cand]; if (c) { c.think = e.chars; if (T0.cur === e.cand && !c.text) $("#t0-gen").textContent = `(모델 내부 추론 중 · ${e.chars.toLocaleString()}자 — 화면에는 최종 출력만 표시)`; } break; }
    case "gen_end": { const c = T0.cands[e.cand]; if (c) c.end = e; if (T0.cur === e.cand) renderGenMeta(); break; }
    case "signals": { const c = T0.cands[e.cand]; if (c) c.sig = e; renderSignals(); break; }
    case "decision": renderDecision(e); break;
    case "semantic": renderSemantic(e); break;
    case "queue": renderQueue(e, recorded || T0.replaying); break;
    case "reviewed": renderReviewed(e); break;
    case "saved": renderSaved(e); break;
    case "gpu": T0.gpuPeak = Math.max(T0.gpuPeak || 0, e.peak_mb || e.used_mb); break;
    case "info": $("#t0-declog").insertAdjacentHTML("beforeend", `<li class="muted">${esc(e.msg)}</li>`); break;
    case "error": $("#t0-declog").insertAdjacentHTML("beforeend", `<li class="ng">오류: ${esc(e.msg)}</li>`); break;
    case "end":
      $("#t0-run").disabled = false; $("#t0-stop").disabled = true;
      $$("#t0-steps li.run").forEach((l) => l.classList.remove("run"));
      if (T0.es) { T0.es.close(); T0.es = null; }
      if (!T0.replaying) loadRuns();
      break;
  }
  renderMetrics({ path: T0.finalPath });
}

function renderInput(e) {
  const img = e.image ? `<div class="imgbox"><img src="/api/input-image?doc=${encodeURIComponent(e.doc)}" alt="시스템 개념도"></div>` : '<div class="muted">개념도 이미지 없음</div>';
  if (e.image_src === "신규 업로드") { $("#t0-input").innerHTML = `${img}<dl class="kv"><dt>문서</dt><dd>${esc(e.doc.replace(/^upload:/, ""))} <span class="badge warn">신규 입력</span></dd><dt>개념도</dt><dd>${esc(e.image_rel.split(/[\\/]/).slice(-1)[0])} <span class="badge">${esc(e.image_rel.split(/[\\/]/).slice(-2)[0])}</span></dd></dl><div id="t0-ctx" class="muted">컨텍스트 구성 중…</div>`; return; }
  $("#t0-input").innerHTML = `${img}<dl class="kv"><dt>문서</dt><dd>${esc(e.doc)}</dd><dt>개념도</dt><dd>${esc(e.image_rel.split(/[\\/]/).slice(-1)[0])} <span class="badge">${e.image_src}</span></dd></dl><div id="t0-ctx" class="muted">컨텍스트 구성 중…</div>`;
}

function renderContext(e) {
  const r = e.retrieved || [];
  const docs = r.length
    ? `<div class="small">하이브리드 검색(Chroma 벡터 k=5 + BM25 k=5) — 질의: “${esc(e.query)}” → ${r.length}건</div>` +
      r.slice(0, 6).map((d) => `<div class="snip" data-tip="${esc(d.preview)}"><b>${esc((d.source || "").split(/[\\/]/).slice(-1)[0] || "문서")}${d.page !== null && d.page !== undefined ? " p." + d.page : ""}</b> · ${d.len}자<br>${esc(d.preview.slice(0, 140))}…</div>`).join("")
    : `<div class="small">검색기: ${esc(e.rag)}</div>`;
  $("#t0-ctx").outerHTML = `<div>${docs}${e.constraint ? `<div class="small">구조 검색(SPARQL): ${e.constraint.n_lines ? `개념 ${e.constraint.entities.length}개 인식 · 제약 ${e.constraint.n_lines}줄 (${e.constraint.len}자)을 프롬프트 앞에 주입` : "인식된 SAREF4AGRI 개념 없음 (제약 섹션 없이 진행)"}</div>${e.constraint.n_lines ? `<div class="snip">${esc(e.constraint.lines.join("\n"))}</div>` : ""}` : (e.onto ? `<div class="small">구조 검색(SPARQL): ${esc(e.constraint_skip || (e.onto.startsWith("준비됨") ? "설정에서 끔" : e.onto))}</div>` : "")}<div class="small">보조 텍스트: ${esc(e.supp_source)} · ${e.supp_len}자</div><div class="snip">${esc(e.supp_preview)}</div><div class="small">프롬프트 ${e.prompt_len.toLocaleString()}자 · 구성 ${e.elapsed}초</div></div>`;
}

function renderCtabs() {
  $("#t0-ctabs").innerHTML = T0.order.map((id) => {
    const c = T0.cands[id];
    return `<button class="${id === T0.cur ? "on" : ""} ${id === T0.chosen ? "chosen" : ""}" data-c="${esc(id)}">${esc(MODEL_KO[c.meta.family] || c.meta.family)}${id.includes("·") ? " · " + esc(id.split("·")[1]) : ""}</button>`;
  }).join("");
  $$("#t0-ctabs button").forEach((b) => b.addEventListener("click", () => selectCand(b.dataset.c)));
}
function selectCand(id) {
  T0.cur = id; renderCtabs();
  renderGen("#t0-gen"); renderGenMeta();
}
function renderGenMeta() {
  const c = T0.cands[T0.cur]; if (!c) return;
  const m = c.meta, e = c.end || {};
  const parts = [`${m.model}`, m.seed ? `seed ${m.seed}` : null];
  if (m.source === "input") parts.push(`파일 ${m.file || ""}`, m.origin ? `출처 ${m.origin}` : null, "생성 없음");
  if (m.source === "norm") parts.push("원문 절을 템플릿 표 행으로 옮긴 사본 · 내용 추가 없음 · 계측 비교용");
  if (m.source === "pool" && m.recorded_label && m.recorded_label !== m.model) parts.push(`기록 라벨 ${esc(m.recorded_label)}`);
  if (m.source === "pool") parts.push(`풀 기록 ${esc(m.file)}`, m.recorded_elapsed ? `실험 당시 ${m.recorded_elapsed}초` : null);
  if (e.elapsed) parts.push(`생성 ${e.elapsed}초`, e.first_token ? `첫 토큰 ${e.first_token}초` : null, e.tokens ? `${e.tokens} 토큰` : null, e.tok_per_s ? `${e.tok_per_s} tok/s` : null);
  if (e.chars) parts.push(`${e.chars.toLocaleString()}자`);
  else if (e.elapsed) parts.push("0자");
  if (e.prompt_tokens) parts.push(`입력 ${e.prompt_tokens.toLocaleString()} 토큰`);
  if (e.done_reason && e.done_reason !== "stop") parts.push(`종료 ${e.done_reason}`);
  if (e.error) parts.push(`오류 ${String(e.error).slice(0, 80)}`);
  if (e.thinking_chars) parts.push(`내부 추론 ${e.thinking_chars.toLocaleString()}자`);
  $("#t0-genmeta").textContent = parts.filter(Boolean).join(" · ");
}

function renderSignals() {
  const tau = T0.tau; if (!tau) return;
  const ck = (ok) => ok ? '<span class="ok">✓</span>' : '<span class="ng">✗</span>';
  const rows = T0.order.filter((id) => T0.cands[id].sig).map((id) => {
    const s = T0.cands[id].sig, a = s.acc;
    const accAll = a.hard_ok && a.Q_ok && a.S_ok && a.C_ok;
    const rowLabel = s.input ? (s.norm ? "형식 정규화본" : "원문") : esc(id);
    return `<tr class="${id === T0.chosen ? "chosen" : (T0.chosen ? "rej" : "")}"><td>${rowLabel}${s.input && id === T0.chosen ? ' <span class="badge th">판정 기준</span>' : ""}</td>
      <td data-tip="풍부도 ${s.richness} (단어 ${s.words}/W_ref ${T0.meta.w_ref}) · 5요소 ${s.five_elements}/5">${f(s.Q)} ${ck(a.Q_ok)}</td>
      <td data-tip="H1 ${s.s_checks.h1_report ? "✓" : "✗"} · ADR 섹션 ${s.s_checks.adr_section ? "✓" : "✗"} · ADR 표 ${s.s_checks.adr_table ? "✓" : "✗"} · 위험 섹션 ${s.s_checks.risk_section ? "✓" : "✗"} · 위험≥5 ${s.s_checks.risk_count_5 ? "✓" : "✗"} · 필드 ${s.risk_field_ratio}">${f(s.S)} ${ck(a.S_ok)}</td>
      <td data-tip="적용 규칙 ${s.n_applicable}개 중 통과 ${s.n_valid}개">${f(s.C)} ${ck(a.C_ok)}</td>
      <td>${s.hard ? '<span class="ng">위반</span>' : "–"}</td><td>${f(s.P, 3)}</td><td>${accAll ? '<span class="ok">1</span>' : '<span class="ng">0</span>'}</td></tr>`;
  }).join("");
  $("#t0-signals").innerHTML = `<table class="t"><tr><th>후보</th><th>Q</th><th>S</th><th>C</th><th>hard</th><th>P</th><th>Acc</th></tr>
    <tr class="hl"><td>임계값 τ</td><td>${f(tau.tau_Q)}</td><td>${f(tau.tau_S, 3)}</td><td>${f(tau.tau_C)}</td><td>—</td><td>τ_V ${f(tau.tau_V, 3)}</td><td></td></tr>${rows}</table>
    <div class="small">${T0.meta.input ? `입력 ADR: τ* 작동점(${esc(MODEL_KO[T0.meta.m_default])}) 외삽 적용 · V 는 단일 문서에 정의되지 않음 · P 는 참고값` : `τ* 작동점 (τ_S −20%, τ_V +20%) · M_default=${esc(MODEL_KO[T0.meta.m_default])}`}</div>`;
}

function renderDecision(e) {
  if (e.action === "final") {
    $("#t0-declog").innerHTML = e.steps.map((s) => `<li>${esc(s.msg)}</li>`).join("");
    T0.chosen = e.result.chosen; T0.finalPath = e.result.path;
    $("#t0-declog").insertAdjacentHTML("afterend", "");
    const old = $("#t0-final"); if (old) old.remove();
    if (e.verdict) {
      const v = e.verdict;
      $("#t0-declog").innerHTML = `<li>${esc(e.steps[0].msg)}</li>`;
      $("#t0-declog").insertAdjacentHTML("afterend", `<div class="final" id="t0-final"><span class="path ${e.result.path}">${PATH_KO[e.result.path]}</span> ${esc(v.label)}
        ${v.format_only ? '<span class="badge warn">형식만 미준수 — 정규화본은 통과</span>' : ""}
        ${v.reasons.length ? `<ul class="rs">${v.reasons.map((r) => `<li><span class="rk ${esc(r.kind)}">${esc(r.kind)}</span>${esc(r.msg)}</li>`).join("")}</ul>` : ""}
        <div class="small">판정 기준: ${e.result.chosen === "norm" ? "형식 정규화본" : "원문 (논문 계측기 그대로)"} · 생성 호출 0회</div></div>`);
      renderCtabs(); renderSignals();
      return;
    }
    $("#t0-declog").insertAdjacentHTML("afterend", `<div class="final" id="t0-final"><span class="path ${e.result.path}">${PATH_KO[e.result.path]}</span>
      채택 <b>${esc(e.result.chosen)}</b> · 생성 호출 ${e.result.calls}회 ${e.result.escalated ? '<span class="badge warn">상향 위임 → 검토 큐</span>' : ""}
      <div class="small">사유: ${esc(e.result.reason)}${e.result.path === "ensemble" ? " · 데모는 3계열 중 P 최대 후보를 대표로 표시(항목 수준 병합은 범위 밖)" : ""}</div></div>`);
    renderCtabs(); renderSignals();
  } else if (e.step) {
    $("#t0-declog").insertAdjacentHTML("beforeend", `<li>${esc(e.step.msg)}${e.action === "ensemble" ? " → 이질 계열 앙상블" : ""}</li>`);
  }
}

function renderSemantic(e, target = "#t0-sem") {
  const rows = e.rules.map((r) => {
    const why = [];
    if (r.trigger_hit?.length) why.push("트리거: " + r.trigger_hit.join(", "));
    if (r.type === "existence") why.push(r.require_hit?.length ? "요구 어휘: " + r.require_hit.slice(0, 4).join(", ") : "요구 어휘 없음");
    if (r.type === "relation") why.push(`주어 ${r.subject_hit.join(",")} · 목적어 ${r.object_hit.join(",")} · 관계어 ${r.relation_hit.length ? r.relation_hit.join(",") : "없음"}`);
    if (r.type === "relation" && r.onto) why.push(r.onto.grounded ? `온톨로지 근거 있음 (${r.onto.relation_iri} · ${[...new Set(r.onto.subject.map((x) => x.iri).concat(r.onto.object.map((x) => x.iri)))].join(", ")})` : `온톨로지 근거 없음 (${r.onto.detail || (r.onto.relation_declared ? "주체 또는 대상에 근거 있는 어휘 없음" : r.onto.relation_iri + " 미선언")})`);
    if (r.type === "constraint") why.push(r.forbid_hit.length ? "금지 조합: " + r.forbid_hit.map((c) => c.join("+")).join(" / ") : "금지 조합 없음");
    return `<tr class="${r.passed ? "" : "hl"}"><td>${r.id}</td><td class="l">${esc(r.description)}</td><td>${r.severity}</td><td style="white-space:nowrap">${r.passed ? '<span class="ok">통과</span>' : '<span class="ng">위반</span>'}</td><td class="l small" style="margin:0">${esc(why.join(" · "))}</td></tr>`;
  }).join("");
  $(target).innerHTML = `<div>${e.cand === "input" ? "입력 ADR <b>원문</b>" : e.cand === "norm" ? "입력 ADR <b>형식 정규화본</b>" : `채택 후보 <b>${esc(e.cand)}</b>`} · C = ${e.n_valid}/${e.n_applicable} = <b>${f(e.C)}</b> · hard 위반 ${e.hard ? '<span class="ng">있음</span>' : "없음"} <span class="badge">${esc(e.ruleset)}</span></div>
    ${e.rules.length ? `<table class="t" style="margin-top:8px"><tr><th>규칙</th><th class="l">설명</th><th>심각도</th><th>판정</th><th class="l">근거</th></tr>${rows}</table>` : '<div class="muted">이 문서에 적용되는 규칙이 없습니다 (C = 1.0).</div>'}
    <div class="small">적용되지 않은 규칙은 분모에서 제외 (C = N_valid / N_applicable, 부록 6)</div>
    ${(e.notes || []).length ? `<ul class="small" style="margin:4px 0 0;padding-left:18px">${e.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}`;
}

function renderQueue(e, recorded) {
  const li = stageEl(6); if (li && !recorded) $(".tm", li).textContent = "승인 대기 ↓";
  if (!recorded) setTimeout(() => $("#t0-queue").closest(".card").scrollIntoView({ behavior: "smooth", block: "center" }), 300);
  if (e.input) {
    $("#t0-queue").innerHTML = `<div><span class="badge ${e.escalated ? "warn" : "th"}">${esc(e.status)}</span> 관문 <span class="path ${e.path}">${PATH_KO[e.path]}</span></div>
      <div class="small">검토자가 관문 결과를 확인해 확정합니다. ‘수용’ 하면 ADR_verified.md 로 확정되고, ‘보완 요청’ 하면 사유가 검증 보고서에 남습니다(어느 쪽이든 보고서 저장).</div>
      ${recorded ? '<div class="small">기록 재생 중에는 당시의 검토 결과가 표시됩니다.</div>' : `
      <div class="queue-actions"><input type="text" id="t0-note" placeholder="검토 의견 (보완 요청 시 요구 사항)">
        <button class="good" id="t0-ok">${e.path === "pass" ? "수용 → 검증 확정" : "검토자 판단으로 수용"}</button><button class="bad" id="t0-no">보완 요청 회신</button></div>`}`;
    if (!recorded) {
      $("#t0-ok").addEventListener("click", () => post(`/api/run/${T0.run}/review`, { decision: "approve", note: $("#t0-note").value, pick: e.cand }));
      $("#t0-no").addEventListener("click", () => post(`/api/run/${T0.run}/review`, { decision: "reject", note: $("#t0-note").value }));
    }
    return;
  }
  const opts = e.candidates.map((c) => `<option value="${esc(c.id)}" ${c.id === e.cand ? "selected" : ""}>${esc(c.id)} (P ${f(c.P, 3)}, C ${f(c.C, 3)}${c.hard ? ", hard" : ""})</option>`).join("");
  $("#t0-queue").innerHTML = `<div><span class="badge ${e.escalated ? "warn" : "th"}">${esc(e.status)}</span> 경로 <span class="path ${e.path}">${PATH_KO[e.path]}</span> · 제안 후보 <b>${esc(e.cand)}</b></div>
    ${recorded ? '<div class="small">기록 재생 중에는 당시의 검토 결과가 표시됩니다.</div>' : `
    <div class="queue-actions"><label class="small" style="margin:0">확정할 후보 <select id="t0-pick">${opts}</select></label></div>
    <div class="queue-actions"><input type="text" id="t0-note" placeholder="검토 의견 (선택)">
      <button class="good" id="t0-ok">승인 → 확정</button><button class="bad" id="t0-no">반려</button></div>`}`;
  if (!recorded) {
    $("#t0-ok").addEventListener("click", () => post(`/api/run/${T0.run}/review`, { decision: "approve", note: $("#t0-note").value, pick: $("#t0-pick").value }));
    $("#t0-no").addEventListener("click", () => post(`/api/run/${T0.run}/review`, { decision: "reject", note: $("#t0-note").value }));
  }
}
function renderReviewed(e) {
  const inp = T0.meta && T0.meta.input;
  const ko = (inp ? { approve: "수용 (검증 확정)", reject: "보완 요청" } : { approve: "승인", reject: "반려" })[e.decision] || { timeout: "시간 초과", cancel: "중단" }[e.decision] || e.decision;
  $("#t0-queue").insertAdjacentHTML("beforeend", `<div class="final">검토 결과: <b>${ko}</b>${e.pick ? ` · 확정 후보 ${esc(e.pick)}` : ""}${e.note ? ` · “${esc(e.note)}”` : ""}</div>`);
  $$("#t0-queue button, #t0-queue input, #t0-queue select").forEach((b) => (b.disabled = true));
}
function renderSaved(e) {
  const inp = T0.meta && T0.meta.input;
  $("#t0-queue").insertAdjacentHTML("beforeend", `<div class="final"><b>${inp ? (e.confirmed ? "검증 확정 · 보고서 저장" : "검증 보고서 저장") : (e.confirmed ? "확정 저장" : "기록만 저장")}</b> <span class="small" style="display:inline">${esc(e.dir)}</span>
    <div class="files">${e.files.map(esc).join("<br>")}</div>
    ${e.report ? `<details open><summary class="sm" style="cursor:pointer">검증 보고서 (verification_report.md)</summary><div class="report gen md">${mdToHtml(e.report)}</div></details>` : ""}</div>`);
}

// ── 탭 1: ADR 문서 검증 ──
function renderAdrDoc(e) {
  $("#t0-input").innerHTML = `<dl class="kv"><dt>입력 ADR</dt><dd><b>${esc(e.name)}</b> <span class="badge th">문서 검증 · 생성 없음</span></dd>
    <dt>파일</dt><dd>${esc(e.file)} · ${(e.chars || 0).toLocaleString()}자 · 단어 ${(e.words || 0).toLocaleString()} · sha256 <span class="mono">${esc((e.sha256 || "").slice(0, 12))}</span></dd>
    ${e.origin ? `<dt>출처</dt><dd>${esc(e.origin)}</dd>` : ""}
    <dt>ADR 항목</dt><dd>${(e.items || []).map((i) => `<b>${esc(i.adr)}</b> ${esc(i.title)}${i.implicit ? ' <span class="muted">(머리 없음 → 문서 전체를 1건으로)</span>' : ""}`).join("<br>")}</dd>
    <dt>본문 언어</dt><dd>한글 비율 ${Math.round((e.hangul || 0) * 100)}%</dd></dl><div id="t0-adrfmt" class="adrfmt muted">형식 진단 중…</div>`;
}
function renderAdrFormat(e) {
  const el = $("#t0-adrfmt"); if (!el) return;
  const miss = Object.entries(e.missing || {}).filter(([, v]) => v.length).map(([k, v]) => `${esc(k)}: ${v.map(esc).join("·")}`).join(" / ");
  el.classList.remove("muted");
  el.innerHTML = `<div><b>형식</b> ${esc(e.label)} ${e.format === "thesis" ? '<span class="badge ok">계측기 전제 템플릿과 같음</span>' : '<span class="badge warn">템플릿과 다름 → 정규화본 병행 계측</span>'}</div>
    ${e.normalized ? `<div class="small">절 이동 ${e.moves.length}건: ${e.moves.slice(0, 8).map((m) => `${esc(m.from)}→${esc(m.to)}`).join(", ")}${e.moves.length > 8 ? " …" : ""}</div>
      <div class="small">${miss ? `원문에 없는 요소 — ${miss}` : "의사결정 5요소가 모두 원문에 있음"}</div>` : ""}`;
}
async function uploadAdrT0() {
  const f = $("#t0-adrfile").files && $("#t0-adrfile").files[0];
  if (!f) { alert("ADR 파일을 고르세요."); return; }
  try {
    const r = await post("/api/adrcheck/upload", { text: await f.text(), filename: f.name, origin: $("#t0-adrorigin").value.trim() });
    $("#t0-adrlog").innerHTML = `<span class="ok">저장</span> ${esc(r.name)} · ${esc(r.format_ko)} · 항목 ${r.n_items} · ${(r.chars || 0).toLocaleString()}자 — 위 ‘입력 문서’ 에서 선택되었습니다. ‘실행’ 을 누르세요.`;
    await loadT0Docs("adr:" + r.id);
  } catch (err) { $("#t0-adrlog").innerHTML = `<span class="ng">저장 실패: ${esc(err.message)}</span>`; }
}
function renderAdrList() {
  const box = $("#t0-adrlist"); if (!box) return;
  const cur = $("#t0-doc").value;
  const xs = T0.adrs || [];
  box.innerHTML = xs.length ? `<table class="adrlist"><tr><th>이름</th><th>형식</th><th>항목</th><th>출처</th><th>올린 시각</th></tr>${xs.map((a) => `<tr class="${"adr:" + a.id === cur ? "on" : ""}" data-v="adr:${esc(a.id)}" style="cursor:pointer">
    <td><b>${esc(a.name)}</b><br><span class="small" style="margin:0">${esc(a.file)} · ${(a.chars || 0).toLocaleString()}자</span></td><td>${esc(a.format_ko)}</td><td>${a.n_items}</td><td>${esc(a.origin || "–")}</td><td>${esc((a.at || "").replace("T", " "))}</td></tr>`).join("")}</table>` : '<div class="muted small">올린 ADR 없음</div>';
  $$("#t0-adrlist tr[data-v]").forEach((tr) => tr.addEventListener("click", () => { $("#t0-doc").value = tr.dataset.v; onT0DocChange(); }));
}

// ── 탭 0: 새 PDF 입력 (원 시스템 입력 파이프라인) ──
async function loadIntakeStatus() {
  try {
    const st = await api("/api/intake/status");
    if (!st.available) { $("#t0-intake-st").innerHTML = `<span class="ng">입력 파이프라인 사용 불가: ${esc(st.error || "")}</span>`; $("#t0-ingest").disabled = true; return; }
    $("#t0-ingest").disabled = false;
    $("#t0-intake-st").innerHTML = `원 코드 ${esc(st.code || "")} · ConvNeXt ${st.convnext ? '<span class="ok">✓</span>' : `<span class="ng">✗</span> ${esc(st.convnext_error || "")} (비전 LLM만으로 분류)`} · 비전 LLM ${esc(st.vision_model)}` +
      (Object.keys(st.errors || {}).length ? ` · <span class="ng">모듈 오류: ${esc(Object.entries(st.errors).map(([k, v]) => k + " " + v).join("; "))}</span>` : "");
    if (!st.convnext && !$("#t0-cls").dataset.touched) { /* ConvNeXt 없이도 분류는 가능 */ }
  } catch (e) { $("#t0-intake-st").innerHTML = `<span class="ng">${esc(e.message)}</span>`; }
}
async function startIngest() {
  const f = $("#t0-pdf").files[0];
  if (!f) { alert("PDF 파일을 고르세요."); return; }
  const fd = new FormData();
  fd.append("file", f); fd.append("classify", $("#t0-cls").checked ? "true" : "false"); fd.append("scanned", $("#t0-scan").checked ? "true" : "false");
  $("#t0-ingest").disabled = true; $("#t0-ingest-stop").disabled = false;
  $("#t0-intake-log").innerHTML = ""; $("#t0-intake-imgs").innerHTML = ""; T0.intake = { doc: null, images: [] };
  try {
    const r = await fetch("/api/intake/upload", { method: "POST", body: fd });
    if (!r.ok) throw new Error(await r.text());
    const { job_id } = await r.json();
    followJob(job_id, 0);
  } catch (e) { alert("업로드 실패: " + e.message); $("#t0-ingest").disabled = false; $("#t0-ingest-stop").disabled = true; }
}
function intakeLog(html) { $("#t0-intake-log").insertAdjacentHTML("beforeend", `<div>${html}</div>`); }
// SSE 대신 롱폴링: 연결이 잠깐 끊겨도 마지막 위치부터 다시 받는다 (분류는 이미지당 수십 초라 SSE 가 끊기기 쉬움)
async function followJob(jid, start = 0) {
  T0.job = jid;
  const my = (T0.follow = (T0.follow || 0) + 1);
  $("#t0-ingest").disabled = true; $("#t0-ingest-stop").disabled = false;
  let i = start, fails = 0;
  while (T0.follow === my) {
    let r;
    try {
      const res = await fetch(`/api/intake/job/${encodeURIComponent(jid)}/poll?start=${i}`);
      if (res.status === 404) { intakeLog('<span class="ng">서버에 작업이 없습니다 (서버 재시작?) — 저장된 결과를 불러옵니다</span>'); if (T0.intake && T0.intake.doc) await loadIntakeDoc(T0.intake.doc); break; }
      if (!res.ok) throw new Error(res.status);
      r = await res.json(); fails = 0;
    } catch (e) {
      fails++;
      $("#t0-intake-st").innerHTML = `<span class="ng">서버 응답 없음 — 재연결 시도 ${fails}회</span> (분류는 서버에서 계속 진행됩니다)`;
      await new Promise((ok) => setTimeout(ok, Math.min(10000, 1500 * fails)));
      continue;
    }
    for (const ev of r.events) onIntakeEvent(ev);
    i = r.next;
    if (r.done) break;
  }
  if (T0.follow === my) { $("#t0-ingest").disabled = false; $("#t0-ingest-stop").disabled = true; T0.job = null; }
}
// 저장된 intake.json 으로 썸네일·분류 결과 복원 (새로고침·재접속 후)
async function loadIntakeDoc(doc) {
  try {
    const j = await api("/api/intake/doc?doc=" + encodeURIComponent(doc));
    T0.intake = { doc: j.doc, images: j.images, selected: j.selected };
    const c = (k) => j.images.filter((x) => x.cls === k).length;
    const done = j.images.filter((x) => x.cls).length;
    $("#t0-intake-st").innerHTML = j.classifying && !T0.job
      ? `<span class="ng">분류가 ${j.progress ? j.progress.i + "/" + j.progress.n : ""}에서 멈춘 기록입니다</span> (서버 재시작 등) — 다시 넣으려면 PDF 를 다시 올리세요`
      : `<b>${esc(j.doc)}</b> · ${j.pages}쪽 · 이미지 ${j.images.length}장 · ` +
        (j.classified ? `분류 완료 — 개념도 ${c("concept")} · 구성도 ${c("config")} · 기타 ${c("other")} · 제외 ${c("filtered")}` : `분류 ${done}/${j.images.length}`) +
        (j.selected ? ` · 선택 <b>${esc(j.selected)}</b>` : " · 개념도 미선택 (썸네일을 눌러 고르세요)");
    renderThumbs();
  } catch (e) { $("#t0-intake-st").innerHTML = `<span class="ng">${esc(e.message)}</span>`; }
}
// 진행 중인 작업이 있으면 다시 붙는다
async function resumeIntake() {
  try {
    const jobs = await api("/api/intake/jobs");
    if (jobs.length) {
      const jb = jobs[jobs.length - 1];
      $("#t0-intake").hidden = false;
      if (T0.job === jb.id) return;
      $("#t0-intake-log").innerHTML = ""; intakeLog(`진행 중인 작업에 다시 연결: ${esc(jb.id)}`);
      followJob(jb.id, 0);
      return true;
    }
  } catch (e) { /* 무시 */ }
  return false;
}
function onIntakeEvent(e) {
  const CLS_KO = { concept: "개념도", config: "구성도", other: "기타", filtered: "제외" };
  switch (e.type) {
    case "intake_stage": intakeLog(e.state === "start" ? `<span class="spin"></span> ${esc(e.msg)}` : (e.skipped ? "분류 건너뜀 — 아래에서 개념도를 직접 고르세요" : "완료")); break;
    case "intake_extracted":
      T0.intake = { doc: e.doc, images: e.images };
      intakeLog(`<b>${esc(e.doc)}</b> · ${e.pages}쪽 · 이미지 ${e.images.length}장 (${esc(e.how)}, ${e.elapsed}초)`);
      renderThumbs(); break;
    case "intake_cls": {
      const im = T0.intake.images.find((x) => x.file === e.file); if (!im) break;
      if (e.state === "start") im.busy = true;
      else { Object.assign(im, { busy: false, cls: e.cls, final: e.final, conf: e.conf, llm: e.llm, elapsed: e.elapsed, why: e.why, error: e.error }); }
      renderThumbs(); $("#t0-intake-st").innerHTML = `분류 ${e.i}/${e.n} ${e.state === "start" ? "진행 중" : "완료"} — ${esc(e.file)}`; break;
    }
    case "intake_classified": {
      T0.intake.images = e.images; T0.intake.selected = e.selected;
      const n = e.images.filter((x) => x.cls === "concept").length;
      intakeLog(`분류 완료 — 개념도 ${n}장, 구성도 ${e.images.filter((x) => x.cls === "config").length}장, 기타·제외 ${e.images.length - n - e.images.filter((x) => x.cls === "config").length}장${e.selected ? ` · 선택 <b>${esc(e.selected)}</b>${e.auto ? " (첫 개념도 자동)" : ""}` : " · 개념도가 없으면 아래에서 직접 고르세요"}`);
      renderThumbs(); break;
    }
    case "error": intakeLog(`<span class="ng">오류: ${esc(e.msg)}</span>`); break;
    case "end":
      $("#t0-ingest").disabled = false; $("#t0-ingest-stop").disabled = true;
      if (T0.intake && T0.intake.doc) loadT0Docs("upload:" + T0.intake.doc);
      break;
  }
}
function renderThumbs() {
  const it = T0.intake; if (!it || !it.doc) return;
  const CLS_KO = { concept: "개념도", config: "구성도", other: "기타", filtered: "제외" };
  $("#t0-intake-imgs").innerHTML = it.images.map((im) => `<div class="thumb ${im.cls || ""} ${im.busy ? "busy" : ""} ${im.file === it.selected ? "on" : ""}" data-f="${esc(im.file)}"
      data-tip="${esc(im.file)} · ${im.w}×${im.h}${im.final ? "\n" + esc(im.final) + (im.conf !== null && im.conf !== undefined ? " · ConvNeXt " + im.conf : "") : ""}${im.llm ? "\n비전 LLM: " + esc(im.llm.classification || "") + " " + (im.llm.confidence ?? "") + "\n" + esc((im.llm.reasoning || "").slice(0, 300)) : ""}${im.why ? "\n" + esc(im.why) : ""}${im.error ? "\n오류: " + esc(im.error) : ""}">
      <img src="/api/intake/image?doc=${encodeURIComponent(it.doc)}&file=${encodeURIComponent(im.file)}" alt="">
      <div class="lab"><span>p.${im.page ?? "?"} ${esc(im.file)}</span><span>${im.busy ? '<span class="spin"></span>' : im.cls ? `<span class="badge ${im.cls === "concept" ? "ok" : ""}">${CLS_KO[im.cls]}</span>` : ""}</span></div></div>`).join("");
  $$("#t0-intake-imgs .thumb").forEach((t) => t.addEventListener("click", async () => {
    await post("/api/intake/select", { doc: it.doc, file: t.dataset.f });
    it.selected = t.dataset.f; renderThumbs();
    intakeLog(`개념도 선택: <b>${esc(t.dataset.f)}</b> — 입력 문서 목록에서 이 문서를 고르고 LIVE 생성으로 실행하세요`);
    loadT0Docs("upload:" + it.doc);
  }));
}

// ═════════════════════ 탭 1: 평가 의존성 ═════════════════════
const MCOL = { gemma: "--s1", qwen: "--s2", ministral: "--s3" };
async function initT1() {
  THESIS = THESIS || (await api("/api/thesis"));
  const docs = await api("/api/rq1/docs");
  docs.sort((a, b) => b.n_rank_orders - a.n_rank_orders || a.doc.localeCompare(b.doc));
  const groups = [...new Set(docs.map((d) => d.n_rank_orders))];
  $("#t1-doc").innerHTML = groups.map((g) => { const xs = docs.filter((d) => d.n_rank_orders === g);
    return `<optgroup label="레퍼런스별 순위 조합 ${g}가지 — ${xs.length}건">${xs.map((d) => `<option value="${esc(d.doc)}">${esc(d.doc)}</option>`).join("")}</optgroup>`; }).join("");
  $("#t1-doc").addEventListener("change", loadT1);
  $("#t1-legend").innerHTML = Object.entries(MCOL).map(([m, v]) => `<span><i style="background:var(${v})"></i>${MODEL_KO[m]}</span>`).join("");
  $("#t1-docnote").textContent = `RQ1 코퍼스 전체 ${docs.length}건 · 레퍼런스별 순위 조합이 많은 문서부터 묶어 정렬 (${groups.map((g) => `${g}가지 ${docs.filter((d) => d.n_rank_orders === g).length}건`).join(" · ")}, 데모 계산)`;
  renderEta();
  loadT1();
}

async function loadT1() {
  const d = await api("/api/rq1?doc=" + encodeURIComponent($("#t1-doc").value));
  const refs = Object.keys(d.mean);
  const W = 720, H = 360, L = 56, R = 20, T = 20, B = 44;
  const vals = d.points.map((p) => p.score);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.12 || 0.02; lo -= pad; hi += pad;
  const x = (i) => L + (i + 0.5) * ((W - L - R) / refs.length);
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "레퍼런스별 모델 점수" });
  const ticks = 5;
  for (let i = 0; i <= ticks; i++) {
    const v = lo + (hi - lo) * i / ticks;
    s.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "gd" }));
    s.append(svg("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, v.toFixed(3)));
  }
  refs.forEach((r, i) => s.append(svg("text", { x: x(i), y: H - 18, "text-anchor": "middle", class: "lbl" }, r)));
  s.append(svg("text", { x: 14, y: T + (H - T - B) / 2, transform: `rotate(-90 14 ${T + (H - T - B) / 2})`, "text-anchor": "middle" }, "Overall Score"));
  const models = ["gemma", "qwen", "ministral"];
  models.forEach((m, mi) => {
    const col = css(MCOL[m]);
    const off = (mi - 1) * 14;
    const pts = refs.map((r, i) => [x(i) + off, y(d.mean[r][m])]);
    s.append(svg("polyline", { points: pts.map((p) => p.join(",")).join(" "), fill: "none", stroke: col, "stroke-width": 2, opacity: 0.85 }));
    d.points.filter((p) => p.model === m).forEach((p) => {
      const i = refs.indexOf(p.ref);
      s.append(svg("circle", { cx: x(i) + off, cy: y(p.score), r: 3, fill: col, opacity: 0.35, "data-tip": `${MODEL_KO[m]} · ${p.ref} · 반복 ${p.rep}\n${p.score.toFixed(4)}` }));
    });
    pts.forEach((p, i) => {
      const rank = d.ranks[refs[i]].indexOf(m) + 1;
      s.append(svg("circle", { cx: p[0], cy: p[1], r: 6.5, fill: col, stroke: css("--surface"), "stroke-width": 2,
        "data-tip": `${MODEL_KO[m]} · 레퍼런스 ${refs[i]}\n평균 ${d.mean[refs[i]][m].toFixed(4)} · ${rank}위` }));
    });
  });
  $("#t1-chart").replaceChildren(s);
  $("#t1-ranks").innerHTML = `<h3 class="mt">이 문서의 레퍼런스별 순위 <small>반복 5회 평균</small></h3><table class="t"><tr><th>레퍼런스</th><th>1위</th><th>2위</th><th>3위</th></tr>${refs.map((r) => `<tr><td>${r}</td>${d.ranks[r].map((m) => `<td>${MODEL_KO[m]}</td>`).join("")}</tr>`).join("")}</table>
  <div class="small">순위 조합 ${d.n_rank_orders}가지 — 같은 출력이라도 무엇을 기준으로 재느냐에 따라 ‘더 나은 모델’이 바뀐다.</div>`;
}

function renderEta() {
  const t = THESIS.table_3_1;
  const parts = [["레퍼런스", t.eta2_reference, "#2a78d6"], ["레퍼런스×모델", t.eta2_interaction, "#86b6ef"], ["모델", t.eta2_model, "#8f8e86"]];
  const rest = 1 - parts.reduce((a, p) => a + p[1], 0);
  const W = 520, H = 42;
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "η² 분해" });
  let x0 = 0;
  for (const [k, v, c] of [...parts, ["잔차 등", rest, null]]) {
    const w = v * W;
    s.append(svg("rect", { x: x0 + 1, y: 6, width: Math.max(0, w - 2), height: 30, rx: 4, fill: c || css("--grid"), "data-tip": `${k}: η² = ${v.toFixed(3)}` }));
    x0 += w;
  }
  $("#t1-eta").innerHTML = "";
  $("#t1-eta").append(s);
  $("#t1-eta").insertAdjacentHTML("beforeend", `<div class="legend">${[...parts, ["잔차 등", rest, null]].map(([k, v, c]) => `<span><i style="background:${c || "var(--grid)"}"></i>${k} <b>${v.toFixed(3)}</b></span>`).join("")}</div><div class="small">레퍼런스 관련 효과의 합 ${(t.eta2_reference + t.eta2_interaction).toFixed(3)} &gt; 모델 주효과 ${t.eta2_model} <span class="badge th">논문 기록값 · 표 3-2</span></div>
    <table class="t" style="margin-top:10px"><tr><th>분석</th><th>결과</th></tr>
    <tr><td>레퍼런스 패널 신뢰도 ICC(2,1) / ICC(2,k)</td><td>${t.icc_single} / ${t.icc_k}</td></tr>
    <tr><td>계열 편향 (관대함 통제 후 잔차)</td><td>${t.family_bias_residual}</td></tr>
    <tr><td>사후 신호 예측력 R² (레퍼런스-프리 3신호, LOOCV)</td><td>${t.r2_ref_free.toFixed(3)} (${t.r2_ref_free_loocv.toFixed(3)})</td></tr></table>
    <div class="small">→ 그래서 이 연구는 ‘더 좋은 모델’을 고르는 대신, 레퍼런스 없이 계측 가능한 사후 신호로 <b>채택 결정</b>을 통제한다 (참조 2).</div>`);
}

// ═════════════════════ 탭 2: 통제 콘솔 ═════════════════════
const PCOL = { accept: "--s1", retry: "--s2", ensemble: "--s3", escalate: "--s4" };
const CCOL = { B1: "--s2", B2: "--s3", T: "--s1" };
let t2timer = null, t2pool = "rq5", T2DOCS = [];
async function initT2() {
  THESIS = THESIS || (await api("/api/thesis"));
  const upd = () => { $("#t2-ms-o").textContent = (+$("#t2-ms").value).toFixed(2); $("#t2-mv-o").textContent = (+$("#t2-mv").value).toFixed(2); clearTimeout(t2timer); t2timer = setTimeout(loadReplay, 150); };
  $("#t2-ms").addEventListener("input", upd); $("#t2-mv").addEventListener("input", upd);
  $("#t2-model").addEventListener("change", () => { loadReplay(); loadGrid(); if (t2pool === "rq2") loadTrace(); });
  $("#t2-lam").addEventListener("change", loadGrid);
  $("#t2-reset").addEventListener("click", () => { $("#t2-ms").value = 0.8; $("#t2-mv").value = 1.2; upd(); });
  $$("#t2-pool button").forEach((b) => b.addEventListener("click", () => { t2pool = b.dataset.pool; $$("#t2-pool button").forEach((x) => x.classList.toggle("on", x === b)); fillTraceDocs(); }));
  $("#t2-tdoc").addEventListener("change", loadTrace); $("#t2-tk").addEventListener("change", loadTrace);
  T2DOCS = await api("/api/docs");
  upd(); loadGrid(); fillTraceDocs();
}

async function fillTraceDocs() {
  const sel = $("#t2-tdoc");
  $("#t2-tk").style.display = t2pool === "rq2" ? "" : "none";
  if (t2pool === "run") {
    const prev = sel.value;
    const runs = await api("/api/trace/runs").catch(() => []);
    if (!runs.length) {
      sel.innerHTML = `<option value="">탭 1 LIVE 실행 기록 없음</option>`;
      $("#t2-trace").innerHTML = `<div class="small" style="padding:20px 4px">탭 1 에서 LIVE 생성으로 실행해 확정 단계까지 마치면, 그 실행의 결정 궤적이 여기에 RQ2·RQ5 풀과 같은 형식으로 표시된다.</div>`;
      return;
    }
    const dn = (d) => String(d).startsWith("upload:") ? "✚ " + String(d).slice(7) : String(d);
    sel.innerHTML = runs.map((r) => `<option value="${esc(r.run_id)}">${esc(r.saved_at || r.run_id)} · ${esc(dn(r.doc))} · ${esc(PATH_KO[r.path] || r.path)}</option>`).join("");
    if (prev && runs.some((r) => r.run_id === prev)) sel.value = prev;
    return loadTrace();
  }
  if (t2pool === "rq5") {
    sel.innerHTML = ["Smart-Farm-moxer", "HomeBlaze", "Plant-Disease-Detection"].map((p) => `<option>${p}</option>`).join("");
  } else {
    sel.innerHTML = T2DOCS.map((d) => `<option value="${esc(d.doc)}">${esc(d.doc)} — 회전1: ${PATH_KO[d.paths[0]] || "?"}</option>`).join("");
  }
  loadTrace();
}

let T2SEQ = 0;
async function loadReplay() {
  const m = $("#t2-model").value, ms = +$("#t2-ms").value, mv = +$("#t2-mv").value;
  const seq = ++T2SEQ;
  const r = await api(`/api/replay?model=${m}&ms=${ms}&mv=${mv}`);
  if (seq !== T2SEQ) return;      // 슬라이더를 빠르게 움직일 때 늦게 도착한 이전 응답은 버린다
  const atStar = m === "qwen" && Math.abs(ms - 0.8) < 1e-9 && Math.abs(mv - 1.2) < 1e-9;
  $("#t2-tau").innerHTML = `<table class="t"><tr><th>임계값</th><th>값</th></tr>
    <tr><td>τ_Q (하위 20% 분위)</td><td>${f(r.tau.tau_Q)}</td></tr><tr><td>τ_S</td><td>${f(r.tau.tau_S)}</td></tr>
    <tr><td>τ_C (하위 20% 분위)</td><td>${f(r.tau.tau_C)}</td></tr><tr><td>τ_V (CV 중앙값×1.5)</td><td>${f(r.tau.tau_V)}</td></tr></table>
    <div class="small">${atStar ? '<span class="badge ok">논문 τ* 작동점</span>' : "슬라이더는 실험 재생 엔진(replay_rq2.run_replay)을 다시 실행합니다"}</div>
    ${r.tau.tau_S > 1 ? `<div class="small ng">τ_S ${f(r.tau.tau_S)} > 1 — S 는 0~1 이므로 어떤 후보도 S 관문을 통과하지 못한다(Accept 0%). 모든 입력이 재시도로 가고, 재시도 분기는 Acc 를 다시 적용하지 않아 Q 최대 후보를 채택한다(제5장 제9절 2항·제7장 제3절 일곱째).</div>` : ""}`;
  // 경로 분포
  const P = r.paths, n = r.n;
  const segs = [["accept", P.accept], ["retry", P.retry], ["ensemble", P.ensemble], ["escalate", P.escalate]];
  const W = 640, s = svg("svg", { viewBox: `0 0 ${W} 74`, width: "100%", role: "img", "aria-label": "경로 분포" });
  let x0 = 0;
  segs.forEach(([k, v]) => {
    const w = (v / n) * W;
    if (w > 0) s.append(svg("rect", { x: x0 + 1, y: 4, width: Math.max(1, w - 2), height: 34, rx: 4, fill: css(PCOL[k]), "data-tip": `${PATH_KO[k]}: ${v}회 (${(100 * v / n).toFixed(1)}%)` }));
    x0 += w;
  });
  $("#t2-paths").replaceChildren(s);
  $("#t2-paths").insertAdjacentHTML("beforeend", `<div class="legend">${segs.map(([k, v]) => `<span><i style="background:var(${PCOL[k]})"></i>${PATH_KO[k]} <b>${(100 * v / n).toFixed(100 * v / n < 1 ? 2 : 1)}%</b> (${v})</span>`).join("")}</div>
    <div class="small">Retry ${P.retry} = 1회 ${P.retry1} + 2회 ${P.retry2} · Escalate ${P.escalate} 중 hard 위반 즉시 위임 ${P.escalate_hard} · 총 생성 호출 ${r.total_calls}회</div>`);
  // 구성 비교
  const C = r.configs, th = THESIS.table_4_6;
  const row = (k, lab, fmt, thv) => `<tr><td>${lab}</td>${["B1", "B2", "T"].map((c) => `<td>${fmt(C[c][k])}${atStar && thv && Math.abs(+fmt(C[c][k]) - thv[c]) > 1e-9 ? ' <span class="ng">≠</span>' : ""}</td>`).join("")}</tr>`;
  $("#t2-table").innerHTML = `<table class="t"><tr><th>지표</th>${["B1", "B2", "T"].map((c) => `<th><i style="display:inline-block;width:10px;height:10px;border-radius:2px;background:var(${CCOL[c]});margin-right:4px"></i>${c}</th>`).join("")}</tr>
    ${row("mean_q", "평균 Overall (문서 중앙값)", (v) => v.toFixed(4), th.mean_q)}
    ${row("cv_pct", "CV % (문서 중앙값)", (v) => v.toFixed(2), th.cv_pct)}
    ${row("q_min", "q_min (문서 중앙값)", (v) => v.toFixed(4), th.q_min)}
    ${row("q10", "q₀.₁₀ (풀 분포)", (v) => v.toFixed(3), th.q10)}
    ${row("calls", "평균 생성 호출", (v) => v.toFixed(2), th.calls)}</table>
    <div class="small">${atStar ? '<span class="badge ok">논문 표 4-3과 일치</span> ' : ""}T 호출 = B2(상시 앙상블, 입력당 3회)의 ${Math.round(100 * +C.T.calls.toFixed(2) / 3)}% (${C.T.calls.toFixed(2)}/3.00회) · 절감 ${(100 * (3 - +C.T.calls.toFixed(2)) / 3).toFixed(1)}% · 비열등성(CV_T ≤ 1.1·CV_B2): ${C.T.cv_pct <= 1.1 * C.B2.cv_pct ? '<span class="ok">충족</span>' : '<span class="ng">미충족</span>'}</div>`;
  renderStrip(r);
  markPlane(ms, mv);
}

function renderStrip(r) {
  const W = 1400, H = 150, L = 50, R = 16;
  const rows = ["B1", "B2", "T"];
  const all = r.per_doc.flatMap((d) => rows.map((c) => d[c]));
  const hi = Math.max(...all) * 1.05;
  const x = (v) => L + (v / hi) * (W - L - R);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "문서별 CV 분포" });
  for (let v = 0; v <= hi; v += 5) { s.append(svg("line", { x1: x(v), x2: x(v), y1: 8, y2: H - 22, class: "gd" })); s.append(svg("text", { x: x(v), y: H - 6, "text-anchor": "middle" }, v + "%")); }
  rows.forEach((c, i) => {
    const y = 26 + i * 38;
    s.append(svg("text", { x: L - 8, y: y + 4, "text-anchor": "end", class: "lbl" }, c));
    r.per_doc.forEach((d, j) => s.append(svg("circle", { cx: x(d[c]), cy: y + ((j % 5) - 2) * 3, r: 4, fill: css(CCOL[c]), opacity: 0.55, "data-tip": `${c} · ${d.doc_id}\nCV ${d[c].toFixed(2)}%` })));
    const med = r.configs[c].cv_pct;
    s.append(svg("line", { x1: x(med), x2: x(med), y1: y - 13, y2: y + 13, stroke: css("--text"), "stroke-width": 2 }));
    s.append(svg("text", { x: x(med) + 6, y: y - 8, class: "lbl" }, med.toFixed(2) + "%"));
  });
  $("#t2-strip").replaceChildren(s);
}

let GRID = null;
async function loadGrid() {
  GRID = await api(`/api/grid?model=${$("#t2-model").value}&lam=${$("#t2-lam").value}`);
  drawPlane(); markPlane(+$("#t2-ms").value, +$("#t2-mv").value);
}
function drawPlane() {
  const g = GRID, W = 520, H = 360, L = 60, R = 20, T = 18, B = 46;
  const pts = g.points;
  const xs = [...pts.map((p) => p.cost), g.refs.B1.cost, g.refs.B2.cost], ys = [...pts.map((p) => p.loss), g.refs.B1.loss, 0];
  const x0 = 0.8, x1 = 3.1, y0 = -0.002, y1 = Math.ceil(Math.max(...ys) * 1.1 * 100) / 100;
  const x = (v) => L + ((v - x0) / (x1 - x0)) * (W - L - R), y = (v) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "비용–품질손실 평면", id: "t2-svgplane" });
  for (const v of [1, 1.5, 2, 2.5, 3]) { s.append(svg("line", { x1: x(v), x2: x(v), y1: T, y2: H - B, class: "gd" })); s.append(svg("text", { x: x(v), y: H - B + 16, "text-anchor": "middle" }, v.toFixed(1))); }
  for (let i = 0; i <= 4; i++) { const v = (y1 * i) / 4; s.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "gd" })); s.append(svg("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" }, v.toFixed(3))); }
  s.append(svg("text", { x: (L + W - R) / 2, y: H - 8, "text-anchor": "middle" }, "평균 생성 호출 수 (비용)"));
  s.append(svg("text", { x: 14, y: (T + H - B) / 2, transform: `rotate(-90 14 ${(T + H - B) / 2})`, "text-anchor": "middle" }, "품질 손실"));
  for (const [k, v] of Object.entries(g.refs)) {
    s.append(svg("rect", { x: x(v.cost) - 6, y: y(v.loss) - 6, width: 12, height: 12, rx: 2, fill: css(CCOL[k]), "data-tip": `${k}: 호출 ${v.cost.toFixed(2)} · 손실 ${v.loss.toFixed(4)}` }));
    s.append(svg("text", { x: x(v.cost) + 10, y: y(v.loss) + 4, class: "lbl" }, k));
  }
  pts.forEach((p) => {
    const best = p.mult_S === g.argmin.mult_S && p.mult_V === g.argmin.mult_V;
    const lab = `S${p.mult_S === 1 ? "0" : p.mult_S < 1 ? "−" : "+"} V${p.mult_V === 1 ? "0" : p.mult_V < 1 ? "−" : "+"}`;
    s.append(svg("circle", { cx: x(p.cost), cy: y(p.loss), r: best ? 8 : 6, fill: css("--s1"), stroke: css("--surface"), "stroke-width": 2,
      "data-tip": `τ_S ×${p.mult_S} · τ_V ×${p.mult_V}\n호출 ${p.cost.toFixed(3)} · 손실 ${p.loss.toFixed(4)}\nJ = ${p.J.toFixed(3)} · CV_T ${p.cv_T.toFixed(2)}%${best ? "\n← 목적함수 J 최소 (τ*)" : ""}` }));
    if (best) s.append(svg("text", { x: x(p.cost) + 11, y: y(p.loss) - 9, class: "lbl" }, "τ*"));
  });
  s.append(svg("circle", { id: "t2-cur", r: 13, fill: "none", stroke: css("--text"), "stroke-width": 2, cx: -50, cy: -50 }));
  $("#t2-plane").replaceChildren(s);
  $("#t2-planenote").innerHTML = `J = 비용 + λ·손실 (λ=${g.lambda}) 최소점: τ_S ×${g.argmin.mult_S}, τ_V ×${g.argmin.mult_V} ${g.argmin.mult_S === 0.8 && g.argmin.mult_V === 1.2 ? '<span class="badge ok">논문 τ*와 동일</span>' : ""}
    · 9격자 전체에서 구성 순위(CV: ${g.rank.cv.join(" &lt; ")}, q_min: ${g.rank.q_min.join(" &gt; ")}) ${g.rank_stable ? '<span class="badge ok">불변 (ρ=1.00)</span>' : '<span class="badge warn">변동</span>'}
    <br>손실 = ${esc(g.loss_def)} <span class="badge">데모 계산 정의</span> · 원은 현재 슬라이더 위치`;
}
function markPlane(ms, mv) {
  if (!GRID) return;
  const p = GRID.points.find((q) => Math.abs(q.mult_S - ms) < 1e-9 && Math.abs(q.mult_V - mv) < 1e-9);
  const c = $("#t2-cur"); if (!c) return;
  if (!p) { c.setAttribute("cx", -50); return; }
  const dot = [...$("#t2-svgplane").querySelectorAll("circle")].find((d) => (d.getAttribute("data-tip") || "").startsWith(`τ_S ×${p.mult_S} · τ_V ×${p.mult_V}`));
  if (dot) { c.setAttribute("cx", dot.getAttribute("cx")); c.setAttribute("cy", dot.getAttribute("cy")); }
}

async function loadTrace() {
  const doc = $("#t2-tdoc").value;
  if (t2pool === "run" && !doc) return;
  const q = t2pool === "run" ? `pool=run&doc=${encodeURIComponent(doc)}` : t2pool === "rq5" ? `pool=rq5&doc=${encodeURIComponent(doc)}` :
    `pool=rq2&doc=${encodeURIComponent(doc)}&k=${$("#t2-tk").value}&model=${$("#t2-model").value}&ms=${$("#t2-ms").value}&mv=${$("#t2-mv").value}`;
  const t = await api("/api/trace?" + q);
  const used = new Set(t.order.slice(0, t.n_cands).map((c) => c.id));
  const ck = (ok) => ok ? '<span class="ok">✓</span>' : '<span class="ng">✗</span>';
  const tau = t.tau;
  const rowsHtml = (list, label) => list.map((c, i) => {
    const examined = used.has(c.id) || label === "앙상블";
    const chosen = c.id === t.result.chosen && (label !== "앙상블" || t.result.path === "ensemble");
    const acc = !c.hard && c.Q >= tau.tau_Q && c.S >= tau.tau_S && c.C >= tau.tau_C;
    const role = label === "앙상블" ? "앙상블 구성원" : (i === 0 ? "D₁" : t.pool === "run" && c.family !== t.model ? "앙상블 구성원" : examined ? `재시도 ${i}` : "미생성 (호출 안 함)");
    return `<tr class="${chosen ? "chosen" : examined ? "rej" : ""}" style="${examined ? "" : "opacity:.4"}"><td>${esc(c.id)}</td><td class="l">${role}</td>
      <td>${f(c.Q)} ${ck(c.Q >= tau.tau_Q)}</td><td>${f(c.S, 3)} ${ck(c.S >= tau.tau_S)}</td><td>${f(c.C)} ${ck(c.C >= tau.tau_C)}${c.n_applicable ? `<span class="small" style="display:inline"> (${c.n_applicable - (c.violated ? c.violated.split(";").length : 0)}/${c.n_applicable}${c.violated ? " · " + esc(c.violated) : ""})</span>` : ""}</td>
      <td>${c.hard ? '<span class="ng">위반</span>' : "–"}</td><td>${f(c.P, 4)}</td><td>${acc ? "1" : "0"}</td>
      <td>${c.q !== null && c.q !== undefined ? f(c.q) : "—"}</td><td class="l">${chosen ? "<b>채택</b>" : examined ? "기각" : ""}</td></tr>`;
  }).join("");
  const head = `<tr><th>후보</th><th class="l">역할</th><th>Q</th><th>S</th><th>C</th><th>hard</th><th>P</th><th>Acc(D)</th><th data-tip="레퍼런스 합의 점수 q — 운영 중에는 알 수 없고 성과 측정에만 쓴다">q (사후)</th><th class="l">결과</th></tr>`;
  const ens = t.members ? `<tr><td colspan="10" class="l small" style="padding-top:10px">이질 계열 앙상블 구성원 (회전 ${t.k}의 반복)</td></tr>${rowsHtml(t.members, "앙상블")}` : "";
  const check = t.engine_check ? `<span class="badge ${t.engine_check.match ? "ok" : "warn"}">원 엔진 replay_T 결과와 ${t.engine_check.match ? "일치" : "불일치"}</span>` : "";
  const note = t.pool === "run" ? `탭 1 LIVE 실행 ${esc(t.run_id)} · ${esc(String(t.doc).replace(/^upload:/, "✚ "))} · M_default ${esc(MODEL_KO[t.model] || t.model)} · τ: Q ${f(tau.tau_Q)}, S ${f(tau.tau_S, 3)}, C ${f(tau.tau_C)}, V ${f(tau.tau_V, 3)} (실험 분포에서 정한 작동점 그대로) · 검토 ${esc(t.review || "–")} · 최종 ${esc(t.final || "–")}<br>
    <b>운영 조건:</b> 레퍼런스 ADR 이 없으므로 사후 q 는 없다(—). 판단은 위 RQ2·RQ5 풀과 같은 규칙(control.run)이 레퍼런스-프리 신호와 τ* 만으로 내린 것이다. <span class="badge">데모 실측</span>` : t.pool === "rq5" ? `RQ5 생성 풀(사례 프로젝트 × 5회) · 부록 7: 임계값 재산출 τ_Q ${f(tau.tau_Q)}, τ_S ${f(tau.tau_S)}, τ_C ${f(tau.tau_C)}, τ_V ${f(tau.tau_V)} · D₁ = 반복 1 고정${doc === "Smart-Farm-moxer" ? "<br><b>관찰:</b> D₁(C=1.0)은 Q 미달로 기각되고, 재시도 분기는 P 최대 후보(C=0.8)를 채택한다 — 재시도 이후 선택에는 C 관문이 다시 적용되지 않는 비대칭(제3장 제4절 3항 가목, 제5장 제9절 2항)." : ""}` :
    `RQ2 생성 풀 · τ: Q ${f(tau.tau_Q)}, S ${f(tau.tau_S, 3)}, C ${f(tau.tau_C)}, V ${f(tau.tau_V, 3)}`;
  $("#t2-trace").innerHTML = `<div class="small">${note}</div>
    <table class="t" style="margin-top:8px">${head}${rowsHtml(t.order, "")}${ens}</table>
    <ol class="declog">${t.steps.map((s) => `<li>${esc(s.msg)}</li>`).join("")}</ol>
    <div class="final"><span class="path ${t.result.path}">${PATH_KO[t.result.path]}</span> 채택 ${esc(t.result.chosen)} · 생성 호출 ${t.result.calls}회 ${t.result.q !== undefined ? `· 채택 q ${f(t.result.q)}` : ""} ${check}</div>`;
}

// ═════════════════════ 탭 3: 정적 분석 정렬 ═════════════════════
async function initT3() {
  THESIS = THESIS || (await api("/api/thesis"));
  const [o, dg] = await Promise.all([api("/api/alignment"), api("/api/diagnostics")]);
  const c = o.counts;
  $("#t3-tiles").innerHTML = [["DM 직접 대응", c.DM, "DM"], ["IM 간접 대응", c.IM, "IM"], ["AO ADR 전용", c.AO, "AO"], ["SO Sonar 전용", c.SO, "SO"],
    ["ADR 정밀도", o.precision.toFixed(1) + "%", ""], ["아키텍처 수준 격차", o.gap.toFixed(1) + "%", ""]]
    .map(([k, v, cat]) => `<div class="tile"><div class="k">${cat ? `<span class="cat ${cat}">${cat}</span> ` : ""}${k.replace(/^(DM|IM|AO|SO) /, "")}</div><div class="v">${v}</div></div>`).join("");
  const W = 940, rowH = 30, L = 230;
  const s = svg("svg", { viewBox: `0 0 ${W} ${o.projects.length * rowH + 30}`, width: "100%", role: "img", "aria-label": "프로젝트별 4분류 구성" });
  o.projects.forEach((p, i) => {
    const y = 8 + i * rowH, unit = (W - L - 360) / 5;
    s.append(svg("text", { x: L - 8, y: y + 15, "text-anchor": "end", class: "lbl" }, p.project.length > 26 ? p.project.slice(0, 25) + "…" : p.project));
    let x0 = L;
    [["IM", p.IM, "--s1"], ["AO", p.AO, "--s2"]].forEach(([k, v, col]) => {
      if (v) s.append(svg("rect", { x: x0 + 1, y, width: v * unit - 2, height: 20, rx: 4, fill: css(col), "data-tip": `${p.project} · ${k} ${v}건` }));
      x0 += v * unit;
    });
    s.append(svg("text", { x: L + 5 * unit + 8, y: y + 15, "data-tip": `${p.project}\n코드 ${p.kloc} KLOC · 이슈 ${p.issues}건 (${p.per_kloc}/KLOC)\nBLOCKER+CRITICAL ${p.bc}건 (${Number(p.bc_per_kloc).toFixed(2)}/KLOC)${p.bc === 0 ? "\n상위 심각도 이슈가 없어 B+C 밀도가 0 — 규모가 0인 것이 아님" : ""}` },
      `${p.lang} · ${Number(p.kloc).toFixed(1)} KLOC · B+C ${p.bc}건 (${Number(p.bc_per_kloc).toFixed(2)}/KLOC)`));
  });
  $("#t3-projects").replaceChildren(s);
  $("#t3-projects").insertAdjacentHTML("beforeend", `<div class="legend"><span><i style="background:var(--s1)"></i>IM</span><span><i style="background:var(--s2)"></i>AO</span><span>DM 0건 (전 프로젝트)</span><span>괄호 = BLOCKER+CRITICAL 밀도</span></div>
    <h3 class="mt">ADR 항목 <small>클릭하면 사슬 뷰</small></h3>
    ${o.projects.map((p) => `<div class="small" style="margin-top:6px">${esc(p.project)}</div><div class="items">${p.items.map((it) => `<button data-no="${it.no}" class="${it.final === "IM" ? "im" : ""}" data-tip="${esc(it.title)} · ${it.final}">${esc(it.adr)}</button>`).join("")}</div>`).join("")}
    <div class="small">커버리지(B+C 기준) ${o.coverage["B+C"]}% · 전체 이슈 기준 ${o.coverage["전체"]}% <span class="badge th">표 5-7·5-8</span></div>`);
  $$("#t3-projects .items button").forEach((b) => b.addEventListener("click", () => { $$("#t3-projects .items button").forEach((x) => x.classList.toggle("on", x === b)); loadChain(+b.dataset.no); }));
  renderDiag(dg);
  loadChain(7);
}

async function loadChain(no) {
  const ch = await api("/api/chain?no=" + no);
  const it = ch.item;
  const rules = ch.rules.length ? ch.rules.map((r) => `<div style="margin-bottom:8px">후보${r.rank} <b>${esc(r.rule)}</b> — ${r.count ?? 0}건 ${Object.entries(r.severity || {}).map(([k, v]) => `${k} ${v}`).join(", ")}
      ${r.message ? `<div class="snip">${esc(r.message)}</div>` : ""}${r.top_files ? `<div class="small">상위 파일: ${Object.keys(r.top_files).slice(0, 3).map(esc).join(", ")}</div>` : ""}</div>`).join("") : '<div class="muted">대응하는 정적 분석 규칙 후보 없음</div>';
  const comp = ch.component ? `<div class="node"><b>컴포넌트 중첩 (표 5-10)</b><div>A(D) ${ch.component.A}개 · B(P) ${ch.component.B}개 · 교집합 ${ch.component.inter}개 · Jaccard ${ch.component.jaccard.toFixed(3)} ${ch.component.inter > 0 ? '<span class="badge ok">중첩 성립</span>' : '<span class="badge">중첩 없음</span>'}</div></div>` : "";
  $("#t3-chain").innerHTML = `<div class="chain">
    <div class="node"><span class="cat ${it.final}">${it.final}</span> <b>${esc(it.project)} ${esc(it.adr)}</b> — ${esc(it.title)}<div class="snip">${esc((it.decision || "").replace(/<br>/g, "\n").replace(/\*\*/g, "").slice(0, 400))}</div></div>
    <div class="arrow">↓ 후보 규칙 (매핑 워크시트)</div>
    <div class="node">${rules}</div>
    ${comp ? '<div class="arrow">↓ 모듈 디렉터리 단위 추적</div>' + comp : ""}
    <div class="node"><b>최종 판정: <span class="cat ${it.final}">${it.final}</span></b> <span class="small" style="display:inline">LLM 초안 ${esc(it.llm_label)} → 연구자 검증</span><div class="small">${esc(it.comment)}</div></div></div>`;
}

function renderLoop(cl) {
  const iv = cl.rows.filter((r) => r["구분"] === "개입");
  const rows = iv.map((r) => `<tr class="${r["판정"] === "해소" ? "" : "hl"}"><td class="pj" data-p="${esc(r["프로젝트"])}" style="cursor:pointer;text-decoration:underline dotted">${esc(r["프로젝트"])}</td><td class="l">${esc(r["파일"].split("/").slice(-1)[0])}:${esc(r["라인"])}</td>
    <td>${r["복잡도_before"] ? parseInt(r["복잡도_before"]) : "—"}${r["복잡도_after"] ? " → " + parseInt(r["복잡도_after"]) : ""}</td><td>${esc(r["before"])} → ${esc(r["after"])}</td>
    <td style="white-space:nowrap">${r["판정"] === "해소" ? '<span class="ok">해소</span>' : '<span class="ng">' + esc(r["판정"]) + "</span>"}</td><td>${esc(r["커밋해시"])}</td>
    <td class="l small" style="margin:0" data-tip="${esc(r["ADR_근거문장"])}">${esc((r["ADR_근거문장"] || "").slice(0, 46))}${(r["ADR_근거문장"] || "").length > 46 ? "…" : ""}</td></tr>`).join("");
  const s = cl.summary;
  const W = 420, H = 150, L = 170;
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "대상 컴포넌트 Issues/KLOC 전후" });
  const mx = Math.max(...cl.components.map((c) => c.before)) * 1.1;
  cl.components.forEach((c, i) => {
    const y = 14 + i * 44, sc = (v) => (v / mx) * (W - L - 50);
    g.append(svg("text", { x: L - 8, y: y + 14, "text-anchor": "end", class: "lbl" }, c.project.length > 22 ? c.project.slice(0, 21) + "…" : c.project));
    g.append(svg("rect", { x: L, y, width: sc(c.before), height: 12, rx: 3, fill: css("--s2"), "data-tip": `전 ${c.before} /KLOC · QG ${c.qg_before}` }));
    g.append(svg("rect", { x: L, y: y + 15, width: sc(c.after), height: 12, rx: 3, fill: css("--s1"), "data-tip": `후 ${c.after} /KLOC · QG ${c.qg_after}` }));
    g.append(svg("text", { x: L + sc(c.before) + 5, y: y + 10 }, c.before.toFixed(2)));
    g.append(svg("text", { x: L + sc(c.after) + 5, y: y + 25 }, c.after.toFixed(2)));
  });
  const A = Object.fromEntries((cl.arms || []).map((x) => [x.arm, x]));
  const byP = {}; cl.rows.forEach((r) => { const k = r["프로젝트"]; byP[k] = byP[k] || { j: 0, i: 0 }; byP[k].j++; if (r["구분"] === "개입") byP[k].i++; });
  const pj = Object.entries(byP).map(([k, v]) => `${esc(k)} ${v.j}${v.i !== v.j ? `→${v.i}` : ""}`).join(" · ");
  $("#t4-loop").innerHTML = `<div class="h78">
    <div class="h7">
      <div class="hh"><b>H8 · 처방 판정</b> <span class="small" style="display:inline">정렬된 BLOCKER·CRITICAL 이슈 <b>${s.judged}건 전수</b> · ADR 텍스트만으로 블라인드 판정 P0~P3 · 세 구성 × ${s.judged}쌍 (표 5-18)</span></div>
      <div class="tiles" style="grid-template-columns:repeat(4,1fr)">
        <div class="tile"><div class="k">판정 대상</div><div class="v">${s.judged}</div><span class="small" style="margin:0">${pj}</span></div>
        <div class="tile"><div class="k">T 오도 처방 (P3)</div><div class="v">${A.T ? A.T.P3 : "–"}</div><span class="small" style="margin:0">통제 적용 구성 · T안 ${esc(Object.values(cl.t_arm || {}).join("·"))}</span></div>
        <div class="tile"><div class="k">B1 오도 처방 (P3)</div><div class="v">${A["B1-하단"] && A["B1-전형"] ? A["B1-하단"].P3 + A["B1-전형"].P3 : "–"}</div><span class="small" style="margin:0">하단 ${A["B1-하단"] ? A["B1-하단"].P3 : "–"} + 전형 ${A["B1-전형"] ? A["B1-전형"].P3 : "–"} (무통제 비교 표본)</span></div>
        <div class="tile"><div class="k">T 처방성·정합성 (P1·P2)</div><div class="v">${A.T ? `${A.T.P1}·${A.T.P2}` : "–"}</div><span class="small" style="margin:0">/${s.judged} · 하단 ${A["B1-하단"] ? `${A["B1-하단"].P1}·${A["B1-하단"].P2}` : "–"} · 전형 ${A["B1-전형"] ? `${A["B1-전형"].P1}·${A["B1-전형"].P2}` : "–"}</span></div>
      </div>
    </div>
    <div class="h7">
      <div class="hh"><b>H7 · 코드 개입</b> <span class="small" style="display:inline">사전 등록 <b>${s.intervened}건</b> 에 ADR 근거 최소 수정 → SonarCloud 재분석 (표 5-16·5-17)</span></div>
      <div class="tiles" style="grid-template-columns:repeat(4,1fr)">
        <div class="tile"><div class="k">개입 대상</div><div class="v">${s.intervened}</div><span class="small" style="margin:0">프로젝트당 4건 · HomeBlaze 24→11→4: (ㄱ) 교차 컴포넌트 A(D)∩B(P) → (ㄴ) 인지 복잡도 상위 4</span></div>
        <div class="tile"><div class="k">해소</div><div class="v">${s.resolved}/${s.intervened}</div></div>
        <div class="tile"><div class="k">해소율</div><div class="v">${(100 * s.resolved / s.intervened).toFixed(1)}%</div></div>
        <div class="tile"><div class="k">신규 B+C 유입</div><div class="v">${cl.new_issues.reduce((a, r) => a + r.new_BC_total, 0)}</div><span class="small" style="margin:0">변경 파일 안·밖</span></div>
      </div>
    </div></div>
    <div class="small">판정 대상(H8)과 개입 대상(H7)은 분리된 검증이다 — 처방 판정은 정렬 이슈 전수에, 코드 개입은 비용·한 프로젝트의 지배·신규 유입 위험 분리를 위해 사전 등록 규칙으로 고른 ${s.intervened}건에 적용했다. 제외 ${s.not_intervened}건은 판정 대상으로 유지하고 표 5-16에 미개입으로 기록.</div>
    <details class="loopdet"><summary>개입 ${s.intervened}건 상세 · 대상 컴포넌트 Issues/KLOC (표 5-16·5-17) — 프로젝트 이름을 누르면 아래에서 그 프로젝트를 고른다</summary>
    <div class="grid2 r12"><div><table class="t"><tr><th>프로젝트</th><th class="l">대상</th><th>인지 복잡도</th><th>이슈 전→후</th><th>판정</th><th>커밋</th><th class="l">ADR 근거 문장</th></tr>${rows}</table>
      <div class="small">미개입 ${s.not_intervened}건 = HomeBlaze 에서 사전 등록 규칙 (ㄱ)(ㄴ) 으로 제외 (판정 대상에는 포함) · 2026-07 스냅숏 기준 <span class="badge th">표 5-16과 일치</span></div></div>
      <div><h3>대상 컴포넌트 Issues/KLOC <small>표 5-17</small></h3><div id="t4-comp"></div>
      <div class="legend"><span><i style="background:var(--s2)"></i>개입 전</span><span><i style="background:var(--s1)"></i>개입 후</span></div>
      <div class="small">Quality Gate: ${cl.components.map((c) => `${esc(c.project)} ${c.qg_before}→${c.qg_after}`).join(" · ")} — 게이트는 컴포넌트 밖 지표에도 좌우된다.</div></div></div></details>`;
  $("#t4-comp").append(g);
  $$("#t4-loop td.pj").forEach((td) => td.addEventListener("click", () => {
    const sel = $("#t4-proj"); if (!sel || ![...sel.options].some((o) => o.value === td.dataset.p)) return;
    sel.value = td.dataset.p; sel.dispatchEvent(new Event("change")); $("#t4-proj").scrollIntoView({ behavior: "smooth", block: "center" });
  }));
}

function renderLinkage(lk) {
  const ST = ["G1", "G2", "G3", "G4", "G5", "G6", "G7"];
  const NM = { G1: "GitHub 수집", G2: "ADR 생성", G3: "신호·분기", G4: "의미 검증", G5: "정렬·처방 판정", G6: "코드 개선", G7: "SonarCloud" };
  const cell = (k, c) => {
    const body = k === "G3" && c.path ? `<span class="path ${c.path}">${esc(PATH_KO[c.path] || c.path)}</span>${c.norecord ? '<span class="muted" title="기록 재생 한계">*</span>' : ""}` : esc(c.txt);
    return `<td class="${c.st}" data-tip="${esc(NM[k] + (k === "G3" ? " · 채택 " + c.txt : "") + "\n" + (c.tip || ""))}"><span class="cell ${c.st}"><i class="dot"></i>${body}</span></td>`;
  };
  const rows = lk.rows.map((r) => `<tr class="row ${r.rq5 ? "rq5" : ""} ${r.new ? "newrow" : ""}" data-p="${esc(r.project)}">
    <td class="pj">${esc(r.project)}${r.new ? `<span class="tarm">신규 · 데모 실측 · ${esc(r.source || "")}</span>` : r.rq5 ? `<span class="tarm">RQ5 사례 · T안 ${esc(r.t_item)}</span>` : `<span class="tarm">${esc(r.lang || "")} · ${r.kloc !== undefined && r.kloc !== null ? Number(r.kloc).toFixed(1) + " KLOC" : ""}</span>`}</td>
    ${ST.map((k) => cell(k, r.stages[k])).join("")}<td class="end">${esc(r.end)}</td></tr>`).join("");
  const smp = lk.rows.filter((r) => !r.new);
  const n5 = smp.filter((r) => r.rq5).length, nAO = smp.filter((r) => r.end_reason === "no_im").length, nBC = smp.filter((r) => r.end_reason === "no_bc").length;
  const nNew = lk.rows.length - smp.length;
  $("#t4-link").innerHTML = `<div style="overflow-x:auto"><table class="linkt"><tr><th>프로젝트</th>${ST.map((k) => `<th>${k} ${NM[k]}</th>`).join("")}<th>도달</th></tr>${rows}</table></div>
    <div class="legend" style="margin-top:8px"><span><i style="background:var(--good)"></i>수행</span><span><i style="background:var(--crit)"></i>여기서 종료</span><span><i style="background:var(--grid)"></i>해당 없음</span></div>
    <div class="small">ADR → 정적 분석 대응(G5)까지는 10개 모두 이어진다. 그중 사전 등록 기준(IM 항목 ∩ BLOCKER·CRITICAL 이슈)을 충족한 ${n5}개만 코드 개선(G6)·재분석(G7)으로 간다 — AO만 ${nAO}개, IM 규칙에 B·C 없음 ${nBC}개.<br>
    RQ5 사례의 대상 이슈는 RQ3 ADR 의 정렬 결과(IM 규칙)로 사전 등록했고, 처방 근거는 RQ5 생성 ADR(G2)의 T안 항목이다.
    * RQ3 샘플은 ADR 이 1회 생성 기록이라, 기록 재생에서 Acc(D₁)=0 이면 재시도 후보가 없어 상향 위임으로 표시된다(LIVE 에서는 재시도를 생성).${nNew ? `<br>점선 행 ${nNew}개는 ‘새 저장소 등록’으로 추가한 프로젝트(데모 실측)로, 논문 수치에 포함되지 않는다. G2 ‘입력 ADR’ 은 합의된 ADR 파일을 입력한 경우(모드 B)로 G3 통제 분기를 거치지 않는다.` : ""}</div>`;
  $$("#t4-link tr.row").forEach((tr) => tr.addEventListener("click", () => {
    const sel = $("#t4-proj"); if (!sel) return;
    sel.value = tr.dataset.p; sel.dispatchEvent(new Event("change")); sel.scrollIntoView({ behavior: "smooth", block: "center" });
  }));
}

function renderDiag(d) {
  const L = d.limits;
  const cards = [
    ["구조 신호 S", "고유값 1개 (" + d.S_rq5_unique.join(", ") + ")", "RQ5 풀 15건 전부 0.5 — 생성 템플릿을 전제로 한 체크리스트라 README 기반 보고서에서는 변별하지 못한다. 신호 재정의가 이식의 실제 제약.", "제5장 제9절 2항"],
    ["의미 일관성 C", `분모 ${Math.min(...d.C_rq5_denominators)}~${Math.max(...d.C_rq5_denominators)}`, "문서마다 적용 규칙 수가 2~6개라 C는 거친 지표다. 관문으로는 쓰되 미세 순위에는 쓰지 않는다.", "제3장 제5절 · 부록 6"],
    ["신호 포화", `S ${d.saturation_pct.S}% · Q ${d.saturation_pct.Q}% · P ${d.saturation_pct.P}%`, `상한 1.0에 몰려 상위 구간 변별이 불가능하다(P와 q의 ρ = ${L.P_vs_q_spearman}). 신호는 선별기가 아니라 하한 관문·불안정 트리거다.`, "제6장 제1절"],
    ["ADR–정적 분석 정렬", `정밀도 ${d.alignment.precision.toFixed(1)}% · 격차 ${d.alignment.gap.toFixed(1)}%`, "DM 0건, 심각도 정렬 상관은 산출 불가. ADR과 정적 분석은 서로 다른 추상화 수준을 관찰하는 상보적 도구다.", "제5장 제6절 · 제6장 제3절"],
    ["LLM 자동 매핑", `κ = ${L.llm_mapping_kappa} (일치 ${L.llm_mapping_agreement_pct}%)`, "우연 수준이므로 매핑 자동화는 미달. 최종 라벨은 연구자 판정을 사용한다.", "제5장 제8절"],
    ["q 프록시 준거 타당도", `ρ = ${L.q_proxy_spearman} (기준 0.5 미달)`, `게이트 통과군 채택 가능 ${L.gate_adopt_pass_pct}% vs 미통과군 ${L.gate_adopt_fail_pct}% — 게이트는 최소 수준을 보증할 뿐 채택 가능성을 변별하지 못한다.`, "제4장 제3절"],
  ];
  $("#t3-diag").innerHTML = cards.map(([k, v, p, w]) => `<div class="dcard"><div class="small" style="margin:0">${k}</div><div class="v">${v}</div><p>${p}</p><div class="where">${w}</div></div>`).join("");
}

// ═════════════════════ 탭 4: GitHub 폐쇄 루프 ═════════════════════
const G_STAGES = ["GitHub 수집", "ADR 생성", "신호 계측·분기", "의미 검증", "정렬·처방 판정", "GitHub 코드 개선", "SonarCloud 확인"];
const T4 = { mode: "pool", run: null, es: null, cands: {}, order: [], cur: null, chosen: null, meta: null, tau: null,
  replaying: false, timer: null, ov: null, checks: {}, project: null, fix: "record", stage: 0, gate: null, live: {}, adrSrc: "gen" };
const SRC_KO = { live: "실시간 조회", cache: "캐시", snapshot: "수집본", snapshot_file: "2026-07 수집본", none: "조회 실패" };
const srcBadge = (s, at) => `<span class="srcb ${s}" data-tip="${esc(at ? "조회 시각 " + utc(at) : "")}">${SRC_KO[s] || esc(s)}</span>`;
const short = (x) => (x || "").slice(0, 7);
const utc = (d) => (d ? String(d).replace("T", " ").replace(/:\d\d(\+\d{4}|Z)$/, "").replace(/(\+\d{4}|Z)$/, "") + " UTC" : "–");
const yn = (v, ghost = false) => {
  if (v === undefined || v === null) return '<span class="yn na">·</span>';
  const cls = v === "예" ? "y" : v === "아니오" ? "n" : "na";
  return `<span class="yn ${cls}${ghost ? " ghost" : ""}">${v === "해당없음" ? "–" : esc(v)}</span>`;
};
const ROLE_COL = { prior: "--text-3", baseline: "--s2", intervention: "--s1", revert: "--s4" };
const ghLink = (p, sha, txt) => `<a class="mono" href="https://github.com/rgkim-hsu/${encodeURIComponent(p)}/commit/${esc(sha)}" target="_blank" rel="noopener">${esc(txt || short(sha))}</a>`;

async function initT4() {
  api("/api/closedloop").then(renderLoop).catch((e) => { $("#t4-loop").innerHTML = `<span class="ng">${esc(e.message)}</span>`; });
  api("/api/gh/linkage").then(renderLinkage).catch((e) => { $("#t4-link").innerHTML = `<span class="ng">${esc(e.message)}</span>`; });
  T4.ov = await api("/api/gh/overview");
  const opt = (p) => `<option value="${esc(p.project)}">${esc(p.project)} — ${p.rq5 ? `기록: ${PATH_KO[p.record_path]} · 채택 ${esc(p.record_chosen)}` : `IM ${p.IM}·AO ${p.AO} · ${p.end_reason === "ok" ? "대상 이슈 있음" : "G5에서 종료"}`}</option>`;
  $("#t4-proj").innerHTML = `<optgroup label="RQ5 사전 등록 사례 (G1~G7)">${T4.ov.projects.filter((p) => p.rq5).map(opt).join("")}</optgroup>
    <optgroup label="RQ3 샘플 (G1~G5)">${T4.ov.projects.filter((p) => !p.rq5).map(opt).join("")}</optgroup>`;
  $("#t4-proj").value = "Smart-Farm-moxer";
  $("#t4-proj").addEventListener("change", () => { renderCards(); setMode4(T4.mode); });
  $$("#t4-fix button").forEach((b) => b.addEventListener("click", () => { T4.fix = b.dataset.fix; setMode4(T4.mode); }));
  $("#t4-live-check").addEventListener("click", loadLiveStatus);
  $("#t4-live-restore").addEventListener("click", liveRestore);
  $$("#t4-mode button").forEach((b) => b.addEventListener("click", () => setMode4(b.dataset.mode)));
  $$("#t4-adrsrc button").forEach((b) => b.addEventListener("click", () => { if (!b.disabled) { T4.adrSrc = b.dataset.src; setMode4(T4.mode); } }));
  $("#t4-adr-file").addEventListener("change", uploadAdr);
  $("#t4-online").addEventListener("change", () => setMode4(T4.mode));
  $("#t4-run").addEventListener("click", startRun4);
  $("#t4-stop").addEventListener("click", () => T4.run && post(`/api/run/${T4.run}/cancel`, {}));
  $("#t4-runs").addEventListener("change", (e) => e.target.value && replay4(e.target.value));
  renderCards(); setMode4("pool"); loadRuns4(); reset4();
  $("#t4-new-toggle").addEventListener("click", () => { const pn = $("#t4-newpanel"); pn.hidden = !pn.hidden; $("#t4-new-toggle").textContent = pn.hidden ? "펼치기" : "접기"; if (!pn.hidden) loadNewList(); });
  $("#t4-new-add").addEventListener("click", addNewRepo);
  $("#t4-new-stop").addEventListener("click", () => T4.newJob && post(`/api/gh/new/job/${T4.newJob}/cancel`, {}));
}

// ── 탭 2: 새 저장소 등록 (G1~G5) ──
async function loadNewList() {
  try {
    const r = await api("/api/gh/new");
    const ST = { none: "SonarCloud 미등록", analyzing: "분석 중", ready: "준비 완료", manual: "수동 등록 필요", error: "오류" };
    $("#t4-new-st").innerHTML = `사본은 <code>${esc(r.owner)}/${esc(r.prefix)}&lt;repo&gt;</code> 로 만들어지고 논문 근거 저장소는 건드리지 않습니다 · GitHub 토큰 ${r.github_token ? '<span class="ok">✓</span>' : '<span class="ng">✗ (config.local.json github_token — 저장소 생성·Contents·Workflows·Secrets 쓰기)</span>'} · SonarCloud 토큰 ${r.sonar_token ? '<span class="ok">✓</span>' : '<span class="ng">✗ (sonar_token)</span>'}
      · 빌드가 필요한 언어(Java·C#·C++)는 CI 분석을 자동으로 만들지 못해 수동 등록 안내로 멈춥니다. SonarCloud '자동 분석' 연결은 공개 API 가 없어 CI 분석(공식 API)으로 대신합니다.`;
    $("#t4-new-list").innerHTML = r.projects.length ? `<table class="newlist"><tr><th>사본</th><th>원 저장소</th><th>언어</th><th>SonarCloud</th><th>입력 ADR</th><th>정렬</th><th>마지막 실행</th><th></th></tr>${r.projects.map((j) => `<tr>
      <td><b>${esc(j.name)}</b><br><span class="small" style="margin:0">${esc((j.added_at || "").slice(0, 16))}</span></td>
      <td><a class="ext" href="${esc(j.source_url || "")}" target="_blank" rel="noopener">${esc(j.source)}</a></td>
      <td>${esc(j.language || "?")}${j.build_required ? ' <span class="badge warn">빌드 필요</span>' : ""}</td>
      <td>${esc(ST[(j.sonar || {}).status] || "?")}${(j.sonar || {}).reason || (j.sonar || {}).error ? `<br><span class="small ng" style="margin:0">${esc((j.sonar || {}).reason || (j.sonar || {}).error)}</span>` : ""}${(j.sonar || {}).measures ? `<br><span class="small" style="margin:0">ncloc ${(j.sonar.measures.ncloc || 0).toLocaleString()} · B ${j.sonar.measures.blocker_violations ?? "–"} · C ${j.sonar.measures.critical_violations ?? "–"}</span>` : ""}</td>
      <td class="adr">${j.adr_input ? `<b>${esc(j.adr_input.file)}</b><br><span class="small" style="margin:0">항목 ${j.adr_input.n_items} · ${(j.adr_input.size || 0).toLocaleString()}자 · sha ${esc((j.adr_input.sha256 || "").slice(0, 7))}</span>` : '<span class="muted">없음 (README 생성)</span>'}</td>
      <td>${(j.mapping || []).length ? `IM/DM ${j.mapping.filter((m) => m.final !== "AO").length} · AO ${j.mapping.filter((m) => m.final === "AO").length}` : '<span class="muted">미확정</span>'}</td>
      <td>${j.last_run ? `<span class="path ${j.last_run.path}">${esc(PATH_KO[j.last_run.path] || j.last_run.path)}</span> ${esc({ ok: "기준 충족", no_im: "AO만", no_bc: "B·C 없음", no_map: "정렬 미확정", no_sonar: "분석 없음" }[j.last_run.end_reason] || "")}${j.last_run.live && j.last_run.live.sha ? `<br><span class="small" style="margin:0">개입 ${j.last_run.intervene} · 해소 ${j.last_run.live.resolved}/${j.last_run.live.n} · B+C ${j.last_run.live.bc_before}→${j.last_run.live.bc_after}</span>` : ""}` : '<span class="muted">—</span>'}</td>
      <td style="white-space:nowrap"><button class="mini" data-act="run" data-n="${esc(j.name)}">실행</button> <button class="mini" data-act="adr" data-n="${esc(j.name)}" title="합의된 ADR 마크다운(.md)을 올립니다 — '## ADR-001: 제목' 머리 + 결정(Decision) 표">ADR 파일</button>${j.adr_input ? ` <button class="mini" data-act="adrclear" data-n="${esc(j.name)}">ADR 제거</button>` : ""} <button class="mini" data-act="setup" data-n="${esc(j.name)}" ${(j.sonar || {}).status === "ready" ? "disabled" : ""}>등록 계속</button> <button class="mini" data-act="refresh" data-n="${esc(j.name)}">상태 확인</button></td></tr>`).join("")}</table>` : '<div class="muted small">등록된 저장소 없음</div>';
    $$("#t4-new-list button[data-act]").forEach((b) => b.addEventListener("click", async () => {
      const n = b.dataset.n;
      if (b.dataset.act === "run") { $("#t4-proj").value = n; const pj = r.projects.find((x) => x.name === n); T4.adrSrc = pj && pj.adr_input ? "input" : "gen"; renderCards(); setMode4("live"); $("#t4-proj").scrollIntoView({ behavior: "smooth", block: "center" }); }
      else if (b.dataset.act === "adr") { T4.adrFor = n; $("#t4-adr-file").value = ""; $("#t4-adr-file").click(); }
      else if (b.dataset.act === "adrclear") { if (!confirm(`${n} 의 입력 ADR 을 제거할까요? (정렬 확정 기록은 남습니다)`)) return; await post("/api/gh/new/adr/clear", { name: n }); await refreshOverview4(); loadNewList(); }
      else if (b.dataset.act === "setup") { const { job_id } = await post("/api/gh/new/setup", { name: n, wait: true }); followNewJob(job_id); }
      else { await post("/api/gh/new/refresh", { name: n }); await refreshOverview4(); loadNewList(); }
    }));
  } catch (e) { $("#t4-new-st").innerHTML = `<span class="ng">${esc(e.message)}</span>`; }
}
async function refreshOverview4() {
  T4.ov = await api("/api/gh/overview");
  const cur = $("#t4-proj").value;
  const opt = (p) => `<option value="${esc(p.project)}">${esc(p.project)} — ${p.rq5 ? `기록: ${PATH_KO[p.record_path]} · 채택 ${esc(p.record_chosen)}` : p.new ? `신규 · ${esc(p.source || "")} · ${{ ready: "SonarCloud 준비", analyzing: "분석 중", manual: "수동 등록 필요", error: "등록 오류", none: "미등록" }[p.sonar_status] || ""}` : `IM ${p.IM}·AO ${p.AO} · ${p.end_reason === "ok" ? "대상 이슈 있음" : "G5에서 종료"}`}</option>`;
  const news = T4.ov.projects.filter((p) => p.new);
  $("#t4-proj").innerHTML = `<optgroup label="RQ5 사전 등록 사례 (G1~G7)">${T4.ov.projects.filter((p) => p.rq5).map(opt).join("")}</optgroup>
    <optgroup label="RQ3 샘플 (G1~G5)">${T4.ov.projects.filter((p) => !p.rq5 && !p.new).map(opt).join("")}</optgroup>` +
    (news.length ? `<optgroup label="새 저장소 (G1~G7 · 데모 실측)">${news.map(opt).join("")}</optgroup>` : "");
  if ([...$("#t4-proj").options].some((o) => o.value === cur)) $("#t4-proj").value = cur;
  renderCards();
  api("/api/gh/linkage").then(renderLinkage).catch(() => {});
}
async function addNewRepo() {
  const url = $("#t4-new-url").value.trim(); if (!url) { alert("GitHub 저장소 주소를 넣으세요."); return; }
  $("#t4-new-log").innerHTML = ""; $("#t4-new-add").disabled = true;
  try {
    const r = await post("/api/gh/new", { url, setup: $("#t4-new-setup").checked, wait: true });
    newLog(`<b>${esc(r.project.name)}</b> 등록 — 원 저장소 ${esc(r.project.source)} · 언어 ${esc(r.project.language || "?")} · README ${(r.project.readme.size || 0).toLocaleString()}B${r.project.build_required ? ' · <span class="ng">빌드 필요 언어</span>' : ""}`);
    await refreshOverview4(); loadNewList();
    if (r.job_id) await followNewJob(r.job_id); else $("#t4-new-add").disabled = false;
  } catch (e) { newLog(`<span class="ng">등록 실패: ${esc(e.message)}</span>`); $("#t4-new-add").disabled = false; }
}
function newLog(h) { const L = $("#t4-new-log"); L.insertAdjacentHTML("beforeend", `<div>${h}</div>`); L.scrollTop = L.scrollHeight; }
async function uploadAdr(ev) {
  const f = ev.target.files && ev.target.files[0]; const n = T4.adrFor; if (!f || !n) return;
  try {
    const text = await f.text();
    const r = await post("/api/gh/new/adr", { name: n, text, filename: f.name });
    newLog(`<b>${esc(n)}</b> 입력 ADR 저장 — ${esc(r.file)} · 항목 ${r.n_items}개 (${(r.items || []).map((i) => esc(i.adr)).join(", ")}) · ${(r.size || 0).toLocaleString()}자 · sha256 ${esc(r.sha256.slice(0, 12))}. '실행' 을 누르면 ADR 출처가 <b>입력 ADR</b> 로 잡힙니다.`);
    await refreshOverview4(); loadNewList();
  } catch (e) { newLog(`<span class="ng">입력 ADR 저장 실패: ${esc(e.message)}</span>`); }
}
async function followNewJob(jid) {
  T4.newJob = jid; $("#t4-new-add").disabled = true; $("#t4-new-stop").disabled = false;
  let i = 0, fails = 0;
  while (true) {
    let r;
    try { r = await api(`/api/gh/new/job/${encodeURIComponent(jid)}/poll?start=${i}`); fails = 0; }
    catch (e) { if (++fails > 20) { newLog(`<span class="ng">${esc(e.message)}</span>`); break; } await new Promise((ok) => setTimeout(ok, 1500)); continue; }
    for (const e of r.events) {
      if (e.type === "setup_step") newLog(`<span class="${e.level === "warn" ? "ng" : e.level === "ok" ? "ok" : ""}">${esc(e.msg)}</span>`);
      else if (e.type === "setup_wait") $("#t4-new-st").innerHTML = `<span class="spin"></span> SonarCloud 첫 분석 대기 ${e.elapsed}초${e.runs && e.runs.length ? ` · Actions ${esc(e.runs[0].status || "")} ${esc(e.runs[0].conclusion || "")}` : ""}${e.note ? " · " + esc(e.note) : ""}`;
      else if (e.type === "error") newLog(`<span class="ng">오류: ${esc(e.msg)}</span>`);
    }
    i = r.next;
    if (r.done) break;
  }
  T4.newJob = null; $("#t4-new-add").disabled = false; $("#t4-new-stop").disabled = true;
  await refreshOverview4(); loadNewList();
}

function renderCards() {
  const cur = $("#t4-proj").value;
  const END = { no_im: "IM 정렬 없음 (AO만)", no_bc: "IM 규칙에 B·C 없음", ok: "대상 이슈 있음", no_sonar: "분석 없음", no_map: "정렬 미확정" };
  $("#t4-cards").innerHTML = T4.ov.projects.map((p) => p.rq5
    ? `<div class="pcard rq5 ${p.project === cur ? "on" : ""}" data-p="${esc(p.project)}" tabindex="0">
    <div class="nm">${esc(p.project)} <span class="badge th">T팔 ${esc(p.t_item)}</span>${p.live ? ' <span class="badge ok">라이브</span>' : ""}</div>
    <div class="row"><span>대상 <b>${p.targets}</b></span><span>개입 <b>${p.intervened}</b></span><span>해소 <b>${p.resolved}</b></span><span>B+C <b>${p.bc[0]}→${p.bc[1]}</b></span></div>
    <div class="row"><span><span class="path ${p.record_path}">${PATH_KO[p.record_path]}</span> ${esc(p.record_chosen)}</span>
      <a class="ext" href="${esc(p.repo)}" target="_blank" rel="noopener">GitHub</a><a class="ext" href="${esc(p.sonar)}" target="_blank" rel="noopener">Sonar</a></div></div>`
    : p.new ? `<div class="pcard new ${p.project === cur ? "on" : ""}" data-p="${esc(p.project)}" tabindex="0">
    <div class="nm">${esc(p.project)} <span class="badge">신규 · 데모 실측</span>${p.adr_input ? ' <span class="badge th">입력 ADR</span>' : ""}</div>
    <div class="row"><span>${esc(p.lang || "")}</span><span>${p.kloc ? Number(p.kloc).toFixed(1) + " KLOC" : "–"}</span><span>B+C <b>${p.bc_all ?? "–"}</b></span></div>
    <div class="row"><span>${p.mapped ? `IM <b>${p.IM}</b> · AO ${p.AO}` : "정렬 미확정"}</span><span class="muted">${esc({ ready: "SonarCloud 준비", analyzing: "분석 중", manual: "수동 등록 필요", error: "등록 오류", none: "미등록" }[p.sonar_status] || "")}${p.end_reason && p.end_reason !== "pending" && p.end_reason !== "no_map" ? " · " + esc(END[p.end_reason] || p.end_reason) : ""}</span>
      <a class="ext" href="${esc(p.repo)}" target="_blank" rel="noopener">GitHub</a><a class="ext" href="${esc(p.sonar)}" target="_blank" rel="noopener">Sonar</a></div></div>`
    : `<div class="pcard ${p.project === cur ? "on" : ""}" data-p="${esc(p.project)}" tabindex="0">
    <div class="nm">${esc(p.project)}</div>
    <div class="row"><span>${esc(p.lang || "")}</span><span>${Number(p.kloc).toFixed(1)} KLOC</span><span>B+C <b>${p.bc_all}</b></span></div>
    <div class="row"><span>IM <b>${p.IM}</b> · AO ${p.AO}</span><span class="muted">${END[p.end_reason] || ""}</span></div></div>`).join("");
  $$("#t4-cards .pcard").forEach((b) => b.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    $("#t4-proj").value = b.dataset.p; renderCards(); setMode4(T4.mode);
  }));
}

function setMode4(m) {
  T4.mode = m;
  $$("#t4-mode button").forEach((b) => b.classList.toggle("on", b.dataset.mode === m));
  const on = $("#t4-online").checked;
  $("#t4-modenote").innerHTML = (m === "live"
    ? "<b>LIVE 생성</b> — GitHub에서 받은 README로 실험과 같은 프롬프트·seed·옵션(think=false, num_ctx 16384, num_predict 4096)을 써서 qwen3.5:9b가 지금 생성합니다. 출력이 실험 기록과 같으면(sha256) 기록된 판정을 미리 채우고, 다르면 빈 판정표로 직접 판정합니다."
    : "<b>실험 기록 재생</b> — ADR 생성 단계만 실험 생성 기록(RQ5 사례: RQ5 생성 풀 2026-09-06 · 나머지: RQ3 ADR 2026-07, seed 기록)을 읽고, README 수집·신호 계측·PQADC 분기·판정·커밋·분석 확인은 지금 수행합니다.") +
    "<br>" + (on
    ? "<b>온라인 확인 켬</b> — api.github.com·sonarcloud.io 공개 API를 읽기 전용(인증 없음)으로 조회합니다. 실패하면 직전 캐시 → 시연 전 고정한 수집본 순으로 대체하고 출처를 표시합니다. LLM 추론은 이 PC 안에서만 수행됩니다."
    : "<b>온라인 확인 끔</b> — 외부 연결 없이 시연 전 고정한 수집본(scripts/capture_online.py)만 사용합니다.");
  const pr = T4.ov && T4.ov.projects.find((x) => x.project === $("#t4-proj").value);
  const rq5 = pr && pr.rq5;
  const isNew = pr && pr.new;
  $$("#t4-fix button").forEach((b) => { b.classList.toggle("on", b.dataset.fix === T4.fix); b.disabled = !(rq5 || isNew); });
  $("#t4-fix button[data-fix=record]").textContent = isNew ? "G5 판정까지" : "기록 확인";
  $("#t4-fix button[data-fix=record]").title = isNew ? "정렬·처방 판정(G5)에서 마침 — 코드 개입 없음" : "실험 커밋·분석 이력을 조회";
  if (isNew && m !== "live") { T4.mode = "live"; $$("#t4-mode button").forEach((b) => b.classList.toggle("on", b.dataset.mode === "live")); }
  $$("#t4-mode button").forEach((b) => { if (b.dataset.mode === "pool") b.disabled = !!isNew; });
  $("#t4-adrsrc-wrap").hidden = !isNew;
  if (isNew) {
    if (!pr.adr_input) T4.adrSrc = "gen";
    $$("#t4-adrsrc button").forEach((b) => { b.classList.toggle("on", b.dataset.src === T4.adrSrc); b.disabled = b.dataset.src === "input" && !pr.adr_input; });
  }
  const modeB = isNew && T4.adrSrc === "input";
  if (modeB) $("#t4-modenote").innerHTML = $("#t4-modenote").innerHTML.replace(/^<b>LIVE 생성<\/b>[^<]*/, "<b>입력 ADR</b> — ADR 생성 단계(G2)와 통제 분기(G3)를 수행하지 않고, 올린 ADR 파일을 그대로 채택합니다.");
  $("#t4-modenote").innerHTML += "<br>" + (isNew
    ? (modeB
      ? `<b>새 저장소 · 입력 ADR (모드 B)</b> — 이미 합의된 ADR <b>${esc(pr.adr_input.file)}</b>(항목 ${pr.adr_input.n_items})을 입력으로 받아 생성·통제 분기(G2·G3) 없이 의미 검증(G4) → 정렬 초안·<b>연구자 확정</b> → SonarCloud 이슈 조회 → 사전 등록 기준 판정(G5)${T4.fix === "live" ? " → 개입 대상 선택 → 로컬 LLM 수정안 → <b>푸시 승인</b> → 시연용 사본 재분석(G6·G7)" : ""}. ADR 에 따라 진행된 코드에 정적 분석 이슈가 남아 있는지로 적정성을 검증합니다.`
      : `<b>새 저장소 · README 생성 (모드 A)</b> — 등록 때 받은 README 로 LIVE 생성 → 신호·분기 → 정렬 초안(원 패널 스크립트의 코드북으로 LLM 이 DM/IM/AO 와 후보 규칙 제안) → <b>연구자 확정</b> → SonarCloud 이슈 조회 → 사전 등록 기준 판정(G5)${T4.fix === "live" ? " → 개입 대상 선택 → 로컬 LLM 수정안 → <b>푸시 승인</b> → 시연용 사본 재분석(G6·G7)" : ". 코드 개입·재분석(G6·G7)은 '라이브 실행' 을 고르면 시연용 사본에 수행"}.`)
      + ` ${pr.sonar_status !== "ready" ? '<span class="ng">SonarCloud 분석이 아직 준비되지 않아 G5 이슈 조회가 비어 있을 수 있습니다.</span>' : ""}`
    : !rq5
    ? "<b>RQ3 샘플</b> — README 수집 → ADR → 신호·분기 → SonarCloud 이슈 조회·정렬·판정(G5)까지 진행합니다. 코드 개입·재분석은 사전 등록 사례(RQ5 3개)만 수행합니다."
    : T4.fix === "live"
      ? "<b>코드 개선 라이브</b> — 승인한 처방으로 시연 전용 저장소(rgkim-hsu/sqa-live-…)에 실제 커밋을 푸시하고 SonarCloud 재분석 결과를 기다려 확인합니다. 논문 근거 저장소는 건드리지 않습니다."
      : "<b>코드 개선 기록 확인</b> — 실험 때의 개입 커밋과 SonarCloud 분석 이력(기준선→개입→되돌림)을 GitHub·SonarCloud에서 조회해 보여 줍니다.");
  const box = $("#t4-live");
  box.hidden = !((rq5 || isNew) && T4.fix === "live");
  if (!box.hidden) loadLiveStatus();
}

async function loadLiveStatus() {
  const p = $("#t4-proj").value;
  $("#t4-live-steps").innerHTML = '<span class="muted">데모 저장소·SonarCloud 상태 확인 중…</span>';
  try { renderLiveStatus(await api("/api/gh/live/status?project=" + encodeURIComponent(p))); }
  catch (e) { $("#t4-live-steps").innerHTML = `<span class="ng">${esc(e.message)}</span>`; }
}
function renderLiveStatus(st) {
  T4.live.status = st;
  const head = st.repo ? `<a class="ext" href="${esc(st.repo_url)}" target="_blank" rel="noopener">${esc(st.repo)}</a> · <a class="ext" href="${esc(st.sonar_url)}" target="_blank" rel="noopener">SonarCloud ${esc(st.sonar_key)}</a> · 분석 방식 ${st.analysis === "ci" ? "GitHub Actions" : "자동 분석"}` : "데모 저장소 미설정";
  $("#t4-live-steps").innerHTML = `<div class="small" style="margin:0 0 4px">${head}</div>` +
    st.steps.map((x) => `<div>${x.ok ? '<span class="ok">✓</span>' : '<span class="ng">✗</span>'} ${esc(x.what)}</div>`).join("") +
    (st.ready ? '<div class="small"><span class="badge ok">라이브 실행 가능</span></div>' : `<div class="small">준비 방법: ${(T4.ov && (T4.ov.projects.find((x) => x.project === $("#t4-proj").value) || {}).new) ? "새 저장소 등록 패널에서 '등록 계속' → SonarCloud 첫 분석 완료" : "README ‘라이브 준비’ · scripts\\setup_live_repos.py"}</div>`);
  $("#t4-live-restore").disabled = !(st.configured && st.token && st.at_baseline === false);
}
async function liveRestore() {
  const p = $("#t4-proj").value;
  $("#t4-live-restore").disabled = true;
  try {
    const r = await post("/api/gh/live/restore", { project: p });
    $("#t4-live-steps").insertAdjacentHTML("beforeend", `<div class="small">${r.changed ? `원상 복구 커밋 <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(short(r.head))}</a> — SonarCloud 재분석은 자동으로 진행됩니다` : "이미 기준선 상태입니다"}</div>`);
    setTimeout(loadLiveStatus, 1500);
  } catch (e) { alert("원상 복구 실패: " + e.message); }
}

async function loadRuns4() {
  try {
    const rs = await api("/api/runs?kind=github");
    $("#t4-runs").innerHTML = `<option value="">— 선택하면 기록을 재생 (${rs.length}건) —</option>` +
      rs.map((r) => `<option value="${r.run_id}">${r.run_id} · ${r.mode === "live" ? "LIVE" : "기록"}${r.online ? "·온라인" : ""} · ${esc(r.doc)} · ${PATH_KO[r.path] || r.path} · ${r.review}</option>`).join("");
  } catch (e) { }
}

function reset4() {
  Object.assign(T4, { cands: {}, order: [], cur: null, chosen: null, meta: null, checks: {}, finalPath: null, stage: 0, gate: null, live: { status: T4.live && T4.live.status } });
  $("#t4-steps").innerHTML = G_STAGES.map((n, i) => `<li data-n="${i + 1}"><div class="n">G${i + 1}</div><div class="nm">${n}</div><div class="tm"></div></li>`).join("");
  $("#t4-repo").innerHTML = '<span class="muted">실행하면 GitHub에서 README를 받아 실험 입력(2026-07 수집본)과 대조합니다.</span>';
  $("#t4-ctabs").innerHTML = ""; $("#t4-gen").innerHTML = ""; $("#t4-genmeta").textContent = "";
  $("#t4-signals").innerHTML = '<span class="muted">후보마다 Q·S·C·hard 와 Acc(D)를 계산합니다 (W_ref 849, D₁ = 반복 1).</span>';
  $("#t4-declog").innerHTML = ""; const fo = $("#t4-final"); if (fo) fo.remove();
  $("#t4-sem").innerHTML = '<span class="muted">채택 ADR에 적용된 규칙과 근거가 표시됩니다.</span>';
  $("#t4-align").innerHTML = '<span class="muted">채택 ADR이 정해지면 대상 이슈와 연구자 판정, 개입 근거 문장을 대조합니다.</span>';
  $("#t4-queue").innerHTML = "";
  $("#t4-commits").innerHTML = '<span class="muted">처방 승인 후 개입 커밋을 GitHub에서 확인합니다.</span>';
  $("#t4-sonar").innerHTML = '<span class="muted">개입 전후 분석에서 대상 이슈와 BLOCKER·CRITICAL 이 어떻게 바뀌었는지 확인합니다.</span>';
  $("#t4-netlog").innerHTML = "";
}

async function startRun4() {
  if (T4.timer) { clearTimeout(T4.timer); T4.timer = null; }
  reset4(); T4.replaying = false;
  $("#t4-run").disabled = true; $("#t4-stop").disabled = false;
  try {
    const pr = T4.ov.projects.find((x) => x.project === $("#t4-proj").value);
    const r = await post("/api/gh/run", { project: $("#t4-proj").value, mode: T4.mode, online: $("#t4-online").checked, fix: pr && (pr.rq5 || pr.new) ? T4.fix : "record", adr_src: pr && pr.new ? T4.adrSrc : "gen" });
    T4.run = r.run_id;
    T4.es = sseFollow(`/api/run/${r.run_id}/events`, onEvent4);
  } catch (e) {
    alert("실행 시작 실패: " + e.message);
    $("#t4-run").disabled = false; $("#t4-stop").disabled = true;
  }
}

async function replay4(id) {
  if (T4.timer) clearTimeout(T4.timer);
  reset4(); T4.replaying = true; T4.run = null;
  const evs = await api(`/api/runs/${id}`);
  $("#t4-modenote").innerHTML = `<b>기록 재생</b> — 저장된 실행 ${esc(id)} 의 이벤트를 시간 순서대로 다시 보여 줍니다(대기 구간은 최대 0.6초로 압축). 값과 조회 출처는 당시 기록 그대로입니다.`;
  let i = 0;
  const step = () => {
    if (i >= evs.length) { T4.timer = null; return; }
    const e = evs[i++];
    onEvent4(e, true);
    const next = evs[i];
    T4.timer = setTimeout(step, (next ? Math.min(0.6, Math.max(0, next.t - e.t)) : 0) * 1000);
  };
  step();
}

function stage4(e) {
  const li = $(`#t4-steps li[data-n="${e.n}"]`); if (!li) return;
  if (e.state === "start") { li.classList.add("run"); li.classList.remove("done"); li.dataset.s = e.t; li.dataset.open = "1"; }
  else {
    li.classList.remove("run"); li.classList.add("done");
    const acc = (+li.dataset.acc || 0) + (li.dataset.open === "1" ? e.t - (+li.dataset.s || e.t) : 0); li.dataset.acc = acc; li.dataset.open = "";
    $(".tm", li).textContent = e.skipped ? "건너뜀" : `${acc.toFixed(1)}초` + (e.n === 3 && e.path ? ` · ${PATH_KO[e.path]}` : "");
  }
}

function onEvent4(e, recorded = false) {
  switch (e.type) {
    case "meta": T4.meta = e; T4.tau = e.tau; T4.project = e.project; break;
    case "stage": if (e.state === "start") T4.stage = e.n; stage4(e); break;
    case "gh_repo": renderRepo4(e); break;
    case "gh_judged": renderJudged4(e); break;
    case "live_status": renderLiveStatus(e); break;
    case "live_restore": liveLog(`기준선 복구 커밋 <a href="${esc(e.url || "")}" target="_blank" rel="noopener">${esc(short(e.head))}</a> — ${esc(e.reason || "")}`); break;
    case "live_before": renderLiveBefore(e); break;
    case "live_wait": renderLiveWait(e); break;
    case "live_llm": liveProgress(`로컬 LLM 수정안 생성 중 · ${esc(e.path.split("/").slice(-1)[0])} · ${e.chars.toLocaleString()}자`); break;
    case "live_change": renderLiveChange(e); break;
    case "live_pushed": renderLivePushed(e); break;
    case "live_result": renderLiveResult(e); break;
    case "live_timeout": renderLiveTimeout(e, recorded || T4.replaying); break;
    case "gh_prompt": renderPrompt4(e); break;
    case "adr_input": renderAdrInput4(e); break;
    case "gen_start": T4.cands[e.cand] = { text: "", meta: e, sig: null }; T4.order.push(e.cand); selectCand4(e.cand); break;
    case "token": {
      const c = T4.cands[e.cand]; if (!c) break;
      c.text += e.text;
      if (T4.cur === e.cand) queueGen("#t4-gen");
      break;
    }
    case "gen_end": { const c = T4.cands[e.cand]; if (c) c.end = e; if (T4.cur === e.cand) renderGenMeta4(); break; }
    case "gh_gen_check": T4.checks[e.cand] = e; if (T4.cur === e.cand) renderGenMeta4(); break;
    case "signals": { const c = T4.cands[e.cand]; if (c) c.sig = e; renderSignals4(); break; }
    case "decision": renderDecision4(e); break;
    case "semantic": renderSemantic(e, "#t4-sem"); break;
    case "gh_align": renderAlign4(e); break;
    case "map_stage": $("#t4-align").innerHTML = `<div class="small"><span class="spin"></span> ${esc(e.msg)}</div>`; break;
    case "map_item": if (e.state === "start") $("#t4-align").innerHTML = `<div class="small"><span class="spin"></span> 정렬 초안 ${e.i}/${e.n} · ${esc(e.adr)} ${esc(e.title || "")} — 후보 규칙 선택 → 코드북 분류 (qwen3.5:9b)</div>`;
      else $("#t4-align").insertAdjacentHTML("beforeend", `<div class="small">${esc(e.adr)} → <span class="cat ${e.llm_label}">${esc(e.llm_label)}</span> ${esc(e.rule1 || "(후보 규칙 없음)")} · ${e.elapsed}초</div>`); break;
    case "queue": renderQueue4(e, recorded || T4.replaying); break;
    case "reviewed": renderReviewed4(e); break;
    case "gh_commits": renderCommits4(e); break;
    case "gh_sonar": renderSonar4(e); break;
    case "online_log": renderNetLog(e.log); break;
    case "saved": $("#t4-queue").insertAdjacentHTML("beforeend", `<div class="small">${e.confirmed ? "확정 ADR·" : ""}결정 기록 저장: ${esc(e.dir)}</div>`); break;
    case "info": case "error": {
      const html = e.type === "error" ? `<span class="ng">오류: ${esc(e.msg)}</span>` : esc(e.msg);
      if (T4.stage >= 6) $(T4.stage === 7 ? "#t4-sonar" : "#t4-commits").insertAdjacentHTML("beforeend", `<div class="final">${html}</div>`);
      else $("#t4-declog").insertAdjacentHTML("beforeend", `<li class="${e.type === "error" ? "ng" : "muted"}">${html}</li>`);
      break;
    }
    case "end":
      $("#t4-run").disabled = false; $("#t4-stop").disabled = true;
      if (!T4.replaying && !$("#t4-live").hidden) setTimeout(loadLiveStatus, 1000);
      $$("#t4-steps li.run").forEach((l) => l.classList.remove("run"));
      if (T4.es) { T4.es.close(); T4.es = null; }
      { const pr = T4.ov && T4.ov.projects.find((x) => x.project === $("#t4-proj").value); if (pr && pr.new && !T4.replaying) { refreshOverview4(); if (!$("#t4-newpanel").hidden) loadNewList(); } }
      if (!T4.replaying) loadRuns4();
      break;
  }
}

function renderRepo4(e) {
  const r = e.repo, g = e.readme, s = e.snapshot;
  const same = g ? g.sha === s.sha : null;
  $("#t4-repo").innerHTML = `
    <div><a class="ext" href="${esc(r.html_url)}" target="_blank" rel="noopener"><b>${esc(r.full_name)}</b></a> ${srcBadge(r.source, r.fetched_at)}</div>
    <dl class="cmp"><dt>원 저장소</dt><dd>${r.parent ? esc(r.parent) + " (fork)" : "–"}</dd>
      <dt>기본 브랜치</dt><dd>${esc(r.default_branch || s.branch || "–")}</dd><dt>언어</dt><dd>${esc(r.language || "–")}</dd>
      <dt>최근 push</dt><dd>${utc(r.pushed_at)}</dd></dl>
    <table class="t"><tr><th>README</th><th>git blob SHA</th><th>크기</th></tr>
      <tr><td>GitHub ${g ? srcBadge(g.source, g.fetched_at) : ""}</td><td class="mono">${g ? esc(short(g.sha)) : "–"}</td><td>${g ? Number(g.size).toLocaleString() + " B" : "–"}</td></tr>
      <tr><td>실험 입력 <span class="small" style="display:inline">2026-07 수집</span></td><td class="mono">${esc(short(s.sha))}</td><td>${s.size.toLocaleString()} B</td></tr></table>
    <div class="final">${same === null ? '<span class="badge warn">GitHub 조회 실패 → 2026-07 수집본 사용</span>' : same ? '<span class="badge ok">동일 — 실험과 같은 입력</span>' : '<span class="badge warn">다름 — README 변경 (판정 기록 재사용 불가)</span>'}
      <div class="small">컨텍스트 = README 앞 ${e.ctx_chars.toLocaleString()}자${e.truncated ? ` (전체 ${e.chars.toLocaleString()}자 중 · 생성 스크립트의 8,000자 상한)` : " (전체)"}</div></div>
    <div class="snip" style="max-height:140px">${esc(e.preview)}…</div>
    <div id="t4-prompt"></div>`;
}

function renderPrompt4(e) {
  const el = $("#t4-prompt"); if (!el) return;
  el.innerHTML = `<div class="small">프롬프트 ${e.chars.toLocaleString()}자 · sha256 <span class="mono">${esc(e.sha256)}</span>
    ${e.same_as_experiment ? '<span class="badge ok">실험 프롬프트와 문자 단위 동일</span>' : '<span class="badge warn">실험 프롬프트와 다름</span>'}
    <br>ADR ${e.n_decisions}건 지시 · think=false · num_ctx ${e.options.num_ctx} · num_predict ${e.options.num_predict}</div>
    <details><summary class="sm" style="cursor:pointer">프롬프트 앞부분 보기</summary><div class="snip">${esc(e.head)}…</div></details>`;
}

function renderAdrInput4(e) {
  const el = $("#t4-prompt"); if (!el) return;
  el.innerHTML = `<div class="adrbox"><b>입력 ADR (모드 B)</b> <span class="badge th">합의된 ADR</span> ${esc(e.file || "")} · ${(e.chars || 0).toLocaleString()}자 · sha256 <span class="mono">${esc(e.sha256)}</span> · 올린 시각 ${esc((e.at || "").replace("T", " "))}
    <div class="small" style="margin:4px 0 0">README 는 저장소 식별·규모 확인에만 쓰고, 생성 프롬프트는 만들지 않습니다. 항목 ${e.n_items}개:</div>
    <div class="items">${(e.items || []).map((i) => `<span><b>${esc(i.adr)}</b> ${esc(i.title)}</span>`).join("")}</div></div>`;
  $("#t4-signals").innerHTML = '<span class="muted">입력 ADR 은 생성 후보가 아니므로 Acc(D)·재시도·앙상블 분기를 적용하지 않습니다 — Q·S 는 참고값, C·hard 는 G4 로 넘깁니다.</span>';
}

function renderCtabs4() {
  $("#t4-ctabs").innerHTML = T4.order.map((id) => `<button class="${id === T4.cur ? "on" : ""} ${id === T4.chosen ? "chosen" : ""}" data-c="${esc(id)}">${esc(MODEL_KO[T4.cands[id].meta.family] || "")}${id.includes("·") ? " · " + esc(id.split("·")[1]) : ""}</button>`).join("");
  $$("#t4-ctabs button").forEach((b) => b.addEventListener("click", () => selectCand4(b.dataset.c)));
}
function selectCand4(id) { T4.cur = id; renderCtabs4(); renderGen("#t4-gen"); renderGenMeta4(); }
function renderGenMeta4() {
  const c = T4.cands[T4.cur]; if (!c) return;
  const m = c.meta, e = c.end || {}, k = T4.checks[T4.cur];
  const parts = [esc(m.model), m.seed ? `seed ${m.seed}` : null];
  if (m.source === "input") parts.push(`파일 ${esc(m.file || "")}`, "생성 없음 (연구자 입력)");
  if (m.source === "pool") parts.push(`기록 ${esc(m.file)}`, m.recorded_elapsed ? `실험 당시 ${m.recorded_elapsed}초 (${esc((m.recorded_at || "").replace("T", " "))})` : null);
  if (e.elapsed) parts.push(`생성 ${e.elapsed}초`, e.first_token ? `첫 토큰 ${e.first_token}초` : null, e.tokens ? `${e.tokens} 토큰` : null, e.tok_per_s ? `${e.tok_per_s} tok/s` : null);
  if (e.chars) parts.push(`${e.chars.toLocaleString()}자`);
  let chk = "";
  if (k) chk = k.recorded_sha ? (k.match ? ` <span class="badge ok">sha256 ${esc(k.sha256)} = 실험 기록</span>` : ` <span class="badge warn">sha256 ${esc(k.sha256)} ≠ 실험 기록 ${esc(k.recorded_sha)}</span>`) : ' <span class="badge">실험 기록 없음 (타 계열)</span>';
  $("#t4-genmeta").innerHTML = parts.filter(Boolean).join(" · ") + chk;
}

function renderSignals4() {
  const tau = T4.tau; if (!tau) return;
  const ck = (ok) => (ok ? '<span class="ok">✓</span>' : '<span class="ng">✗</span>');
  const rows = T4.order.filter((id) => T4.cands[id].sig).map((id) => {
    const s = T4.cands[id].sig, a = s.acc;
    const all = a.hard_ok && a.Q_ok && a.S_ok && a.C_ok;
    if (s.input) return `<tr class="chosen"><td>${esc(id)} <span class="badge th">참고값</span></td><td>${f(s.Q)}</td><td>${f(s.S, 3)}</td><td data-tip="적용 규칙 ${s.n_applicable}개 중 통과 ${s.n_valid}개">${f(s.C)} ${ck(a.C_ok)}</td><td>${s.hard ? '<span class="ng">위반</span>' : "–"}</td><td>${f(s.P, 4)}</td><td>—</td></tr>`;
    return `<tr class="${id === T4.chosen ? "chosen" : T4.chosen ? "rej" : ""}"><td>${esc(id)}</td>
      <td data-tip="풍부도 ${s.richness} (단어 ${s.words}/W_ref ${T4.meta.w_ref}) · 5요소 ${s.five_elements}/5">${f(s.Q)} ${ck(a.Q_ok)}</td>
      <td>${f(s.S, 3)} ${ck(a.S_ok)}</td><td data-tip="적용 규칙 ${s.n_applicable}개 중 통과 ${s.n_valid}개">${f(s.C)} ${ck(a.C_ok)}</td>
      <td>${s.hard ? '<span class="ng">위반</span>' : "–"}</td><td>${f(s.P, 4)}</td><td>${all ? '<span class="ok">1</span>' : '<span class="ng">0</span>'}</td></tr>`;
  }).join("");
  $("#t4-signals").innerHTML = `<table class="t"><tr><th>후보</th><th>Q</th><th>S</th><th>C</th><th>hard</th><th>P</th><th>Acc</th></tr>
    <tr class="hl"><td>임계값 τ</td><td>${f(tau.tau_Q)}</td><td>${f(tau.tau_S, 3)}</td><td>${f(tau.tau_C)}</td><td>—</td><td>τ_V ${f(tau.tau_V, 4)}</td><td></td></tr>${rows}</table>
    <div class="small">${T4.order.some((id) => T4.cands[id].sig && T4.cands[id].sig.input) ? "입력 ADR: 임계값은 생성 후보 선택 규칙이라 적용하지 않음 — C·hard 만 G4 관문에 사용" : (T4.meta.calib && T4.meta.calib.name && T4.meta.calib.name !== "rq5_pool"
      ? `<span data-tip="${esc(T4.meta.calib.note || "")}">탭 2 보정 프로파일 ${esc(T4.meta.calib.label || T4.meta.calib.name)}${T4.meta.calib.reproduced ? " — 실험 기록 재현 확인, 논문 기준값 그대로" : " — 현재 런타임의 README 앵커 산출물로 재산출 (표본 내 · 논문 미수록)"}</span>`
      : "RQ5 생성 풀로 재산출한 임계값 (부록 7)") + ` · W_ref ${T4.meta.w_ref} · D₁ = 반복 1, 재시도 = 반복 2·3 (seed 고정)` + (T4.meta.calib && !T4.meta.calib.env_match ? ` <span class="ng" data-tip="${esc(T4.meta.calib.note || "")}">· 미보정: LIVE 산출물용으로 보정하지 않은 실험 시점 임계값</span>` : "")}</div>`;
}

function renderDecision4(e) {
  if (e.action === "final") {
    $("#t4-declog").innerHTML = e.steps.map((s) => `<li>${esc(s.msg)}</li>`).join("");
    T4.chosen = e.result.chosen; T4.finalPath = e.result.path;
    const old = $("#t4-final"); if (old) old.remove();
    const ck = e.engine_check ? `<span class="badge ${e.engine_check.match ? "ok" : "warn"}">RQ5 결정 궤적 기록과 ${e.engine_check.match ? "일치" : "불일치"}</span>` : "";
    $("#t4-declog").insertAdjacentHTML("afterend", `<div class="final" id="t4-final"><span class="path ${e.result.path}">${PATH_KO[e.result.path]}</span>
      채택 <b>${esc(e.result.chosen)}</b> · 생성 호출 ${e.result.calls}회 ${ck}${e.result.escalated ? ' <span class="badge warn">상향 위임</span>' : ""}
      <div class="small">사유: ${esc(e.result.reason)}</div></div>`);
    renderCtabs4(); renderSignals4();
  } else if (e.step) {
    $("#t4-declog").insertAdjacentHTML("beforeend", `<li>${esc(e.step.msg)}</li>`);
  }
}

function basisCell(b, t) {
  if (!b) return `<span class="muted" data-tip="${esc(t.exclude_reason || "")}">미개입</span>`;
  const tipText = `커밋 인용 (${b.item}-ADR${String(b.adr).padStart(3, "0")}-결정): ${b.quote}\n채택 ADR ADR-${String(b.adr).padStart(3, "0")} 결정: ${b.decision || "없음"}`;
  const lab = { same: '<span class="ok">일치</span>', near: `<span class="ok">거의 일치</span> <span class="small" style="display:inline">${b.ratio.toFixed(2)}</span>`,
    diff: `<span class="ng">다름</span> <span class="small" style="display:inline">${b.ratio.toFixed(2)}</span>`, missing: '<span class="ng">해당 ADR 없음</span>' }[b.level];
  return `<span data-tip="${esc(tipText)}">${lab}</span>`;
}

function renderAlign4(e) {
  const im = e.mapping.filter((m) => m.final === "IM" || m.final === "DM");
  if (!e.rq5) return renderAlignSample4(e, im);
  const id = e.item;
  const who = e.identical
    ? `채택 ADR <b>${esc(e.chosen)}</b> = 실험 기록(sha256 일치) → 블라인드 ID <b>${esc(id ? id.item_id : "?")}</b> · ${esc(id ? id.arm : "")}${e.is_t_arm ? ' <span class="badge ok">통제 적용 구성(T)의 판정 대상과 동일</span>' : ""}`
    : `채택 ADR <b>${esc(e.chosen)}</b> 은 실험 기록과 다른 새 산출물 → <span class="badge warn">미판정</span> <span class="small" style="display:inline">흐린 값은 T팔(${esc(e.t_item)}) 기록 참고</span>`;
  const rows = e.issues.map((t) => {
    const j = t.judged, g = !j && t.t_judged ? t.t_judged : null, v = j || g || {};
    const p3 = v.P3 === "예" ? `<span class="yn bad${g ? " ghost" : ""}">예</span>` : yn(v.P3, !!g);
    return `<tr class="${t.kind === "개입" ? "hl" : ""}" data-no="${t.issue_no}" data-key="${esc(t.issue_key)}"><td>${t.issue_no}</td>
      <td class="l mono" data-tip="${esc(t.file)}:${t.line}\n${esc(t.message || "")}">${esc(t.file.split("/").slice(-1)[0])}:${t.line}</td>
      <td class="l sm">${esc(t.rule.split(":")[1] || t.rule)}${t.complexity ? ` · ${t.complexity}` : ""}</td>
      <td class="pc" data-d="P0">${yn(v.P0, !!g)}</td><td class="pc" data-d="P1">${yn(v.P1, !!g)}</td><td class="pc" data-d="P2">${yn(v.P2, !!g)}</td><td class="pc" data-d="P3">${p3}</td>
      <td class="l iv">${t.kind === "개입" ? (t.commit ? '<span class="ok">개입</span>' : '<span class="muted">개입 안 함</span>') : '<span class="muted">—</span>'}</td>
      <td class="l">${basisCell(t.basis, t)}</td></tr>`;
  }).join("");
  const quotes = {};
  e.issues.filter((t) => t.basis && t.basis.decision).forEach((t) => { quotes[t.basis.item + t.basis.adr] = t.basis; });
  const qhtml = Object.values(quotes).map((b) => `<div class="node"><b>${esc(b.item)}-ADR${String(b.adr).padStart(3, "0")}-결정</b> — 개입 커밋이 인용한 처방 근거
      <div class="snip">커밋 인용: ${esc(b.quote)}</div><div class="snip">채택 ADR의 ADR-${String(b.adr).padStart(3, "0")} 결정(Decision): ${esc(b.decision)}</div></div>`).join("");
  const arms = e.arms.map((a) => `<tr class="${a.arm === "T" ? "hl" : ""}"><td>${esc(a.arm)} <span class="small" style="display:inline">${esc(a.item_id)} · r${a.rep}</span></td><td>${a.n}</td><td>${a.P0}</td><td>${a.P1}</td><td>${a.P2}</td><td>${a.P3 ? `<span class="ng">${a.P3}</span>` : 0}</td></tr>`).join("");
  const all = e.arms_all.map((a) => `<tr><td>${esc(a.arm)}</td><td>${a.n}</td><td>${a.P0} (${(100 * a.P0 / a.n).toFixed(1)}%)</td><td>${a.P1} (${(100 * a.P1 / a.n).toFixed(1)}%)</td><td>${a.P2} (${(100 * a.P2 / a.n).toFixed(1)}%)</td><td>${a.P3} (${(100 * a.P3 / a.n).toFixed(1)}%)</td></tr>`).join("");
  $("#t4-align").innerHTML = `
    <div class="flow"><span class="node">RQ3a 매핑 IM 항목 ${im.length}건</span><span class="arr">→</span><span class="node">후보 규칙 ${e.rules.map(esc).join(", ")}</span><span class="arr">→</span>
      <span class="node">BLOCKER·CRITICAL ${e.counts.targets}건 (사전 등록)</span><span class="arr">→</span><span class="node">개입 대상 ${e.counts.intervene}건</span></div>
    <div class="small" style="margin-top:-4px">${im.map((m) => `<span data-tip="${esc(m.title)}\n${esc(m.comment || "")}"><span class="cat ${m.final}">${m.final}</span> ${esc(m.adr)} ${esc(m.title)} → ${esc(m.rule1)} (${esc(m.rule1_count)})</span>`).join(" · ")}
      <br>대상 이슈는 ADR 내용과 무관하게 RQ3 매핑으로 미리 정하고, 세 구성(T·B1-하단·B1-전형)의 ADR을 같은 이슈 목록에 대해 블라인드 판정했다.</div>
    <div class="final" style="margin:8px 0">${who}</div>
    <div class="scroll"><table class="t"><tr><th>#</th><th class="l">위치</th><th class="l">규칙·복잡도</th><th data-tip="관련성">P0 관련</th><th data-tip="처방성">P1 처방</th><th data-tip="정합성">P2 정합</th><th data-tip="오도">P3 오도</th><th class="l">개입</th><th class="l">처방 근거 문장 대조</th></tr>${rows}</table></div>
    <div class="split">
      <div><table class="t"><tr><th>이 프로젝트</th><th>쌍</th><th>P0</th><th>P1</th><th>P2</th><th>P3</th></tr>${arms}</table>
        <table class="t" style="margin-top:10px"><tr><th>3개 프로젝트 (표 5-18)</th><th>쌍</th><th>P0</th><th>P1</th><th>P2</th><th>P3 오도</th></tr>${all}</table>
        <div class="small">연구자 1인 전수 판정 · P3(오도)는 무통제 구성에서만 2건 <span class="badge th">표 5-18</span></div></div>
      <div class="chain">${qhtml}</div></div>`;
}

function renderAlignSample4(e, im) {
  const END = {
    no_im: "이 프로젝트의 ADR 항목은 모두 AO(ADR 전용)로 판정되어 정적 분석 규칙으로 이어지는 처방이 없습니다 — 루프는 G5에서 끝납니다.",
    no_bc: "IM 항목은 있지만 후보 규칙의 이슈가 BLOCKER·CRITICAL 이 아니어서 사전 등록 기준(제5장 제9절 1항)을 충족하지 않습니다 — 루프는 G5에서 끝납니다.",
    ok: e.new ? "사전 등록 기준(IM 규칙 ∩ BLOCKER·CRITICAL) 충족 — 처방 판정(P0~P3)을 하고, '라이브 실행' 이면 개입 대상을 골라 로컬 LLM 수정안 → 푸시 승인 → 시연용 사본 재분석(G6·G7)으로 이어집니다." : "정렬 대상 이슈가 있으나 사전 등록 사례가 아니므로 판정까지만 진행합니다.",
    no_map: "정렬이 확정되지 않았습니다.", no_sonar: "SonarCloud 분석 결과를 조회하지 못했습니다 — 시연용 사본의 분석 등록 상태를 확인하세요." };
  const src = !e.source ? "" : e.source === "snapshot_2026_07" ? '<span class="srcb">2026-07 스냅숏</span>' : srcBadge(e.source, e.fetched_at);
  const who = e.new
    ? `${e.chosen === "input" ? "<b>입력 ADR</b> (합의된 ADR 파일)" : `채택 ADR <b>${esc(e.chosen)}</b> (LIVE 생성)`} 의 항목을 연구자가 확정한 정렬 — 원 패널 스크립트 코드북의 LLM 초안 → 검증 <span class="badge">데모 실측</span>`
    : e.identical
    ? `채택 ADR <b>${esc(e.chosen)}</b> = ${esc(e.record_source || "실험 기록")} (sha256 일치) — 제5장 제6절 매핑(표 5-7)이 바로 이 ADR 에서 나왔다`
    : `채택 ADR <b>${esc(e.chosen)}</b> 은 실험 기록과 다른 새 산출물 — 매핑 판정(IM/AO)은 RQ3 ADR 기준 기록을 참고로 표시`;
  const rows = e.issues.map((t) => `<tr data-no="${t.issue_no}" data-key="${esc(t.issue_key)}"><td>${t.issue_no}</td>
      <td class="l mono" data-tip="${esc(t.file)}:${t.line}\n${esc(t.message || "")}">${esc(t.file.split("/").slice(-1)[0])}:${t.line}</td>
      <td class="l sm">${esc(t.rule)} · ${esc(t.severity)}</td>
      <td class="pc" data-d="P0">${yn(null)}</td><td class="pc" data-d="P1">${yn(null)}</td><td class="pc" data-d="P2">${yn(null)}</td><td class="pc" data-d="P3">${yn(null)}</td>
      <td class="l iv"><span class="muted">—</span></td><td class="l">${t.adr ? `<span data-tip="${esc(t.adr_title || "")}\n${esc(t.adr_basis || "")}"><b>${esc(t.adr)}</b> 결정</span>` : '<span class="muted">미판정</span>'}</td></tr>`).join("");
  const ref = e.ref_issues && e.ref_issues.length ? `<details style="margin-top:6px"><summary class="sm" style="cursor:pointer">IM 규칙의 하위 심각도 이슈 ${e.ref_total}건 보기 (MAJOR 이하 — 사전 등록 기준 밖)</summary>
      <table class="t">${e.ref_issues.map((i) => `<tr><td class="l mono">${esc(i.file.split("/").slice(-1)[0])}:${i.line ?? "–"}</td><td class="l sm">${esc(i.rule)}</td><td>${esc(i.severity)}</td><td class="l sm">${esc((i.message || "").slice(0, 80))}</td></tr>`).join("")}</table></details>` : "";
  const sm = e.sample || {};
  $("#t4-align").innerHTML = `
    <div class="flow"><span class="node">${e.new ? "확정 정렬" : "RQ3a 매핑"} IM/DM ${im.length}건 · AO ${e.mapping.length - im.length}건</span><span class="arr">→</span>
      <span class="node">후보 규칙 ${e.rules.length ? e.rules.map(esc).join(", ") : "없음"}</span><span class="arr">→</span>
      <span class="node">BLOCKER·CRITICAL ${e.counts.targets}건 ${src}</span></div>
    <div class="small" style="margin-top:-4px">${e.mapping.map((m) => `<span data-tip="${esc(m.title)}\n${esc(m.comment || "")}"><span class="cat ${m.final}">${m.final}</span> ${esc(m.adr)}${m.final !== "AO" ? " → " + esc(m.rule1) + (m.rule1_count ? " (" + esc(m.rule1_count) + ")" : "") : ""}</span>`).join(" · ")}
      ${e.new ? "" : `<br>프로젝트 규모 ${sm.kloc ?? "–"} KLOC · 이슈 ${sm.issues ?? "–"}건 · BLOCKER+CRITICAL ${sm.bc ?? "–"}건 (2026-07 스냅숏, 표 5-9)`}</div>
    <div class="final" style="margin:8px 0">${who}</div>
    <div class="final" style="margin:8px 0"><b>${e.end_reason === "ok" ? "정렬 대상 있음" : "여기서 멈춤"}</b> — ${END[e.end_reason] || esc(e.end_reason || "")}</div>
    ${e.issues.length ? `<div class="scroll"><table class="t"><tr><th>#</th><th class="l">위치</th><th class="l">규칙·심각도</th><th>P0 관련</th><th>P1 처방</th><th>P2 정합</th><th>P3 오도</th><th class="l">개입</th><th class="l">${e.new ? "처방 근거 (정렬 ADR)" : "판정"}</th></tr>${rows}</table></div>` : ""}
    ${ref}`;
}

const PV = ["예", "아니오", "해당없음"];
function gateSelect(d, v) {
  return `<select class="pj" data-d="${d}">${["", ...PV].map((x) => `<option value="${x}" ${x === (v || "") ? "selected" : ""}>${x === "" ? "·" : x === "해당없음" ? "–" : x}</option>`).join("")}</select>`;
}
function enforceJ(tr) {
  const g = (d) => $(`select[data-d=${d}]`, tr);
  if (!g("P1")) return;
  const p1 = g("P1").value;
  ["P2", "P3"].forEach((d) => { if (p1 === "아니오") { g(d).value = "해당없음"; g(d).disabled = true; } else g(d).disabled = false; });
  if (g("P2").value === "예" && g("P3").value === "예") g("P3").value = "아니오";
  // 새 저장소: 처방이 성립한 이슈(P1 예 · P2 예 · P3 예 아님)만 개입 대상으로 고를 수 있다 (제5장 제9절 3항 — P1=아니오인 건은 수정하지 않음)
  const c = $("input.ivc", tr);
  if (c && tr.dataset.guard) {
    const judged = p1 !== "", ok = p1 === "예" && g("P2").value === "예" && g("P3").value !== "예";
    if (judged && !ok) { c.checked = false; c.disabled = true; } else c.disabled = false;
    const n = $("span.ivn", tr); if (n) n.textContent = judged && !ok ? " (처방 미성립)" : "";
  }
}

function renderQueue4(e, recorded) {
  if (e.kind === "push") return renderPushGate4(e, recorded);
  if (e.kind === "mapping") return renderMappingGate4(e, recorded);
  const li = $('#t4-steps li[data-n="5"]'); if (li && !recorded) $(".tm", li).textContent = "승인 대기 ↓";
  if (!recorded) setTimeout(() => $("#t4-align").scrollIntoView({ behavior: "smooth", block: "start" }), 300);
  const issues = e.issues || [];
  if (!recorded && issues.length) {
    // 판정 표를 입력 가능한 형태로 바꾼다 (기록 판정은 미리 채움 — 바꿔도 된다)
    issues.forEach((it) => {
      const tr = $(`#t4-align tr[data-no="${it.issue_no}"]`); if (!tr) return;
      $$("td.pc", tr).forEach((td) => { td.innerHTML = gateSelect(td.dataset.d, it.prefill ? it.prefill[td.dataset.d] : ""); });
      const iv = $("td.iv", tr);
      if (e.rq5) iv.innerHTML = `<label class="ivl"><input type="checkbox" class="ivc" ${it.intervene ? "checked" : ""} ${it.has_patch ? "" : "disabled"}> 개입${it.has_patch ? "" : ' <span class="sm">(수정 구간 없음)</span>'}</label>`;
      else if (e.new) { tr.dataset.guard = "1"; iv.innerHTML = `<label class="ivl"><input type="checkbox" class="ivc" ${e.fix === "live" ? "checked" : ""}> 개입<span class="sm ivn"></span></label>`; }
      $$("select", tr).forEach((sel) => sel.addEventListener("change", () => enforceJ(tr)));
      enforceJ(tr);
    });
  }
  const fixOpts = e.new ? `<div class="queue-actions"><span class="small" style="margin:0">코드 개선</span>
      <label class="rad"><input type="radio" name="t4-fixr" value="record" ${e.fix !== "live" ? "checked" : ""}> G5 판정까지 (개입 없음)</label>
      <label class="rad"><input type="radio" name="t4-fixr" value="live" ${e.fix === "live" ? "checked" : ""} ${e.live_configured ? "" : "disabled"}> 라이브 실행 (시연용 사본 푸시 → SonarCloud 재분석)${e.live_configured ? (e.live_ready ? "" : ' <span class="badge warn">준비 확인 필요</span>') : ' <span class="badge">분석 미준비</span>'}</label></div>
    <div class="queue-actions" id="t4-patchopt"><span class="small" style="margin:0">수정안</span>
      <label class="rad"><input type="radio" name="t4-patch" value="llm" checked ${e.llm_ok ? "" : "disabled"}> 로컬 LLM 즉석 생성 (qwen3.5:9b · 이슈 행을 감싸는 함수/블록 구간 · 승인 후 푸시)${e.llm_ok ? "" : ' <span class="badge warn">Ollama 미연결</span>'}</label></div>` : e.rq5 ? `<div class="queue-actions"><span class="small" style="margin:0">코드 개선</span>
      <label class="rad"><input type="radio" name="t4-fixr" value="record" ${e.fix !== "live" ? "checked" : ""}> 기록 확인 (실험 커밋·분석 이력)</label>
      <label class="rad"><input type="radio" name="t4-fixr" value="live" ${e.fix === "live" ? "checked" : ""} ${e.live_configured ? "" : "disabled"}> 라이브 실행 (데모 저장소 푸시 → SonarCloud 재분석)${e.live_configured ? (e.live_ready ? "" : ' <span class="badge warn">준비 확인 필요</span>') : ' <span class="badge">미설정</span>'}</label></div>
    <div class="queue-actions" id="t4-patchopt"><span class="small" style="margin:0">수정안</span>
      <label class="rad"><input type="radio" name="t4-patch" value="verified" checked> 실험 검증 패치</label>
      <label class="rad"><input type="radio" name="t4-patch" value="llm" ${e.llm_ok ? "" : "disabled"}> 로컬 LLM 즉석 생성 (qwen3.5:9b, 승인 후 푸시)</label></div>` : "";
  $("#t4-queue").innerHTML = `<div class="final"><span class="badge th">검토 큐</span> ${esc(e.status)}
    ${recorded ? '<div class="small">기록 재생 중에는 당시의 판정·검토 결과가 표시됩니다.</div>' : `${fixOpts}
    <div class="queue-actions"><input type="text" id="t4-note" placeholder="검토 의견 (선택)">
      <button class="good" id="t4-ok">${issues.length ? (e.rq5 || e.new ? "판정·처방 승인 → 코드 개선" : "판정 저장 → 마침") : "확인 → 마침"}</button><button class="bad" id="t4-no">반려</button></div>`}</div>`;
  if (recorded) return;
  const toggle = () => { const live = ($("input[name=t4-fixr]:checked") || {}).value === "live"; const po = $("#t4-patchopt"); if (po) po.hidden = !live; };
  $$("input[name=t4-fixr]").forEach((r) => r.addEventListener("change", toggle)); toggle();
  $("#t4-ok").addEventListener("click", () => {
    const judgments = {}, intervene = [];
    $$("#t4-align tr[data-no]").forEach((tr) => {
      const j = {}; $$("select.pj", tr).forEach((s) => { if (s.value) j[s.dataset.d] = s.value; });
      if (Object.keys(j).length) judgments[tr.dataset.no] = j;
      const c = $("input.ivc", tr); if (c && c.checked) intervene.push(tr.dataset.key);
    });
    const fix = ($("input[name=t4-fixr]:checked") || {}).value || "record";
    const patch = ($("input[name=t4-patch]:checked") || {}).value || (e.new ? "llm" : "verified");
    if (fix === "live" && e.new) {
      const bad = $$("#t4-align tr[data-no]").filter((tr) => { const c = $("input.ivc", tr); if (!(c && c.checked)) return false; const j = judgments[tr.dataset.no] || {}; return !(j.P1 === "예" && j.P2 === "예" && j.P3 !== "예"); }).map((tr) => "#" + tr.dataset.no);
      if (bad.length) { alert("개입 대상은 처방이 성립한 이슈(P1 예 · P2 예 · P3 예 아님)여야 합니다. 판정을 확인하세요: " + bad.join(", ")); return; }
    }
    if (fix === "live" && !intervene.length) { alert("라이브 실행에는 개입 대상을 하나 이상 골라야 합니다 — 처방이 성립한 이슈가 없으면 'G5 판정까지' 로 마칩니다."); return; }
    post(`/api/run/${T4.run}/review`, { decision: "approve", note: $("#t4-note").value, pick: e.cand, data: { judgments, intervene, fix, patch } });
  });
  $("#t4-no").addEventListener("click", () => post(`/api/run/${T4.run}/review`, { decision: "reject", note: $("#t4-note").value }));
}
function renderMappingGate4(e, recorded) {
  const li = $('#t4-steps li[data-n="5"]'); if (li && !recorded) $(".tm", li).textContent = "정렬 확정 대기 ↓";
  const cat = e.catalog || [];
  const ruleOpt = (sel) => `<option value="">(없음)</option>` + cat.map((c) => `<option value="${esc(c.rule)}" ${c.rule === sel ? "selected" : ""}>${esc(c.rule)} · ${c.count}건 · ${esc(c.severity || "?")}</option>`).join("");
  const rows = (e.items || []).map((it) => `<tr data-no="${it.no}">
    <td><b>${esc(it.adr)}</b><br><span class="small" style="margin:0">${esc(it.title)}</span></td>
    <td class="dec"><div class="snip">${esc((it.decision || "").slice(0, 260))}</div></td>
    <td><span class="cat ${it.llm_label}">${esc(it.llm_label)}</span><div class="small" style="margin:0">${esc(it.llm_reason || "")}</div>${it.topic ? `<div class="small" style="margin:0">주제: ${esc(it.topic)}</div>` : ""}</td>
    <td>${recorded ? esc(it.final || it.llm_label) : `<select class="fin"><option value="DM" ${(it.final || it.llm_label) === "DM" ? "selected" : ""}>DM 직접</option><option value="IM" ${(it.final || it.llm_label) === "IM" ? "selected" : ""}>IM 간접</option><option value="AO" ${(it.final || it.llm_label) === "AO" ? "selected" : ""}>AO ADR 전용</option></select>`}</td>
    <td>${recorded ? esc(it.rule1 || "–") : `<select class="r1">${ruleOpt(it.rule1)}</select>`}${it.rules && it.rules.length > 1 ? `<div class="small" style="margin:0">후보 ${it.rules.slice(1).map(esc).join(", ")}</div>` : ""}</td>
    <td>${recorded ? "" : `<input type="text" class="cm" placeholder="검증 메모">`}</td></tr>`).join("");
  $("#t4-align").innerHTML = `<div class="small">정렬 초안 — 채택 ADR 항목 ${(e.items || []).length}개 · 후보 규칙은 SonarCloud 에 열린 규칙 ${cat.length}종 중에서 · 코드북(부록 2): 직접 대응 DM / 설계 원칙 수준 IM / 정적 분석 밖 AO · 경계 사례는 보수적으로 강등 <span class="badge">데모 실측 · LLM 초안 → 연구자 검증</span></div>
    <table class="mapt"><tr><th>항목</th><th>결정(요약)</th><th>LLM 초안</th><th>최종 분류</th><th>후보1 규칙</th><th>메모</th></tr>${rows}</table>`;
  $("#t4-queue").innerHTML = `<div class="final"><span class="badge th">검토 큐</span> ${esc(e.status)}
    ${recorded ? '<div class="small">기록 재생 중에는 당시의 확정 결과가 표시됩니다.</div>' : `<div class="queue-actions"><input type="text" id="t4-note" placeholder="검토 의견 (선택)">
      <button class="good" id="t4-ok">정렬 확정 → 사전 등록 기준 판정</button><button class="bad" id="t4-no">반려</button></div>`}</div>`;
  if (!recorded) setTimeout(() => $("#t4-align").scrollIntoView({ behavior: "smooth", block: "start" }), 300);
  if (recorded) return;
  $("#t4-ok").addEventListener("click", () => {
    const mapping = $$("#t4-align tr[data-no]").map((tr) => ({ no: +tr.dataset.no, final: $("select.fin", tr).value, rule1: $("select.r1", tr).value || null, comment: $("input.cm", tr).value }));
    post(`/api/run/${T4.run}/review`, { decision: "approve", note: $("#t4-note").value, pick: e.cand, data: { mapping } });
  });
  $("#t4-no").addEventListener("click", () => post(`/api/run/${T4.run}/review`, { decision: "reject", note: $("#t4-note").value }));
}
function renderReviewed4(e) {
  const ko = { approve: "승인", reject: "반려", timeout: "시간 초과", cancel: "중단" }[e.decision] || e.decision;
  const box = e.kind === "push" ? "#t4-pushq" : "#t4-queue";
  const d = e.data || {};
  const extra = e.kind === "judgment" && d.fix ? ` · 코드 개선 ${d.fix === "live" ? "라이브 (" + (d.patch === "llm" ? "LLM 즉석" : "검증 패치") + ")" : "기록 확인"}${d.intervene ? ` · 개입 ${d.intervene.length}건` : ""}` : "";
  if ($(box)) $(box).insertAdjacentHTML("beforeend", `<div class="small">${e.kind === "push" ? "푸시" : "검토"} 결과: <b>${ko}</b>${extra}${e.note ? ` · “${esc(e.note)}”` : ""}</div>`);
  $$(`${box} button, ${box} input, #t4-align select, #t4-align input`).forEach((b) => (b.disabled = true));
  if (e.kind === "judgment" && d.judgments) {
    Object.entries(d.judgments).forEach(([no, j]) => {
      const tr = $(`#t4-align tr[data-no="${no}"]`); if (!tr) return;
      $$("td.pc", tr).forEach((td) => { const v = j[td.dataset.d]; if (!$("select", td)) td.innerHTML = v === "예" && td.dataset.d === "P3" ? '<span class="yn bad">예</span>' : yn(v); });
    });
  }
}
function renderJudged4(e) {
  $("#t4-queue").insertAdjacentHTML("beforeend", `<div class="small">이번 판정 ${e.n}건 — “예”: P0 ${e.counts.P0} · P1 ${e.counts.P1} · P2 ${e.counts.P2} · P3 ${e.counts.P3}${e.counts.P3 ? ' <span class="ng">(오도 처방)</span>' : ""}</div>`);
}

// ── 라이브 코드 개선 ──
function liveLog(html) { $("#t4-commits").insertAdjacentHTML("beforeend", `<div class="small">${html}</div>`); }
function liveProgress(html) { let el = $("#t4-liveprog"); if (!el) { $("#t4-commits").insertAdjacentHTML("beforeend", '<div class="final" id="t4-liveprog"></div>'); el = $("#t4-liveprog"); } el.innerHTML = html; }
function renderLiveBefore(e) {
  $("#t4-commits").innerHTML = `<div class="flow"><span class="muted">${e.new ? "시연용 사본" : "데모 저장소"}</span><span class="node"><a class="ext" href="${esc(e.repo_url)}" target="_blank" rel="noopener">${esc(e.repo)}</a></span>
      <span class="arr">·</span><span class="node">기준선 분석 ${utc(e.analysis.date)} (${esc(e.analysis.revision)}) · B+C <b>${e.bc}</b></span>
      <span class="arr">·</span><a class="ext" href="${esc(e.sonar_url)}" target="_blank" rel="noopener">SonarCloud ${esc(e.sonar_key)}</a></div>
    <table class="t"><tr><th>#</th><th class="l">처방 대상 ${e.new ? "(이번 판정)" : "(사전 등록)"}</th><th class="l">규칙</th><th class="l">${e.new ? "SonarCloud 이슈 키" : "데모 프로젝트 이슈 키"}</th>${e.new ? "" : "<th>실험 결과</th>"}</tr>
    ${e.targets.map((t) => `<tr><td>${t.issue_no}</td><td class="l mono">${esc(t.file.split("/").slice(-1)[0])}:${t.line}</td><td class="l sm">${esc(t.rule)}</td>
      <td class="l mono">${t.live_key ? esc(t.live_key) + (t.live_line !== t.line ? ` (${t.live_line}행)` : "") : '<span class="ng">찾지 못함</span>'}</td>${e.new ? "" : `<td>${esc(t.recorded_verdict || "–")}</td>`}</tr>`).join("")}</table>
    <div id="t4-livechange"></div><div id="t4-pushq"></div>`;
}
function renderLiveWait(e) {
  const m = Math.floor((e.elapsed || 0) / 60), s = (e.elapsed || 0) % 60;
  const runs = (e.runs || []).map((r) => `${esc(r.name || "")} ${esc(r.status || "")}${r.conclusion ? "/" + esc(r.conclusion) : ""}`).join(", ");
  const html = `<span class="spin"></span> SonarCloud ${e.phase === "baseline" ? "기준선" : "재"}분석 대기 · 커밋 ${esc(e.sha)} · ${m}분 ${String(s).padStart(2, "0")}초${runs ? " · GitHub Actions: " + runs : ""}${e.note ? " · " + esc(e.note) : ""}`;
  if (e.phase === "baseline") liveProgress(html);
  else { let el = $("#t4-sonarwait"); if (!el) { $("#t4-sonar").innerHTML = '<div class="final" id="t4-sonarwait"></div>'; el = $("#t4-sonarwait"); } el.innerHTML = html; }
}
function renderLiveChange(e) {
  const el = $("#t4-livechange") || $("#t4-commits");
  const pr = $("#t4-liveprog"); if (pr) pr.remove();
  const src = e.source === "llm" ? `<span class="badge warn">로컬 LLM 즉석 수정안 · ${esc(e.model || "")}</span>` : '<span class="badge ok">실험 검증 패치</span>';
  const checks = Object.entries(e.checks || {}).map(([k, v]) => `<span class="badge ${v.ok ? "ok" : "warn"}">${esc(k.split("/").slice(-1)[0])}: ${esc(v.how)}</span>`).join(" ");
  const pats = (e.patches || []).map((x) => `<span class="badge th" data-tip="${esc(x.subject)}">${esc(x.file.slice(0, 4))}${x.prereq ? " (선행)" : ""}</span>`).join(" ");
  const spans = (e.spans || []).map((x) => `${esc(x.path.split("/").slice(-1)[0])} ${x.start}~${x.end}행${x.unchanged ? ' <span class="muted">(변경 없음 → 제외)</span>' : ""}`).join(", ");
  el.innerHTML = `<h3 class="mt">수정안 ${src} ${pats}</h3>
    <div class="small">${e.files.map((f) => `${esc(f.path)} <span class="ok">+${f.add}</span> <span class="ng">−${f.del}</span>`).join(" · ")} ${checks}${spans ? `<br>수정 범위(이슈 행을 감싸는 함수/블록): ${spans}` : ""}</div>
    <pre class="diff">${colorDiff(e.diff || "")}</pre>
    <details><summary class="sm" style="cursor:pointer">커밋 메시지</summary><pre class="msg">${esc(e.message)}</pre></details>`;
}
function renderPushGate4(e, recorded) {
  const li = $('#t4-steps li[data-n="6"]'); if (li && !recorded) $(".tm", li).textContent = "푸시 승인 대기 ↓";
  const box = $("#t4-pushq") || $("#t4-commits");
  box.innerHTML = `<div class="final"><span class="badge th">검토 큐</span> ${esc(e.status)}
    ${recorded ? "" : `<div class="queue-actions"><input type="text" id="t4-pnote" placeholder="의견 (선택)">
      <button class="good" id="t4-pok">GitHub 푸시 → SonarCloud 재분석</button><button class="bad" id="t4-pno">취소</button></div>`}</div>`;
  if (recorded) return;
  setTimeout(() => box.scrollIntoView({ behavior: "smooth", block: "center" }), 300);
  $("#t4-pok").addEventListener("click", () => post(`/api/run/${T4.run}/review`, { decision: "approve", note: $("#t4-pnote").value }));
  $("#t4-pno").addEventListener("click", () => post(`/api/run/${T4.run}/review`, { decision: "reject", note: $("#t4-pnote").value }));
}
function renderLivePushed(e) {
  T4.live.sha = e.sha;
  liveLog(`<span class="ok">푸시 완료</span> — <a class="mono" href="${esc(e.url)}" target="_blank" rel="noopener">${esc(short(e.sha))}</a> (${esc(e.repo)} main, ${utc(e.at)}) · SonarCloud 재분석을 기다립니다`);
}
function renderLiveTimeout(e, recorded) {
  $("#t4-sonar").innerHTML = `<div class="final"><span class="badge warn">분석 대기 시간 초과</span> ${esc(e.msg)}
    ${recorded ? "" : `<div class="queue-actions"><button id="t4-recheck">결과 다시 확인</button></div>`}</div>`;
  if (!recorded) $("#t4-recheck").addEventListener("click", liveRecheck);
}
async function liveRecheck() {
  const rid = T4.run || T4.lastRun; if (!rid) return;
  try {
    const r = await api("/api/gh/live/result?run_id=" + encodeURIComponent(rid));
    if (!r.ready) { alert("아직 분석이 끝나지 않았습니다. 잠시 뒤 다시 확인하세요."); return; }
    renderLiveResult(r);
  } catch (e) { alert("확인 실패: " + e.message); }
}
function renderLiveResult(e) {
  const rows = e.targets.map((t) => `<tr class="${t.resolved ? "" : "hl"}"><td>${t.issue_no}</td><td class="l mono">${esc(t.file.split("/").slice(-1)[0])}:${t.line}</td>
    <td class="l mono">${esc(t.live_key || "–")}</td><td>${t.resolved ? '<span class="ok">해소</span>' : '<span class="ng">미해소</span>'}</td>
    <td class="l sm">${esc(t.status || "–")}${t.resolution ? " · " + esc(t.resolution) : ""}</td>${(T4.meta && T4.meta.new) ? "" : `<td>${esc(t.recorded_verdict || "–")}</td>`}</tr>`).join("");
  const isNew = !!(T4.meta && T4.meta.new);
  const same = e.targets.every((t) => (t.resolved ? "해소" : "미해소") === (t.recorded_verdict === "해소" ? "해소" : "미해소"));
  const nl = (xs) => xs.length ? xs.map((i) => `${esc(i.rule)} ${esc(i.file.split("/").slice(-1)[0])}:${i.line ?? "–"}`).join(", ") : "0";
  $("#t4-sonar").innerHTML = `
    <div class="tiles" style="grid-template-columns:repeat(4,1fr)">
      <div class="tile"><div class="k">처방 대상 해소 (라이브)</div><div class="v">${e.resolved}/${e.n}</div>${isNew ? '<span class="badge">데모 실측 · 비교 기록 없음</span>' : `<span class="badge ${same ? "ok" : "warn"}">${same ? "실험 결과와 같음" : "실험 결과와 다름"}</span>`}</div>
      <div class="tile"><div class="k">BLOCKER+CRITICAL (${isNew ? "시연용 사본" : "데모 프로젝트"})</div><div class="v">${e.bc_before} → ${e.bc_after}</div><span class="small" style="margin:0">기준선 분석 → 이번 분석</span></div>
      <div class="tile"><div class="k">신규 B+C 유입</div><div class="v">${e.new_in.length + e.new_out.length}</div><span class="small" style="margin:0" data-tip="변경 파일 안: ${esc(nl(e.new_in))}\n밖: ${esc(nl(e.new_out))}">안 ${e.new_in.length} · 밖 ${e.new_out.length}</span></div>
      <div class="tile"><div class="k">이번 분석</div><div class="v" style="font-size:1rem">${utc(e.analysis.date)}</div><span class="small" style="margin:0">커밋 ${esc(e.analysis.revision)}</span></div></div>
    <table class="t"><tr><th>#</th><th class="l">위치</th><th class="l">${isNew ? "이슈 키" : "데모 이슈 키"}</th><th>라이브 결과</th><th class="l">SonarCloud 상태</th>${isNew ? "" : "<th>실험 결과</th>"}</tr>${rows}</table>
    <div class="small"><a class="ext" href="${esc(e.commit_url)}" target="_blank" rel="noopener">커밋</a> · <a class="ext" href="${esc(e.sonar_url)}" target="_blank" rel="noopener">SonarCloud 해소 이슈</a>
      · 다음 시연 전 ‘원상 복구’로 기준선에 되돌리세요 (다음 라이브 실행 시작 때도 자동으로 되돌림)</div>
    <div class="queue-actions"><button id="t4-restore2">원상 복구 (기준선 tree 로 되돌림 커밋)</button></div>`;
  $("#t4-restore2").addEventListener("click", async () => { $("#t4-restore2").disabled = true; await liveRestore(); });
  setTimeout(() => $("#t4-sonar").closest(".card").scrollIntoView({ behavior: "smooth", block: "start" }), 200);
}

function colorDiff(t) {
  return t.split("\n").map((l) => {
    const c = l.startsWith("@@") ? "h" : l.startsWith("+") && !l.startsWith("+++") ? "a" : l.startsWith("-") && !l.startsWith("---") ? "d" : "";
    return c ? `<span class="${c}">${esc(l)}</span>` : esc(l);
  }).join("\n");
}

function renderCommits4(e) {
  const p = e.project, b = e.branches;
  const cs = e.commits.map((c) => {
    const title = c.title.replace(/^RQ5\s+/, "");
    const add = c.stats ? c.stats.additions : null, del = c.stats ? c.stats.deletions : null;
    const files = c.files.length ? c.files.map((x) => esc(x.filename)).join(", ") : esc((c.patch_stat || "").split("\n")[0]);
    const diff = c.files.length ? c.files.map((x) => `<b>${esc(x.filename)}</b> +${x.additions} −${x.deletions}\n${colorDiff(x.patch)}`).join("\n\n") : colorDiff(c.patch_diff || "");
    return `<div class="commit"><div class="hd"><a class="sha ext" href="${esc(c.html_url)}" target="_blank" rel="noopener">${esc(c.sha7)}</a> <span>${esc(title)}</span> ${srcBadge(c.source, c.fetched_at)}</div>
      <div class="small">${esc(c.author || "")} · ${utc(c.date)}${add !== null ? ` · <span class="ok">+${add}</span> <span class="ng">−${del}</span>` : ""} · ${files}</div>
      <div class="issues">${c.issues.map((i) => `<span class="badge th">#${i.issue_no} ${esc(i.file.split("/").slice(-1)[0])}:${i.line}${i.complexity ? " · 복잡도 " + i.complexity : ""}</span>`).join("")}
        <span class="badge ${c.checks.issue_keys_in_title ? "ok" : "warn"}">제목에 사전 등록 issue key ${c.checks.issue_keys_in_title ? "✓" : "✗"}</span>
        <span class="badge ${c.checks.t_item_in_title ? "ok" : "warn"}">T팔 ADR 인용 ${c.checks.t_item_in_title ? "✓" : "✗"}</span></div>
      <details><summary>커밋 메시지 · 변경 내용</summary><pre class="msg">${esc(c.message)}</pre><pre class="diff">${diff}</pre></details></div>`;
  }).join("");
  const nc = e.not_committed.map((t) => `<div class="commit"><div class="hd"><b>#${t.issue_no} ${esc(t.file.split("/").slice(-1)[0])}:${t.line}</b> <span class="badge warn">수정하지 않음</span></div><div class="small">${esc(t.note || "")}</div></div>`).join("");
  $("#t4-commits").innerHTML = `<div class="flow"><span class="muted">분석 브랜치</span><span class="node">rq5/baseline ${ghLink(p, b.baseline)}</span><span class="arr">→</span>
      <span class="node">rq5/intervention ${ghLink(p, b.intervention)}</span><span class="arr">→</span><span class="node">되돌림 ${ghLink(p, b.revert)}</span>
      <span class="small" style="display:inline">측정 후 원 코드로 복원 (부록 7 RQ5 개입 실행 기록)</span></div>${cs}${nc}
    <div class="small">커밋 ${e.commits.length}개 · 개입 대상 ${e.commits.reduce((a, c) => a + c.issues.length, 0)}건 · 모든 커밋은 연구자 검토·승인 후 반영 (부록 9)</div>`;
}

function sonarChart(rows, p) {
  const pts = rows.filter((r) => r.bc !== null && r.bc !== undefined);
  if (!pts.length) return null;
  const W = 640, H = 210, L = 84, R = 84, T = 26, B = 58;
  const vals = pts.map((r) => r.bc), hi = Math.max(...vals), lo = Math.min(...vals);
  const pad = Math.max(2, (hi - lo) * 0.4), y0 = Math.max(0, lo - pad), y1 = hi + pad;
  const x = (i) => L + (pts.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (pts.length - 1));
  const y = (v) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img", "aria-label": "BLOCKER+CRITICAL 분석 이력" });
  for (let i = 0; i <= 3; i++) { const v = y0 + ((y1 - y0) * i) / 3; s.append(svg("line", { x1: 40, x2: W - 10, y1: y(v), y2: y(v), class: "gd" })); s.append(svg("text", { x: 34, y: y(v) + 4, "text-anchor": "end" }, Math.round(v))); }
  s.append(svg("text", { x: 40, y: 14 }, "BLOCKER + CRITICAL (미해결)"));
  s.append(svg("polyline", { points: pts.map((r, i) => `${x(i)},${y(r.bc)}`).join(" "), fill: "none", stroke: css("--text-3"), "stroke-width": 1.5, "stroke-dasharray": "4 3" }));
  pts.forEach((r, i) => {
    const col = css(ROLE_COL[r.role]);
    s.append(svg("circle", { cx: x(i), cy: y(r.bc), r: r.role === "intervention" ? 8 : 6, fill: col, stroke: css("--surface"), "stroke-width": 2,
      "data-tip": `${r.label}\n${utc(r.date)} · ${r.revision}\nBLOCKER ${r.blocker_violations} + CRITICAL ${r.critical_violations} = ${r.bc}` }));
    s.append(svg("text", { x: x(i), y: y(r.bc) - 12, "text-anchor": "middle", class: "lbl" }, String(r.bc)));
    s.append(svg("text", { x: x(i), y: H - B + 18, "text-anchor": "middle", class: "lbl" }, r.label.split(" (")[0]));
    s.append(svg("text", { x: x(i), y: H - B + 34, "text-anchor": "middle" }, `${r.date.slice(5, 10)} ${r.date.slice(11, 16)} · ${r.revision}`));
  });
  return s;
}

function renderSonar4(e) {
  const p = e.project, c = e.components, s = e.summary;
  const ni = (e.new_issues[0] || {}).new_BC_total;
  const srcs = Object.entries(e.sources).map(([k, v]) => `${{ analyses: "분석 이력", history: "지표 이력", issues: "이슈 상태", qualitygate: "게이트" }[k]} ${srcBadge(v[0], v[1])}`).join(" · ");
  const rows = e.analyses.map((r) => `<tr class="${r.role === "intervention" ? "hl" : ""}"><td>${utc(r.date)}</td><td class="l">${ghLink(p, r.revision)}</td>
    <td class="l"><i style="display:inline-block;width:10px;height:10px;border-radius:50%;background:var(${ROLE_COL[r.role]});margin-right:5px"></i>${esc(r.label)}</td>
    <td><b>${r.bc ?? "–"}</b></td><td>${r.blocker_violations ?? "–"}</td><td>${r.critical_violations ?? "–"}</td><td>${r.violations ?? "–"}</td><td>${r.cognitive_complexity ?? "–"}</td></tr>`).join("");
  const hasRevert = e.analyses.some((r) => r.role === "revert");
  const ivRow = e.analyses.find((r) => r.role === "intervention");
  const nowTxt = (t) => {
    if (!t.now) return '<span class="muted">조회 없음</span>';
    const st = t.now.status === "CLOSED" ? `<span class="ok">CLOSED</span>${t.now.resolution ? " · " + esc(t.now.resolution) : ""}` : `<span>${esc(t.now.status)}</span>`;
    return `${st} <span class="sm">${esc((t.now.updated || "").slice(5, 16).replace("T", " "))}</span>`;
  };
  const its = e.issues.filter((t) => t.kind === "개입").map((t) => `<tr><td>${t.issue_no}</td>
    <td class="l mono"><a href="https://sonarcloud.io/project/issues?id=rgkim-hsu_${encodeURIComponent(p)}&open=${esc(t.issue_key)}" target="_blank" rel="noopener">${esc(t.issue_key)}</a></td>
    <td class="l mono">${esc(t.file.split("/").slice(-1)[0])}:${t.line}</td><td>${t.complexity ?? "–"}</td>
    <td>${t.before} → ${t.after}</td><td>${t.verdict === "해소" ? '<span class="ok">해소</span>' : `<span class="ng">${esc(t.verdict)}</span>`}</td>
    <td class="l">${t.commit ? ghLink(p, t.commit, t.commit) : "—"}</td><td class="l">${nowTxt(t)}</td></tr>`).join("");
  const anyOpen = e.issues.some((t) => t.kind === "개입" && t.now && t.now.status !== "CLOSED");
  const note = hasRevert
    ? `현재 상태가 OPEN 인 것은 측정 후 되돌림 커밋으로 원 코드를 복원했고 그 분석에서 이슈가 다시 열렸기 때문이다. 개입 효과는 개입 분석${ivRow ? `(${utc(ivRow.date)})` : ""}과 기준선 분석의 비교로 판정한다.`
    : `이 프로젝트는 되돌림 커밋 이후 SonarCloud 분석이 실행되지 않아, 개입 분석${ivRow ? `(${utc(ivRow.date)})` : ""}에서 FIXED 로 닫힌 상태가 그대로 남아 있다.`;
  $("#t4-sonar").innerHTML = `
    <div class="tiles" style="grid-template-columns:repeat(5,1fr)">
      <div class="tile"><div class="k">BLOCKER+CRITICAL (프로젝트)</div><div class="v">${e.bc_before ?? "–"} → ${e.bc_after ?? "–"}</div>${e.bc_match ? '<span class="badge ok">논문 수치와 일치</span>' : `<span class="badge warn">논문 ${e.bc_thesis[0]}→${e.bc_thesis[1]}</span>`}</div>
      <div class="tile"><div class="k">대상 이슈 해소</div><div class="v">${s.resolved}/${s.intervened}</div><span class="small" style="margin:0">정렬 이슈 ${s.targets}건(처방 판정 H8) 중 사전 등록 개입 ${s.intervened}건(H7)</span></div>
      <div class="tile"><div class="k">신규 B+C 유입</div><div class="v">${ni ?? "–"}</div><span class="small" style="margin:0">변경 파일 안·밖</span></div>
      <div class="tile"><div class="k">대상 컴포넌트 Issues/KLOC</div><div class="v">${c.before.toFixed(2)} → ${c.after.toFixed(2)}</div><span class="small" style="margin:0">${c.components.length}개 · 표 5-17</span></div>
      <div class="tile"><div class="k">Quality Gate</div><div class="v">${esc(c.qg_before)} → ${esc(c.qg_after)}</div><span class="small" style="margin:0">현재 ${esc(e.qualitygate_now || "–")}</span></div></div>
    <div class="grid2 r12" style="gap:14px">
      <div><div id="t4-chart"></div>
        <table class="t"><tr><th>분석 시각</th><th class="l">커밋</th><th class="l">구분</th><th>B+C</th><th>BLOCKER</th><th>CRITICAL</th><th>전체 이슈</th><th>인지 복잡도 합</th></tr>${rows}</table>
        ${e.analyses_fallback ? `<div class="small"><b>분석 이력·지표 이력: 고정 수집본으로 대체</b> — 현재 SonarCloud 응답에 실험 시점(기준선·개입)의 분석이 없어${e.sources.analyses && e.sources.analyses[1] ? " " + utc(e.sources.analyses[1]) + " 에 받아 둔" : ""} 수집본을 표시합니다. 값은 수집본 그대로이며 새로 만든 값이 아닙니다.</div>` : ""}
        <div class="small">${srcs} · <a class="ext" href="${esc(e.dashboard)}" target="_blank" rel="noopener">SonarCloud 대시보드</a> · <a class="ext" href="${esc(e.issues_url)}" target="_blank" rel="noopener">개입 대상 이슈</a></div></div>
      <div><table class="t"><tr><th>#</th><th class="l">이슈 키</th><th class="l">위치</th><th>복잡도</th><th>전→후</th><th>판정</th><th class="l">커밋</th><th class="l">현재 상태</th></tr>${its}</table>
        <div class="small">전→후·판정: 기준선·개입 분석의 이슈 대조 기록 (표 5-16) · 현재 상태: SonarCloud 이슈 API</div>
        <div class="final">${note}</div></div></div>`;
  const ch = sonarChart(e.analyses, p);
  if (ch) $("#t4-chart").append(ch);
  setTimeout(() => $("#t4-sonar").closest(".card").scrollIntoView({ behavior: "smooth", block: "start" }), 200);
}

function renderNetLog(log) {
  if (!log || !log.length) return;
  const n = (s) => log.filter((l) => l.source === s).length;
  const errs = [...new Set(log.filter((l) => l.error).map((l) => l.error))];
  $("#t4-netlog").innerHTML = `공개 API 조회 ${log.length}건 — 실시간 ${n("live")} · 캐시 ${n("cache")} · 수집본 ${n("snapshot")}${n("none") ? " · 실패 " + n("none") : ""}` +
    (errs.length ? ` <span data-tip="${esc(errs.join("\n"))}">(오류 ${errs.length}종: ${esc(errs[0])}${errs.length > 1 ? " …" : ""})</span>` : "");
}

// ── 시작 ──────────────────────────────────────────────────────────
(async () => {
  initGenBars();
  await refreshStatus();
  setInterval(refreshStatus, 8000);
  const m = location.hash.match(/#t(\d)/);
  showTab(m ? m[1] : "0");
})();
