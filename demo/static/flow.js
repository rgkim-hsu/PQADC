/* 단계 진행 배치 (2026-11-21): 화면 배치만 다룬다. 판정 로직과 이벤트 처리는 app.js 그대로이며,
   이 파일은 단계 표시(#tN-steps li 의 run·done 표시)를 지켜보고 단계 영역을 펼치거나 접는다. */
"use strict";
(function () {
  const q = (s, r = document) => r.querySelector(s);
  const qa = (s, r = document) => [...r.querySelectorAll(s)];
  const txt = (el, n = 110) => { if (!el) return ""; const t = el.textContent.replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n) + "…" : t; };
  // 단계별 한 줄 요약의 출처
  const SUM = {
    t0: {
      0: () => { const d = q("#t0-doc"), m = q("#t0-model"), md = q("#t0-mode button.on"); return [d && d.selectedOptions[0] ? txt(d.selectedOptions[0], 60) : "", m && m.selectedOptions[0] ? m.selectedOptions[0].textContent : "", md ? md.textContent : ""].filter(Boolean).join(" · "); },
      1: () => txt(q("#t0-input dl.kv dd")), 2: () => { const s = qa("#t0-ctxbox .small"); return txt(s[0], 70) + (s.length > 1 ? " · " + txt(s[s.length - 1], 40) : ""); },
      3: () => { const n = qa("#t0-ctabs button").length; return n ? `후보 ${n}개 · ${txt(q("#t0-genmeta"), 80)}` : ""; },
      4: () => txt(q("#t0-final")) || txt(q("#t0-declog li:last-child")), 5: () => txt(q("#t0-sem > div")),
      6: () => txt(q("#t0-queue .final")) || txt(q("#t0-queue > div")), 7: () => txt(q("#t0-saved .final")),
    },
    t4: {
      "-1": () => "RQ5 기록 결과 요약, 프로젝트 연계표",
      0: () => { const d = q("#t4-proj"), md = q("#t4-mode button.on"), fx = q("#t4-fix button.on"); return [d && d.selectedOptions[0] ? txt(d.selectedOptions[0], 60) : "", md ? md.textContent : "", fx ? "코드 개선 " + fx.textContent : ""].filter(Boolean).join(" · "); },
      1: () => txt(q("#t4-repo")), 2: () => { const n = qa("#t4-ctabs button").length; return n ? `후보 ${n}개 · ${txt(q("#t4-genmeta"), 80)}` : ""; },
      3: () => txt(q("#t4-final")) || txt(q("#t4-declog li:last-child")), 4: () => txt(q("#t4-sem > div")),
      5: () => txt(q("#t4-queue .final")) || txt(q("#t4-align > div")), 6: () => txt(q("#t4-commits")), 7: () => txt(q("#t4-sonar")),
    },
  };
  const LOOP = { t0: [3, 4], t4: [2, 3] };
  function setup(flow) {
    const pfx = flow.dataset.pfx, steps = q(`#${pfx}-steps`), stages = qa(".stage", flow);
    const byN = (n) => stages.find((s) => s.dataset.n === String(n));
    const st = { pinned: new Set(), last: 0, running: false };
    const open = (s, on) => { if (s) s.classList.toggle("open", on); };
    function summarize() {
      stages.forEach((s) => {
        const fn = (SUM[pfx] || {})[s.dataset.n]; const el = q(".ssum", s); if (!fn || !el) return;
        let t = ""; try { t = fn() || ""; } catch (e) { t = ""; }
        const li = q(`li[data-n="${s.dataset.n}"] .tm`, steps); const tm = li ? li.textContent.trim() : "";
        if (s.classList.contains("pending") && +s.dataset.n > 0) t = "";
        el.textContent = [tm, t].filter(Boolean).join(" · ");
      });
      if (pfx === "t0") { const n = qa("#t0-ctabs button").length; const lc = q("#t0-loop"); if (lc) lc.textContent = n > 1 ? `후보 ${n}개째` : ""; }
    }
    function sync() {
      const lis = qa("li", steps); if (!lis.length) return;
      const running = lis.filter((l) => l.classList.contains("run")).map((l) => +l.dataset.n);
      const touched = lis.some((l) => l.classList.contains("run") || l.classList.contains("done"));
      const cur = running.length ? Math.max(...running) : 0;
      stages.forEach((s) => {
        const n = +s.dataset.n; if (n <= 0) return;
        const li = lis.find((l) => +l.dataset.n === n); if (!li) return;
        const run = li.classList.contains("run"), done = li.classList.contains("done");
        s.classList.toggle("run", run); s.classList.toggle("done", done && !run); s.classList.toggle("pending", !run && !done);
      });
      if (touched && !st.running) { st.running = true; stages.filter((s) => +s.dataset.n <= 0).forEach((s) => { if (!st.pinned.has(s)) open(s, false); }); }
      if (cur && cur !== st.last) {
        const loop = LOOP[pfx] || [];
        stages.forEach((s) => {
          const n = +s.dataset.n; if (n <= 0 || st.pinned.has(s)) return;
          if (n === cur) open(s, true);
          else if (loop.includes(n) && loop.includes(cur)) open(s, true);       // 통제 루프 안에서는 두 단계를 함께 편다
          else if (n < cur) open(s, false);                                      // 지나온 단계는 한 줄로 접는다
        });
        const tgt = byN(cur);
        if (tgt && !document.body.classList.contains("flow-all")) {
          const r = tgt.getBoundingClientRect();
          if (r.top < 0 || r.top > window.innerHeight * 0.55) tgt.scrollIntoView({ behavior: "smooth", block: "start" });
        }
        st.last = cur;
      }
      if (!running.length && touched) {   // 끝났거나 사람을 기다리는 중: 마지막으로 내용이 채워진 단계를 편다
        const doneN = lis.filter((l) => l.classList.contains("done")).map((l) => +l.dataset.n);
        const lastDone = doneN.length ? Math.max(...doneN) : 0; const s = byN(lastDone); if (s && !st.pinned.has(s)) open(s, true);
      }
      lis.forEach((l) => l.classList.toggle("cur", +l.dataset.n === cur));
      summarize();
    }
    function onReset() {   // app.js 가 단계 표시를 새로 그리면(새 실행) 처음 상태로 돌린다
      st.pinned.clear(); st.last = 0; st.running = false;
      stages.forEach((s) => { const n = +s.dataset.n; s.classList.remove("run", "done"); if (n > 0) { s.classList.add("pending"); open(s, false); } else open(s, true); });
      if (pfx === "t0") { const c = q("#t0-ctxbox"); if (c) c.innerHTML = '<span class="muted">실행하면 검색 컨텍스트가 표시됩니다.</span>'; const sv = q("#t0-saved"); if (sv) sv.innerHTML = '<span class="muted">검토가 끝나면 저장 위치와 파일이 표시됩니다.</span>'; }
      qa("li", steps).forEach((l) => l.addEventListener("click", () => { const s = byN(l.dataset.n); if (s) { open(s, true); st.pinned.add(s); s.scrollIntoView({ behavior: "smooth", block: "start" }); } }));
      summarize();
    }
    new MutationObserver((ms) => { if (ms.some((m) => m.type === "childList" && m.target === steps)) onReset(); sync(); })
      .observe(steps, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"], characterData: true });
    stages.forEach((s) => q(".stagehead", s).addEventListener("click", (ev) => { if (ev.target.closest("button,select,input,a,label")) return; s.classList.toggle("open"); st.pinned.add(s); }));
    let tm = null; new MutationObserver(() => { clearTimeout(tm); tm = setTimeout(summarize, 150); }).observe(q(".flowmain", flow), { childList: true, subtree: true, characterData: true });
    q(".flowall", flow).addEventListener("click", (e) => { const on = document.body.classList.toggle("flow-all"); qa(".flowall").forEach((b) => (b.textContent = on ? "단계별로 접기" : "모두 펼치기")); });
    qa("select", flow).forEach((el) => el.addEventListener("change", () => setTimeout(summarize, 50)));
    onReset(); sync();
  }
  // 탭 1: 컨텍스트(2단계)와 확정(7단계)을 제 단계 영역으로 옮긴다. app.js 는 1단계와 6단계 영역에 함께 그린다.
  function relocate() {
    const inp = q("#t0-input"), box = q("#t0-ctxbox");
    if (inp && box) new MutationObserver(() => { const c = q("#t0-ctx", inp); if (c) { box.innerHTML = ""; box.classList.remove("muted"); box.appendChild(c); } }).observe(inp, { childList: true, subtree: true });
    const qu = q("#t0-queue"), sv = q("#t0-saved");
    if (qu && sv) new MutationObserver(() => { qa(".final", qu).forEach((f) => { if (q(".files", f)) { sv.innerHTML = ""; sv.classList.remove("muted"); sv.appendChild(f); } }); }).observe(qu, { childList: true });
  }
  function init() { relocate(); qa(".flow").forEach(setup); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
