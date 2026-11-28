/* TLDRGraph Multi-Flow Visualizer — Zero-CDN Standalone Application */
(function () {
  "use strict";

  const DATA = window.__TLDRGRAPH_DATA__ || { subsystems: [], layers: [], modules: [], edges: [], flows: [], stats: {} };
  const LAYERS = window.__TLDRGRAPH_LAYERS__ || DATA.layers || [];

  const layerById = new Map(LAYERS.map((l) => [l.id, l]));
  const subById = new Map((DATA.subsystems || []).map((s) => [s.id, s]));
  const modByFile = new Map((DATA.modules || []).map((m) => [m.file, m]));
  const flowById = new Map((DATA.flows || []).map((f) => [f.id, f]));
  const liveFileCache = new Map();

  const state = {
    view: "flows",
    activeFlowId: (DATA.flows && DATA.flows[0] && DATA.flows[0].id) || null,
    activeStepIdx: 0,
    orient: "LR",
    flowFilter: "",
    flowSubFilter: "all",
    archScope: (DATA.subsystems || []).length > 1 ? "__overview__" : ((DATA.subsystems[0] && DATA.subsystems[0].id) || "all"),
    archFilter: "",
    expandedLanes: new Set(),
    spotlightFile: null,
    fileFilter: "",
    fileSubFilter: "all",
    selectedFile: (DATA.flows && DATA.flows[0] && DATA.flows[0].steps[0] && DATA.flows[0].steps[0].file) || (DATA.modules[0] && DATA.modules[0].file) || null,
    highlightStart: 0,
    highlightEnd: 0,
    stepNote: "",
    panX: 36,
    panY: 36,
    scale: 1,
    canvasW: 1200,
    canvasH: 700,
  };

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function basename(p) {
    const parts = String(p || "").split("/");
    return parts[parts.length - 1] || p;
  }

  function editorHref(relFile, line) {
    const root = String(DATA.root || "").replace(/\/+$/, "");
    const cleanRel = String(relFile || "").replace(/^\/+/, "");
    const ln = line && line > 0 ? ":" + line : ":1";
    return "vscode://file" + root + "/" + cleanRel + ln;
  }

  async function fetchFullSource(relFile) {
    if (liveFileCache.has(relFile)) return liveFileCache.get(relFile);
    if (window.location.protocol === "file:") return null;
    try {
      const res = await fetch("/__api/file?path=" + encodeURIComponent(relFile));
      if (!res.ok) return null;
      const payload = await res.json();
      if (payload && typeof payload.content === "string") {
        liveFileCache.set(relFile, payload.content);
        return payload.content;
      }
    } catch (_) {
      return null;
    }
    return null;
  }

  /* ---------- Header & View Switching ---------- */
  function initHeader() {
    document.getElementById("repoTitle").textContent = DATA.repo_name || "Repository";
    const st = DATA.stats || {};
    document.getElementById("repoStats").textContent =
      (st.total_flows || 0) + " separate flows · " +
      (st.total_subsystems || 0) + " subsystems · " +
      (st.total_modules || 0) + " files · " +
      (st.total_edges || 0) + " links";
    document.getElementById("specBadge").textContent = DATA.has_architecture_spec ? "Curated Spec" : "Auto-Mapped";
    document.getElementById("countFlows").textContent = String((DATA.flows || []).length);
    document.getElementById("countSubs").textContent = String((DATA.subsystems || []).length);
    document.getElementById("countFiles").textContent = String((DATA.modules || []).length);

    const subOpts = ['<option value="all">All Subsystems</option>']
      .concat((DATA.subsystems || []).map((s) => '<option value="' + esc(s.id) + '">' + esc(s.name) + " (" + s.module_count + ")</option>"))
      .join("");
    document.getElementById("flowSubsystemSelect").innerHTML = subOpts;
    document.getElementById("fileSubsystemSelect").innerHTML = subOpts;

    document.querySelectorAll(".main-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    document.getElementById("themeToggleBtn").addEventListener("click", () => {
      const html = document.documentElement;
      const next = html.getAttribute("data-theme") === "light" ? "dark" : "light";
      html.setAttribute("data-theme", next);
      document.getElementById("themeIcon").textContent = next === "light" ? "☾" : "☀";
    });
  }

  function switchView(view) {
    state.view = view;
    document.querySelectorAll(".main-tab").forEach((b) => {
      const active = b.dataset.view === view;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.getElementById("view-flows").hidden = view !== "flows";
    document.getElementById("view-arch").hidden = view !== "arch";
    document.getElementById("view-files").hidden = view !== "files";
    document.getElementById("rightInspector").classList.toggle("collapsed", view === "files");

    if (view === "flows") {
      renderFlowRail();
      renderActiveFlow(true);
    } else if (view === "arch") {
      renderArchScopeBar();
      renderArchBody();
    } else if (view === "files") {
      renderFileTree();
      renderFullFileStage();
    }
  }

  /* ---------- VIEW 1: FLOWS (Separate Layered DAG per Journey) ---------- */
  function getFilteredFlows() {
    const q = state.flowFilter.trim().toLowerCase();
    return (DATA.flows || []).filter((f) => {
      if (state.flowSubFilter !== "all" && f.subsystem_id !== state.flowSubFilter) return false;
      if (!q) return true;
      const hay = (f.title + " " + f.summary + " " + f.steps.map((s) => s.title + " " + s.file + " " + s.symbol).join(" ")).toLowerCase();
      return hay.includes(q);
    });
  }

  function renderFlowRail() {
    const listEl = document.getElementById("flowList");
    const filtered = getFilteredFlows();
    if (!filtered.length) {
      listEl.innerHTML = '<p style="padding:14px;color:var(--text-muted)">No matching execution flows.</p>';
      return;
    }

    const bySub = new Map();
    filtered.forEach((fl) => {
      const sid = fl.subsystem_id || "core";
      if (!bySub.has(sid)) bySub.set(sid, []);
      bySub.get(sid).push(fl);
    });

    const chunks = [];
    bySub.forEach((flows, sid) => {
      const sub = subById.get(sid);
      chunks.push(
        '<div class="rail-group-label"><span>' + esc(sub ? sub.name : sid) + "</span><span>" + flows.length + "</span></div>"
      );
      flows.forEach((fl) => {
        const active = fl.id === state.activeFlowId ? " active" : "";
        chunks.push(
          '<button type="button" class="flow-item' + active + '" data-flow-id="' + esc(fl.id) + '">' +
            '<div class="flow-item-top">' +
              '<span class="flow-item-title">' + esc(fl.title) + "</span>" +
              '<span class="flow-item-steps">' + fl.steps.length + " steps</span>" +
            "</div>" +
            '<div class="flow-item-desc">' + esc(fl.summary) + "</div>" +
          "</button>"
        );
      });
    });
    listEl.innerHTML = chunks.join("");
    listEl.querySelectorAll(".flow-item").forEach((el) => {
      el.addEventListener("click", () => {
        state.activeFlowId = el.dataset.flowId;
        state.activeStepIdx = 0;
        renderFlowRail();
        renderActiveFlow(true);
      });
    });
  }

  function computeDagLayout(flow, orient) {
    const steps = flow.steps || [];
    const edges = flow.edges || [];
    const idxById = new Map(steps.map((s, i) => [s.id, i]));
    const rank = new Array(steps.length).fill(0);

    for (let pass = 0; pass < steps.length; pass++) {
      edges.forEach((e) => {
        const u = idxById.get(e.from);
        const v = idxById.get(e.to);
        if (u != null && v != null && u < v && rank[v] < rank[u] + 1) {
          rank[v] = rank[u] + 1;
        }
      });
    }
    if (edges.length === 0) {
      steps.forEach((_, i) => { rank[i] = i; });
    }

    const buckets = new Map();
    steps.forEach((st, i) => {
      const r = rank[i];
      if (!buckets.has(r)) buckets.set(r, []);
      buckets.get(r).push(st);
    });

    const cardW = 276;
    const cardH = 156;
    const gapMain = orient === "LR" ? 72 : 64;
    const gapCross = 42;
    const positions = new Map();
    let maxX = 380;
    let maxY = 280;

    const orderedRanks = Array.from(buckets.keys()).sort((a, b) => a - b);
    const wrapCols = orient === "LR" && orderedRanks.length >= 4 && orderedRanks.every((r) => buckets.get(r).length === 1);

    orderedRanks.forEach((r) => {
      const col = buckets.get(r);
      col.forEach((st, laneIdx) => {
        let x, y;
        if (wrapCols) {
          const colsPerRow = orderedRanks.length === 4 ? 2 : 3;
          const rowIdx = Math.floor(r / colsPerRow);
          const colIdx = r % colsPerRow;
          x = 36 + colIdx * (cardW + gapMain);
          y = 36 + rowIdx * (cardH + 64);
        } else {
          x = orient === "LR" ? 36 + r * (cardW + gapMain) : 48 + laneIdx * (cardW + gapCross);
          y = orient === "LR" ? 40 + laneIdx * (cardH + gapCross) : 36 + r * (cardH + gapMain);
        }
        positions.set(st.id, { x, y, w: cardW, h: cardH });
        maxX = Math.max(maxX, x + cardW + 48);
        maxY = Math.max(maxY, y + cardH + 48);
      });
    });
    return { positions, width: maxX, height: maxY };
  }

  function renderActiveFlow(fitAfter) {
    const flow = flowById.get(state.activeFlowId) || (DATA.flows && DATA.flows[0]);
    if (!flow) return;
    state.activeFlowId = flow.id;

    const sub = subById.get(flow.subsystem_id);
    const subBadge = document.getElementById("activeFlowSubBadge");
    subBadge.textContent = sub ? sub.name : flow.subsystem_id;
    if (sub) {
      subBadge.style.borderColor = sub.color;
      subBadge.style.color = sub.color;
    }
    document.getElementById("activeFlowTitle").textContent = flow.title;
    document.getElementById("activeFlowSummary").textContent = flow.summary;

    const steps = flow.steps || [];
    state.activeStepIdx = Math.max(0, Math.min(state.activeStepIdx, steps.length - 1));
    document.getElementById("stepCounter").textContent = "Step " + (state.activeStepIdx + 1) + " / " + steps.length;

    const layout = computeDagLayout(flow, state.orient);
    state.canvasW = layout.width;
    state.canvasH = layout.height;

    const nodesHtml = steps.map((st, idx) => {
      const pos = layout.positions.get(st.id);
      const lyr = layerById.get(st.layer_id) || { name: st.layer || "Layer", color: "#38bdf8", bg: "rgba(56,189,248,0.12)" };
      const isAct = idx === state.activeStepIdx ? " active" : "";
      const locLabel = basename(st.file) + (st.line_start ? ":" + st.line_start : "");
      return (
        '<div class="step-card' + isAct + '" tabindex="0" data-step-idx="' + idx + '" ' +
        'style="left:' + pos.x + "px;top:" + pos.y + 'px">' +
          '<div class="step-card-header">' +
            '<span class="step-num">' + st.step_number + "</span>" +
            '<span class="layer-tag" style="background:' + lyr.bg + ";color:" + lyr.color + '">' + esc(lyr.name) + "</span>" +
          "</div>" +
          '<div class="step-card-title">' + esc(st.title) + "</div>" +
          '<div class="step-card-sym mono">' + esc(st.symbol) + "</div>" +
          '<div class="step-card-summary">' + esc(st.summary) + "</div>" +
          '<div class="step-file-chip mono" title="' + esc(st.file) + '">' +
            '<span>' + esc(locLabel) + '</span><span aria-hidden="true">↗</span>' +
          "</div>" +
        "</div>"
      );
    }).join("");

    const edgePaths = (flow.edges || []).map((e) => {
      const a = layout.positions.get(e.from);
      const b = layout.positions.get(e.to);
      if (!a || !b) return "";
      let x1, y1, x2, y2, d;
      if (state.orient === "LR" && Math.abs(a.y - b.y) < 20) {
        x1 = a.x + a.w;
        y1 = a.y + a.h / 2;
        x2 = b.x - 6;
        y2 = b.y + b.h / 2;
        const dx = Math.max(40, Math.abs(x2 - x1) * 0.45);
        d = "M" + x1 + "," + y1 + " C" + (x1 + dx) + "," + y1 + " " + (x2 - dx) + "," + y2 + " " + x2 + "," + y2;
      } else {
        x1 = a.x + a.w / 2;
        y1 = a.y + a.h;
        x2 = b.x + b.w / 2;
        y2 = b.y - 6;
        const dy = Math.max(28, Math.abs(y2 - y1) * 0.5);
        d = "M" + x1 + "," + y1 + " C" + x1 + "," + (y1 + dy) + " " + x2 + "," + (y2 - dy) + " " + x2 + "," + y2;
      }
      const mx = (x1 + x2) / 2;
      const my = (y1 + y2) / 2 - 7;
      const stroke = e.kind === "http" ? "#10b981" : "#38bdf8";
      const dash = e.kind === "http" ? ' stroke-dasharray="6 4"' : "";
      const lbl = e.label
        ? '<text x="' + mx + '" y="' + my + '" text-anchor="middle" fill="var(--text-secondary)" font-size="11" font-weight="600">' + esc(e.label) + "</text>"
        : "";
      return '<path d="' + d + '" fill="none" stroke="' + stroke + '" stroke-width="2.2"' + dash + ' marker-end="url(#arrowHead)" />' + lbl;
    }).join("");

    document.getElementById("flowSvgLayer").innerHTML =
      '<svg width="' + layout.width + '" height="' + layout.height + '">' +
        '<defs><marker id="arrowHead" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">' +
          '<path d="M 0 1 L 10 5 L 0 9 z" fill="#38bdf8" />' +
        "</marker></defs>" +
        edgePaths +
      "</svg>";

    const nodesLayer = document.getElementById("flowNodesLayer");
    nodesLayer.style.width = layout.width + "px";
    nodesLayer.style.height = layout.height + "px";
    nodesLayer.innerHTML = nodesHtml;

    nodesLayer.querySelectorAll(".step-card").forEach((card) => {
      const activate = () => selectFlowStep(Number(card.dataset.stepIdx));
      card.addEventListener("click", activate);
      card.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          activate();
        }
      });
    });

    if (fitAfter) fitFlowCanvas();
    const curStep = steps[state.activeStepIdx];
    if (curStep) {
      inspectModule(curStep.file, curStep.line_start, curStep.line_end, "Step " + curStep.step_number + ": " + curStep.summary);
    }
  }

  function selectFlowStep(idx) {
    const flow = flowById.get(state.activeFlowId);
    if (!flow || !flow.steps[idx]) return;
    state.activeStepIdx = idx;
    document.getElementById("stepCounter").textContent = "Step " + (idx + 1) + " / " + flow.steps.length;
    document.querySelectorAll("#flowNodesLayer .step-card").forEach((el) => {
      el.classList.toggle("active", Number(el.dataset.stepIdx) === idx);
    });
    const st = flow.steps[idx];
    document.getElementById("rightInspector").classList.remove("collapsed");
    inspectModule(st.file, st.line_start, st.line_end, "Step " + st.step_number + " (" + st.title + "): " + st.summary);
  }

  function applyTransform() {
    const canvas = document.getElementById("flowCanvas");
    canvas.style.transform = "translate(" + state.panX + "px," + state.panY + "px) scale(" + state.scale + ")";
  }

  function fitFlowCanvas() {
    const vp = document.getElementById("flowViewport");
    const vw = vp.clientWidth || 800;
    const vh = vp.clientHeight || 520;
    const sx = (vw - 48) / Math.max(state.canvasW, 300);
    const sy = (vh - 48) / Math.max(state.canvasH, 240);
    state.scale = Math.max(0.45, Math.min(1.08, Math.min(sx, sy)));
    state.panX = Math.max(20, Math.round((vw - state.canvasW * state.scale) / 2));
    state.panY = Math.max(20, Math.round((vh - state.canvasH * state.scale) / 2));
    applyTransform();
  }

  function initPanZoom() {
    const vp = document.getElementById("flowViewport");
    let dragging = false;
    let startX = 0;
    let startY = 0;

    vp.addEventListener("mousedown", (e) => {
      if (e.target.closest(".step-card")) return;
      dragging = true;
      startX = e.clientX - state.panX;
      startY = e.clientY - state.panY;
      vp.classList.add("dragging");
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      state.panX = e.clientX - startX;
      state.panY = e.clientY - startY;
      applyTransform();
    });
    window.addEventListener("mouseup", () => {
      dragging = false;
      vp.classList.remove("dragging");
    });
    vp.addEventListener("wheel", (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.09 : 0.91;
      state.scale = Math.max(0.32, Math.min(2.2, state.scale * factor));
      applyTransform();
    }, { passive: false });

    document.getElementById("zoomInBtn").addEventListener("click", () => {
      state.scale = Math.min(2.2, state.scale * 1.18);
      applyTransform();
    });
    document.getElementById("zoomOutBtn").addEventListener("click", () => {
      state.scale = Math.max(0.32, state.scale * 0.84);
      applyTransform();
    });
    document.getElementById("zoomFitBtn").addEventListener("click", fitFlowCanvas);
    document.getElementById("orientBtn").addEventListener("click", (e) => {
      state.orient = state.orient === "LR" ? "TB" : "LR";
      e.currentTarget.textContent = "Layout: " + state.orient;
      renderActiveFlow(true);
    });
    document.getElementById("prevStepBtn").addEventListener("click", () => selectFlowStep(Math.max(0, state.activeStepIdx - 1)));
    document.getElementById("nextStepBtn").addEventListener("click", () => {
      const fl = flowById.get(state.activeFlowId);
      if (fl) selectFlowStep(Math.min(fl.steps.length - 1, state.activeStepIdx + 1));
    });
  }

  /* ---------- VIEW 2: ARCHITECTURE (Subsystem Overview + Scoped Swimlanes) ---------- */
  function renderArchScopeBar() {
    const bar = document.getElementById("archScopeBar");
    const pills = [];
    if ((DATA.subsystems || []).length > 1) {
      const act = state.archScope === "__overview__" ? " active" : "";
      pills.push('<button type="button" class="scope-pill' + act + '" data-scope="__overview__">System Overview</button>');
    }
    (DATA.subsystems || []).forEach((s) => {
      const act = state.archScope === s.id ? " active" : "";
      pills.push(
        '<button type="button" class="scope-pill' + act + '" data-scope="' + esc(s.id) + '">' +
          esc(s.name) + " (" + s.module_count + ")" +
        "</button>"
      );
    });
    bar.innerHTML = pills.join("");
    bar.querySelectorAll(".scope-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.archScope = btn.dataset.scope;
        state.spotlightFile = null;
        document.getElementById("clearSpotlightBtn").hidden = true;
        renderArchScopeBar();
        renderArchBody();
      });
    });
  }

  function renderArchBody() {
    const body = document.getElementById("archBody");
    if (state.archScope === "__overview__" && (DATA.subsystems || []).length > 1) {
      const subEdges = DATA.subsystem_edges || [];
      const cards = (DATA.subsystems || []).map((s) => {
        const outbound = subEdges.filter((e) => e.source === s.id).map((e) => subById.get(e.target)?.name || e.target);
        const linkNote = outbound.length ? "Connects to: " + outbound.join(", ") : "Self-contained subsystem";
        return (
          '<button type="button" class="subsystem-card" data-sub-drill="' + esc(s.id) + '">' +
            '<span class="badge" style="border-color:' + s.color + ";color:" + s.color + '">' +
              s.module_count + (s.module_count === 1 ? " file · " : " files · ") +
              s.flow_count + (s.flow_count === 1 ? " flow" : " flows") +
            "</span>" +
            "<h3>" + esc(s.name) + "</h3>" +
            "<p>" + esc(s.description || "Click to inspect layered modules and dependencies.") + "</p>" +
            '<div class="mono" style="font-size:11px;color:var(--accent-strong)">' + esc(linkNote) + " →</div>" +
          "</button>"
        );
      }).join("");
      body.innerHTML = '<div class="subsystem-grid">' + cards + "</div>";
      body.querySelectorAll("[data-sub-drill]").forEach((el) => {
        el.addEventListener("click", () => {
          state.archScope = el.dataset.subDrill;
          renderArchScopeBar();
          renderArchBody();
        });
      });
      return;
    }

    const q = state.archFilter.trim().toLowerCase();
    const scopedMods = (DATA.modules || []).filter((m) => {
      if (state.archScope !== "all" && state.archScope !== "__overview__" && m.subsystem_id !== state.archScope) return false;
      if (!q) return true;
      return (m.file + " " + m.summary + " " + (m.routes || []).join(" ")).toLowerCase().includes(q);
    });

    const spotMod = state.spotlightFile ? modByFile.get(state.spotlightFile) : null;
    const callers = new Set(spotMod ? spotMod.imported_by : []);
    const callees = new Set(spotMod ? spotMod.imports : []);

    const lanesHtml = LAYERS.map((lyr) => {
      const laneMods = scopedMods
        .filter((m) => m.layer_id === lyr.id)
        .sort((a, b) => b.degree - a.degree || a.file.localeCompare(b.file));
      if (!laneMods.length) return "";

      const laneKey = state.archScope + ":" + lyr.id;
      const expanded = state.expandedLanes.has(laneKey) || Boolean(q);
      const visible = expanded
        ? laneMods
        : laneMods.filter((m, idx) => idx < 12 || (spotMod && (m.file === spotMod.file || callers.has(m.file) || callees.has(m.file))));
      const hiddenCount = laneMods.length - visible.length;

      const cards = visible.map((m) => {
        let cls = "mod-card";
        let relTag = "";
        if (spotMod) {
          if (m.file === spotMod.file) {
            cls += " selected";
            relTag = '<span class="badge">Selected</span>';
          } else if (callers.has(m.file)) {
            cls += " caller";
            relTag = '<span class="badge badge-teal">← Caller</span>';
          } else if (callees.has(m.file)) {
            cls += " callee";
            relTag = '<span class="badge">→ Dependency</span>';
          } else {
            cls += " dimmed";
          }
        }
        return (
          '<button type="button" class="' + cls + '" data-mod-file="' + esc(m.file) + '">' +
            '<div class="mod-card-top">' +
              '<span class="mod-card-name">' + esc(m.label) + "</span>" +
              (relTag || '<span class="mono" style="font-size:10.5px;color:var(--text-muted)">' + m.line_count + "L</span>") +
            "</div>" +
            '<div class="mod-card-path mono">' + esc(m.file) + "</div>" +
            '<div class="mod-card-summary">' + esc(m.summary) + "</div>" +
          "</button>"
        );
      }).join("");

      const moreBtn = hiddenCount > 0
        ? '<button type="button" class="ctrl-btn" data-expand-lane="' + esc(laneKey) + '">Show +' + hiddenCount + " more</button>"
        : "";

      return (
        '<div class="swimlane">' +
          '<div class="swimlane-header">' +
            '<div class="swimlane-title"><span class="swimlane-dot" style="background:' + lyr.color + '"></span>' +
              esc(lyr.name) + ' <span style="color:var(--text-muted);font-weight:500">(' + laneMods.length + ")</span>" +
            "</div>" +
            moreBtn +
          "</div>" +
          '<div class="module-grid">' + cards + "</div>" +
        "</div>"
      );
    }).join("");

    body.innerHTML = lanesHtml || '<p style="color:var(--text-muted)">No modules match this filter.</p>';
    body.querySelectorAll("[data-mod-file]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const f = btn.dataset.modFile;
        state.spotlightFile = state.spotlightFile === f ? null : f;
        document.getElementById("clearSpotlightBtn").hidden = !state.spotlightFile;
        document.getElementById("rightInspector").classList.remove("collapsed");
        inspectModule(f, 1, 0, "");
        renderArchBody();
      });
    });
    body.querySelectorAll("[data-expand-lane]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.expandedLanes.add(btn.dataset.expandLane);
        renderArchBody();
      });
    });
  }

  /* ---------- VIEW 3: FILES & FULL CODE READER ---------- */
  function renderFileTree() {
    const q = state.fileFilter.trim().toLowerCase();
    const list = (DATA.modules || []).filter((m) => {
      if (state.fileSubFilter !== "all" && m.subsystem_id !== state.fileSubFilter) return false;
      if (!q) return true;
      const syms = (m.symbols || []).map((s) => s.name).join(" ");
      return (m.file + " " + syms + " " + (m.routes || []).join(" ")).toLowerCase().includes(q);
    }).sort((a, b) => {
      const ac = subById.get(a.subsystem_id)?.is_clone_group ? 1 : 0;
      const bc = subById.get(b.subsystem_id)?.is_clone_group ? 1 : 0;
      return ac - bc || a.file.localeCompare(b.file);
    });

    const treeEl = document.getElementById("fileTreeList");
    let prevDir = null;
    const html = [];
    list.forEach((m) => {
      const slash = m.file.lastIndexOf("/");
      const dir = slash > 0 ? m.file.slice(0, slash) : ".";
      if (dir !== prevDir) {
        prevDir = dir;
        html.push('<div class="rail-group-label mono"><span>' + esc(dir) + "</span></div>");
      }
      const act = m.file === state.selectedFile ? " active" : "";
      html.push(
        '<button type="button" class="tree-row' + act + '" data-tree-file="' + esc(m.file) + '">' +
          '<span class="mono" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(m.label) + "</span>" +
          '<span style="font-size:10.5px;color:var(--text-muted)">' + m.line_count + "L</span>" +
        "</button>"
      );
    });
    treeEl.innerHTML = html.join("") || '<p style="padding:12px;color:var(--text-muted)">No matching files.</p>';
    treeEl.querySelectorAll("[data-tree-file]").forEach((row) => {
      row.addEventListener("click", () => {
        state.selectedFile = row.dataset.treeFile;
        state.highlightStart = 1;
        state.highlightEnd = 0;
        renderFileTree();
        renderFullFileStage();
      });
    });
  }

  async function renderFullFileStage() {
    const stage = document.getElementById("fileReaderStage");
    const mod = modByFile.get(state.selectedFile);
    if (!mod) {
      stage.innerHTML = '<p style="color:var(--text-muted)">Select a file on the left to inspect its code and links.</p>';
      return;
    }
    const live = await fetchFullSource(mod.file);
    const codeText = live || mod.preview || "";
    const isFull = Boolean(live);

    stage.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:14px;flex-wrap:wrap">' +
        "<div>" +
          '<div style="display:flex;gap:6px;margin-bottom:6px">' +
            '<span class="badge">' + esc(mod.subsystem) + "</span>" +
            '<span class="badge badge-teal">' + esc(mod.layer) + "</span>" +
          "</div>" +
          '<h2 class="mono" style="font-size:16px">' + esc(mod.file) + "</h2>" +
          '<p style="color:var(--text-secondary);margin-top:4px">' + esc(mod.summary) + "</p>" +
        "</div>" +
        '<div style="display:flex;gap:8px">' +
          '<a class="action-link" href="' + esc(editorHref(mod.file, state.highlightStart || 1)) + '">Open in VS Code / Cursor ↗</a>' +
          '<button type="button" class="action-link" id="stageCopyPathBtn">Copy Path</button>' +
        "</div>" +
      "</div>" +
      buildRelationsMarkup(mod) +
      buildCodePanelMarkup(codeText, state.highlightStart, state.highlightEnd, isFull, mod.line_count, true);

    bindRelationButtons(stage);
    const copyBtn = document.getElementById("stageCopyPathBtn");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => {
        navigator.clipboard?.writeText(mod.file);
        copyBtn.textContent = "Copied!";
      });
    }
    scrollHighlightedIntoView(stage);
  }

  /* ---------- Shared Right Inspector ---------- */
  function buildCodePanelMarkup(codeText, hlStart, hlEnd, isFull, totalLines, tall) {
    const lines = String(codeText || "").split("\n");
    const rows = lines.map((ln, idx) => {
      const n = idx + 1;
      const hl = hlStart > 0 && n >= hlStart && n <= Math.max(hlStart, hlEnd) ? " hl" : "";
      return '<div class="code-line' + hl + '" data-ln="' + n + '"><span class="ln">' + n + '</span><span class="lc">' + esc(ln) + "</span></div>";
    }).join("");
    const tag = isFull ? "Full live file (" + totalLines + " lines)" : "Embedded preview (" + lines.length + " / " + totalLines + " lines)";
    return (
      '<div class="code-panel">' +
        '<div class="code-panel-head"><span>' + esc(tag) + "</span>" +
          (hlStart > 0 ? '<span class="mono">L' + hlStart + (hlEnd > hlStart ? "–" + hlEnd : "") + "</span>" : "") +
        "</div>" +
        '<div class="code-scroll' + (tall ? " tall" : "") + ' mono">' + rows + "</div>" +
      "</div>"
    );
  }

  function buildRelationsMarkup(mod) {
    const flowBtns = (mod.flows || []).map((title) => {
      const fl = (DATA.flows || []).find((x) => x.title === title);
      return fl ? '<button type="button" class="jump-pill" data-jump-flow="' + esc(fl.id) + '">⚡ ' + esc(fl.title) + "</button>" : "";
    }).join("");

    const symBtns = (mod.symbols || []).slice(0, 14).map((s) =>
      '<button type="button" class="jump-pill mono" data-jump-line="' + (s.start || 1) + '" data-jump-end="' + (s.end || s.start || 1) + '">' +
        esc(s.name) + ":" + (s.start || 1) +
      "</button>"
    ).join("");

    const outBtns = (mod.imports || []).slice(0, 14).map((f) =>
      '<button type="button" class="jump-pill mono" data-jump-file="' + esc(f) + '">→ ' + esc(basename(f)) + "</button>"
    ).join("");

    const inBtns = (mod.imported_by || []).slice(0, 14).map((f) =>
      '<button type="button" class="jump-pill mono" data-jump-file="' + esc(f) + '">← ' + esc(basename(f)) + "</button>"
    ).join("");

    return (
      '<div style="display:flex;flex-direction:column;gap:12px;margin-bottom:12px">' +
        (flowBtns ? '<div><div class="insp-section-title">Participates in Flows</div><div class="pill-list">' + flowBtns + "</div></div>" : "") +
        (symBtns ? '<div><div class="insp-section-title">Symbols (Click to Jump Line)</div><div class="pill-list">' + symBtns + "</div></div>" : "") +
        (outBtns ? '<div><div class="insp-section-title">Calls / Imports</div><div class="pill-list">' + outBtns + "</div></div>" : "") +
        (inBtns ? '<div><div class="insp-section-title">Imported / Called By</div><div class="pill-list">' + inBtns + "</div></div>" : "") +
      "</div>"
    );
  }

  function bindRelationButtons(container) {
    container.querySelectorAll("[data-jump-flow]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeFlowId = btn.dataset.jumpFlow;
        const fl = flowById.get(state.activeFlowId);
        const idx = fl ? fl.steps.findIndex((s) => s.file === state.selectedFile) : 0;
        state.activeStepIdx = idx >= 0 ? idx : 0;
        switchView("flows");
      });
    });
    container.querySelectorAll("[data-jump-file]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.jumpFile;
        if (state.view === "files") {
          state.selectedFile = target;
          state.highlightStart = 1;
          state.highlightEnd = 0;
          renderFileTree();
          renderFullFileStage();
        } else {
          inspectModule(target, 1, 0, "");
        }
      });
    });
    container.querySelectorAll("[data-jump-line]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const s = Number(btn.dataset.jumpLine) || 1;
        const e = Number(btn.dataset.jumpEnd) || s;
        if (state.view === "files") {
          state.highlightStart = s;
          state.highlightEnd = e;
          renderFullFileStage();
        } else {
          inspectModule(state.selectedFile, s, e, state.stepNote);
        }
      });
    });
  }

  function scrollHighlightedIntoView(rootEl) {
    const hl = rootEl.querySelector(".code-line.hl");
    if (hl) hl.scrollIntoView({ block: "center" });
  }

  async function inspectModule(relFile, lineStart, lineEnd, stepNote) {
    const mod = modByFile.get(relFile);
    if (!mod) return;
    state.selectedFile = relFile;
    state.highlightStart = lineStart || 1;
    state.highlightEnd = lineEnd || lineStart || 0;
    state.stepNote = stepNote || "";

    document.getElementById("inspBadges").innerHTML =
      '<span class="badge">' + esc(mod.subsystem) + "</span>" +
      '<span class="badge badge-teal">' + esc(mod.layer) + "</span>";
    document.getElementById("inspFileTitle").textContent = mod.label;
    document.getElementById("inspRelPath").textContent = mod.file;

    const actionsEl = document.getElementById("inspActions");
    actionsEl.innerHTML =
      '<a class="action-link" href="' + esc(editorHref(mod.file, state.highlightStart)) + '">Open in Editor ↗</a>' +
      '<button type="button" class="action-link" id="inspFullReaderBtn">Full File View</button>' +
      '<button type="button" class="action-link" id="inspCopyBtn">Copy Path</button>';

    document.getElementById("inspFullReaderBtn").addEventListener("click", () => switchView("files"));
    document.getElementById("inspCopyBtn").addEventListener("click", (ev) => {
      navigator.clipboard?.writeText(mod.file);
      ev.currentTarget.textContent = "Copied!";
    });

    const live = await fetchFullSource(mod.file);
    const bodyEl = document.getElementById("inspBody");
    bodyEl.innerHTML =
      (stepNote ? '<div class="insp-summary-box">' + esc(stepNote) + "</div>" : "") +
      '<div><div class="insp-section-title">Module Responsibility</div><div class="insp-summary-box">' + esc(mod.summary) + "</div></div>" +
      buildCodePanelMarkup(live || mod.preview || "", state.highlightStart, state.highlightEnd, Boolean(live), mod.line_count, false) +
      buildRelationsMarkup(mod);

    bindRelationButtons(bodyEl);
    scrollHighlightedIntoView(bodyEl);
  }

  /* ---------- Quick Search Modal (/ or Cmd+K) ---------- */
  function initQuickSearch() {
    const modal = document.getElementById("searchModal");
    const input = document.getElementById("globalSearchInput");
    const resultsEl = document.getElementById("globalSearchResults");

    function openModal() {
      modal.hidden = false;
      input.value = "";
      renderSearchHits("");
      setTimeout(() => input.focus(), 10);
    }
    function closeModal() {
      modal.hidden = true;
    }

    function renderSearchHits(rawQ) {
      const q = rawQ.trim().toLowerCase();
      const hits = [];
      (DATA.flows || []).forEach((fl) => {
        if (!q || (fl.title + " " + fl.summary).toLowerCase().includes(q)) {
          hits.push({ kind: "Flow", label: fl.title, sub: fl.steps.length + " steps · " + fl.subsystem_id, flowId: fl.id });
        }
      });
      (DATA.modules || []).forEach((m) => {
        const syms = (m.symbols || []).map((s) => s.name).join(" ");
        const routes = (m.routes || []).join(" ");
        if (!q || (m.file + " " + syms + " " + routes + " " + m.summary).toLowerCase().includes(q)) {
          hits.push({ kind: "File", label: m.file, sub: m.subsystem + " · " + m.layer, file: m.file });
        }
      });

      resultsEl.innerHTML = hits.slice(0, 30).map((h, i) =>
        '<button type="button" class="search-hit" data-hit-idx="' + i + '">' +
          '<div><div style="font-weight:600">' + esc(h.label) + '</div><div style="font-size:11px;color:var(--text-secondary)">' + esc(h.sub) + "</div></div>" +
          '<span class="badge">' + esc(h.kind) + "</span>" +
        "</button>"
      ).join("") || '<p style="padding:12px;color:var(--text-muted)">No matches found.</p>';

      resultsEl.querySelectorAll(".search-hit").forEach((btn) => {
        btn.addEventListener("click", () => {
          const item = hits[Number(btn.dataset.hitIdx)];
          closeModal();
          if (item.flowId) {
            state.activeFlowId = item.flowId;
            state.activeStepIdx = 0;
            switchView("flows");
          } else if (item.file) {
            state.selectedFile = item.file;
            state.highlightStart = 1;
            state.highlightEnd = 0;
            switchView("files");
          }
        });
      });
    }

    document.getElementById("openSearchBtn").addEventListener("click", openModal);
    document.getElementById("closeSearchBtn").addEventListener("click", closeModal);
    modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
    input.addEventListener("input", () => renderSearchHits(input.value));

    window.addEventListener("keydown", (e) => {
      const tag = (e.target && e.target.tagName) || "";
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openModal();
      } else if (!typing && e.key === "/") {
        e.preventDefault();
        openModal();
      } else if (e.key === "Escape" && !modal.hidden) {
        closeModal();
      } else if (!typing && modal.hidden && state.view === "flows") {
        if (e.key === "ArrowRight") selectFlowStep(state.activeStepIdx + 1);
        if (e.key === "ArrowLeft") selectFlowStep(Math.max(0, state.activeStepIdx - 1));
      }
    });
  }

  /* ---------- Wire Filters & Boot ---------- */
  function boot() {
    initHeader();
    initPanZoom();
    initQuickSearch();

    document.getElementById("flowFilterInput").addEventListener("input", (e) => {
      state.flowFilter = e.target.value;
      renderFlowRail();
    });
    document.getElementById("flowSubsystemSelect").addEventListener("change", (e) => {
      state.flowSubFilter = e.target.value;
      renderFlowRail();
    });
    document.getElementById("archFilterInput").addEventListener("input", (e) => {
      state.archFilter = e.target.value;
      renderArchBody();
    });
    document.getElementById("clearSpotlightBtn").addEventListener("click", (e) => {
      state.spotlightFile = null;
      e.currentTarget.hidden = true;
      renderArchBody();
    });
    document.getElementById("fileTreeFilter").addEventListener("input", (e) => {
      state.fileFilter = e.target.value;
      renderFileTree();
    });
    document.getElementById("fileSubsystemSelect").addEventListener("change", (e) => {
      state.fileSubFilter = e.target.value;
      renderFileTree();
    });
    document.getElementById("toggleInspectorBtn").addEventListener("click", () => {
      document.getElementById("rightInspector").classList.add("collapsed");
    });

    if ((DATA.flows || []).length > 0) {
      switchView("flows");
    } else {
      switchView("arch");
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
