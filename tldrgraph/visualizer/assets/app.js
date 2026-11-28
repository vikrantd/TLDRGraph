/* TLDRGraph Interactive Workflow & Architecture Visualizer — Zero-CDN Standalone App */
(function () {
  "use strict";

  const DATA = window.__TLDRGRAPH_DATA__ || { subsystems: [], layers: [], modules: [], edges: [], flows: [], stats: {} };
  const LAYERS = window.__TLDRGRAPH_LAYERS__ || DATA.layers || [];

  const layerById = new Map(LAYERS.map((l) => [l.id, l]));
  const subById = new Map((DATA.subsystems || []).map((s) => [s.id, s]));
  const modByFile = new Map((DATA.modules || []).map((m) => [m.file, m]));
  const flowById = new Map((DATA.flows || []).map((f) => [f.id, f]));
  const liveFileCache = new Map();

  const KIND_META = {
    trigger:  { icon: "⚡", label: "Trigger",  cls: "k-trigger" },
    decision: { icon: "◆", label: "Decision", cls: "k-decision" },
    step:     { icon: "⚙", label: "Action",   cls: "k-step" },
    store:    { icon: "🗄", label: "Data",     cls: "k-store" },
    guard:    { icon: "⛔", label: "Guard",    cls: "k-guard" },
    outcome:  { icon: "✓", label: "Result",   cls: "k-outcome" },
  };

  const EDGE_STYLE = {
    yes:      { color: "#10b981", marker: "arrowEmerald", dash: "" },
    happy:    { color: "#10b981", marker: "arrowEmerald", dash: "" },
    guard:    { color: "#f43f5e", marker: "arrowRose",    dash: "6 4" },
    no:       { color: "#f59e0b", marker: "arrowAmber",   dash: "6 4" },
    retry:    { color: "#f59e0b", marker: "arrowAmber",   dash: "5 4" },
    parallel: { color: "#38bdf8", marker: "arrowSky",     dash: "" },
    http:     { color: "#14b8a6", marker: "arrowTeal",    dash: "6 3" },
    calls:    { color: "#38bdf8", marker: "arrowSky",     dash: "" },
    next:     { color: "#38bdf8", marker: "arrowSky",     dash: "" },
  };

  const state = {
    view: "flows",
    activeFlowId: (DATA.flows && DATA.flows[0] && DATA.flows[0].id) || null,
    activeScenarioId: "all",
    activeStepId: null,
    orient: "TB",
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
    panY: 28,
    scale: 1,
    canvasW: 900,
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
      (st.total_flows || 0) + " workflows · " +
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

  /* ---------- VIEW 1: WORKFLOWS (True Branching Sugiyama DAG + Scenario Paths) ---------- */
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
      listEl.innerHTML = '<p style="padding:14px;color:var(--text-muted)">No matching workflows.</p>';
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
      chunks.push('<div class="rail-group-label"><span>' + esc(sub ? sub.name : sid) + "</span><span>" + flows.length + "</span></div>");
      flows.forEach((fl) => {
        const active = fl.id === state.activeFlowId ? " active" : "";
        const scCount = (fl.scenarios || []).length;
        const metaTxt = scCount > 1 ? scCount + " paths" : fl.steps.length + " nodes";
        chunks.push(
          '<button type="button" class="flow-item' + active + '" data-flow-id="' + esc(fl.id) + '">' +
            '<div class="flow-item-top">' +
              '<span class="flow-item-title">' + esc(fl.title) + "</span>" +
              '<span class="flow-item-steps">' + esc(metaTxt) + "</span>" +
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
        state.activeScenarioId = "all";
        state.activeStepId = null;
        renderFlowRail();
        renderActiveFlow(true);
      });
    });
  }

  /* Cycle-safe Sugiyama Layered Layout with Barycenter Ordering & Symmetrical Centering */
  function computeDagLayout(flow, orient) {
    const steps = flow.steps || [];
    const edges = flow.edges || [];
    const idxById = new Map(steps.map((s, i) => [s.id, i]));

    // 1. Identify back-edges (loops/retries) via DFS so ranks remain strictly acyclic
    const adj = new Map(steps.map((s) => [s.id, []]));
    edges.forEach((e) => {
      if (adj.has(e.from) && adj.has(e.to)) adj.get(e.from).push(e);
    });
    const backEdgeKeys = new Set();
    const visiting = new Set();
    const visited = new Set();
    function dfs(u) {
      visiting.add(u);
      visited.add(u);
      (adj.get(u) || []).forEach((e) => {
        if (visiting.has(e.to) || e.kind === "retry") {
          backEdgeKeys.add(e.from + "->" + e.to);
        } else if (!visited.has(e.to)) {
          dfs(e.to);
        }
      });
      visiting.delete(u);
    }
    steps.forEach((s) => { if (!visited.has(s.id)) dfs(s.id); });

    // 2. Longest-path rank assignment on forward edges
    const rank = new Array(steps.length).fill(0);
    for (let pass = 0; pass < steps.length; pass++) {
      edges.forEach((e) => {
        if (backEdgeKeys.has(e.from + "->" + e.to)) return;
        const u = idxById.get(e.from);
        const v = idxById.get(e.to);
        if (u != null && v != null && rank[v] < rank[u] + 1) {
          rank[v] = rank[u] + 1;
        }
      });
    }

    const buckets = new Map();
    steps.forEach((st, i) => {
      const r = rank[i];
      if (!buckets.has(r)) buckets.set(r, []);
      buckets.get(r).push(st);
    });

    // 3. Barycenter ordering within each rank (places guard exits cleanly on outer right/bottom lane)
    const parentsOf = new Map(steps.map((s) => [s.id, []]));
    edges.forEach((e) => {
      if (!backEdgeKeys.has(e.from + "->" + e.to) && parentsOf.has(e.to)) {
        parentsOf.get(e.to).push(e.from);
      }
    });

    const laneOrder = new Map();
    const orderedRanks = Array.from(buckets.keys()).sort((a, b) => a - b);
    orderedRanks.forEach((r) => {
      const list = buckets.get(r);
      if (r > 0) {
        list.sort((a, b) => {
          const pa = parentsOf.get(a.id) || [];
          const pb = parentsOf.get(b.id) || [];
          const ba = pa.length ? pa.reduce((s, p) => s + (laneOrder.get(p) ?? 0), 0) / pa.length : idxById.get(a.id);
          const bb = pb.length ? pb.reduce((s, p) => s + (laneOrder.get(p) ?? 0), 0) / pb.length : idxById.get(b.id);
          const ga = a.kind === "guard" ? 0.45 : 0;
          const gb = b.kind === "guard" ? 0.45 : 0;
          return (ba + ga) - (bb + gb) || idxById.get(a.id) - idxById.get(b.id);
        });
      }
      list.forEach((st, pos) => laneOrder.set(st.id, pos));
    });

    // 4. Symmetrical coordinate placement (extra left/right gutter for clean bypass & loop arcs)
    const cardW = 276;
    const cardH = 152;
    const gapMain = orient === "TB" ? 104 : 124;
    const gapCross = orient === "TB" ? 52 : 52;
    const padStart = 96;
    const maxCols = Math.max(1, ...orderedRanks.map((r) => buckets.get(r).length));
    const maxCrossPx = maxCols * cardW + (maxCols - 1) * gapCross;
    const maxCrossH = maxCols * cardH + (maxCols - 1) * gapCross;

    const positions = new Map();
    let maxX = 480;
    let maxY = 360;

    orderedRanks.forEach((r) => {
      const col = buckets.get(r);
      if (orient === "TB") {
        const rowW = col.length * cardW + (col.length - 1) * gapCross;
        const startX = padStart + Math.round((maxCrossPx - rowW) / 2);
        const y = 38 + r * (cardH + gapMain);
        col.forEach((st, i) => {
          const x = startX + i * (cardW + gapCross);
          positions.set(st.id, { x, y, w: cardW, h: cardH, rank: r, lane: i, laneCount: col.length });
          maxX = Math.max(maxX, x + cardW + padStart);
          maxY = Math.max(maxY, y + cardH + 64);
        });
      } else {
        const colH = col.length * cardH + (col.length - 1) * gapCross;
        const startY = 72 + Math.round((maxCrossH - colH) / 2);
        const x = 48 + r * (cardW + gapMain);
        col.forEach((st, i) => {
          const y = startY + i * (cardH + gapCross);
          positions.set(st.id, { x, y, w: cardW, h: cardH, rank: r, lane: i, laneCount: col.length });
          maxX = Math.max(maxX, x + cardW + 84);
          maxY = Math.max(maxY, y + cardH + 76);
        });
      }
    });

    return { positions, backEdgeKeys, width: maxX, height: maxY, minLeft: padStart, maxRight: padStart + maxCrossPx };
  }

  function renderScenarioBar(flow) {
    const bar = document.getElementById("scenarioPills");
    const scenarios = flow.scenarios || [];
    if (!scenarios.length) {
      bar.innerHTML = '<span class="scenario-label">Execution Graph:</span><span class="sc-pill active">Full Workflow</span>';
      return;
    }
    const pills = [
      '<span class="scenario-label">Trace Path:</span>',
      '<button type="button" class="sc-pill' + (state.activeScenarioId === "all" ? " active" : "") + '" data-sc-id="all">All Branches (' + flow.steps.length + ")</button>",
    ];
    scenarios.forEach((sc) => {
      const act = state.activeScenarioId === sc.id ? " active" : "";
      const kcls = sc.kind === "guard" ? " sc-guard" : (sc.kind === "happy" ? " sc-happy" : "");
      const prefix = sc.kind === "guard" ? "⛔ " : (sc.kind === "happy" ? "✓ " : "↳ ");
      pills.push(
        '<button type="button" class="sc-pill' + kcls + act + '" data-sc-id="' + esc(sc.id) + '">' +
          esc(prefix + sc.title) +
        "</button>"
      );
    });
    bar.innerHTML = pills.join("");
    bar.querySelectorAll("[data-sc-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeScenarioId = btn.dataset.scId;
        if (state.activeScenarioId !== "all") {
          const sc = scenarios.find((x) => x.id === state.activeScenarioId);
          if (sc && sc.steps.length) state.activeStepId = sc.steps[0];
        }
        renderActiveFlow(false);
      });
    });
  }

  function currentWalkOrder(flow) {
    if (state.activeScenarioId !== "all") {
      const sc = (flow.scenarios || []).find((x) => x.id === state.activeScenarioId);
      if (sc && sc.steps.length) return sc.steps;
    }
    return (flow.steps || []).map((s) => s.id);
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
    renderScenarioBar(flow);

    const steps = flow.steps || [];
    const stepById = new Map(steps.map((s) => [s.id, s]));
    const walkIds = currentWalkOrder(flow);
    if (!state.activeStepId || !walkIds.includes(state.activeStepId)) {
      state.activeStepId = walkIds[0] || (steps[0] && steps[0].id);
    }
    const walkIdx = Math.max(0, walkIds.indexOf(state.activeStepId));
    document.getElementById("stepCounter").textContent = "Step " + (walkIdx + 1) + " / " + walkIds.length;

    const activeScenario = state.activeScenarioId === "all"
      ? null
      : (flow.scenarios || []).find((x) => x.id === state.activeScenarioId);
    const scenarioSet = activeScenario ? new Set(activeScenario.steps) : null;
    const scenarioEdgeSet = new Set();
    if (activeScenario) {
      for (let i = 0; i < activeScenario.steps.length - 1; i++) {
        scenarioEdgeSet.add(activeScenario.steps[i] + "->" + activeScenario.steps[i + 1]);
      }
    }

    const layout = computeDagLayout(flow, state.orient);
    state.canvasW = layout.width;
    state.canvasH = layout.height;

    // Outgoing index per source so multi-branch decision ports fan out cleanly
    const outGroups = new Map();
    (flow.edges || []).forEach((e) => {
      if (!outGroups.has(e.from)) outGroups.set(e.from, []);
      outGroups.get(e.from).push(e);
    });
    outGroups.forEach((arr) => {
      arr.sort((a, b) => (layout.positions.get(a.to)?.x ?? 0) - (layout.positions.get(b.to)?.x ?? 0));
    });

    const svgPaths = [];
    const svgLabels = [];

    (flow.edges || []).forEach((e) => {
      const a = layout.positions.get(e.from);
      const b = layout.positions.get(e.to);
      if (!a || !b) return;

      const eKey = e.from + "->" + e.to;
      const isBack = layout.backEdgeKeys.has(eKey);
      const st = EDGE_STYLE[e.kind] || EDGE_STYLE.calls;
      const onPath = !scenarioSet || scenarioEdgeSet.has(eKey) || (scenarioSet.has(e.from) && scenarioSet.has(e.to));
      const opacity = onPath ? "0.95" : "0.16";
      const width = onPath && activeScenario ? "2.8" : "2.2";
      const dashAttr = st.dash ? ' stroke-dasharray="' + st.dash + '"' : "";

      const siblings = outGroups.get(e.from) || [e];
      const sibIdx = siblings.indexOf(e);
      const sibOffset = siblings.length > 1 ? (sibIdx - (siblings.length - 1) / 2) * 26 : 0;

      let d, mx, my;
      const rankSpan = (b.rank ?? 0) - (a.rank ?? 0);
      if (isBack) {
        if (state.orient === "TB") {
          const useLeft = a.x <= b.x;
          if (useLeft) {
            const lx = Math.max(14, Math.min(a.x, b.x) - 58);
            const y1 = a.y + a.h / 2;
            const y2 = b.y + b.h / 2;
            d = "M" + a.x + "," + y1 + " C" + lx + "," + y1 + " " + lx + "," + y2 + " " + (b.x - 5) + "," + y2;
            mx = lx + 12;
            my = Math.round((y1 + y2) / 2);
          } else {
            const rx = Math.max(a.x + a.w, b.x + b.w) + 58;
            const y1 = a.y + a.h / 2;
            const y2 = b.y + b.h / 2;
            d = "M" + (a.x + a.w) + "," + y1 + " C" + rx + "," + y1 + " " + rx + "," + y2 + " " + (b.x + b.w + 5) + "," + y2;
            mx = rx - 12;
            my = Math.round((y1 + y2) / 2);
          }
        } else {
          const by = Math.max(a.y + a.h, b.y + b.h) + 48;
          const x1 = a.x + a.w / 2;
          const x2 = b.x + b.w / 2;
          d = "M" + x1 + "," + (a.y + a.h) + " C" + x1 + "," + by + " " + x2 + "," + by + " " + x2 + "," + (b.y + b.h + 5);
          mx = Math.round((x1 + x2) / 2);
          my = by - 4;
        }
      } else if (state.orient === "TB" && rankSpan >= 2) {
        // Multi-rank bypass curve routed cleanly along outer left/right channel so it never crosses middle cards
        const goLeft = sibIdx === 0;
        const channelX = goLeft ? Math.max(20, layout.minLeft - 46) : layout.maxRight + 46;
        const x1 = goLeft ? a.x + 28 : a.x + a.w - 28;
        const y1 = a.y + a.h;
        const x2 = goLeft ? b.x + 28 : b.x + b.w - 28;
        const y2 = b.y - 6;
        d = "M" + x1 + "," + y1 + " C" + channelX + "," + (y1 + 48) + " " + channelX + "," + (y2 - 48) + " " + x2 + "," + y2;
        mx = Math.round(channelX * 0.72 + ((x1 + x2) / 2) * 0.28);
        my = Math.round((y1 + y2) / 2);
      } else if (state.orient === "TB") {
        const x1 = a.x + a.w / 2 + sibOffset;
        const y1 = a.y + a.h;
        const x2 = b.x + b.w / 2;
        const y2 = b.y - 6;
        const dy = Math.max(38, Math.abs(y2 - y1) * 0.48);
        d = "M" + x1 + "," + y1 + " C" + x1 + "," + (y1 + dy) + " " + x2 + "," + (y2 - dy) + " " + x2 + "," + y2;
        mx = Math.round(x1 * 0.44 + x2 * 0.56);
        my = Math.round(y1 + (y2 - y1) * (siblings.length > 1 ? (0.40 + (sibIdx % 2) * 0.22) : 0.50));
      } else {
        const x1 = a.x + a.w;
        const y1 = a.y + a.h / 2 + sibOffset;
        const x2 = b.x - 6;
        const y2 = b.y + b.h / 2;
        const dx = Math.max(44, Math.abs(x2 - x1) * 0.48);
        d = "M" + x1 + "," + y1 + " C" + (x1 + dx) + "," + y1 + " " + (x2 - dx) + "," + y2 + " " + x2 + "," + y2;
        mx = Math.round((x1 + x2) / 2);
        my = Math.round(y1 * 0.46 + y2 * 0.54);
      }

      svgPaths.push(
        '<path d="' + d + '" fill="none" stroke="' + st.color + '" stroke-width="' + width + '" stroke-opacity="' + opacity + '"' +
        dashAttr + ' marker-end="url(#' + st.marker + ')" />'
      );

      if (e.label) {
        const txt = String(e.label);
        const pillW = Math.max(46, txt.length * 6.4 + 18);
        svgLabels.push(
          '<g opacity="' + opacity + '">' +
            '<rect x="' + (mx - pillW / 2) + '" y="' + (my - 10) + '" width="' + pillW + '" height="20" rx="10" ' +
              'fill="var(--bg-surface)" stroke="' + st.color + '" stroke-width="1.2" />' +
            '<text x="' + mx + '" y="' + (my + 3.5) + '" text-anchor="middle" fill="var(--text-primary)" font-size="10.5" font-weight="600">' +
              esc(txt) +
            "</text>" +
          "</g>"
        );
      }
    });

    document.getElementById("flowSvgLayer").innerHTML =
      '<svg width="' + layout.width + '" height="' + layout.height + '">' +
        "<defs>" +
          markerDef("arrowSky", "#38bdf8") +
          markerDef("arrowEmerald", "#10b981") +
          markerDef("arrowAmber", "#f59e0b") +
          markerDef("arrowRose", "#f43f5e") +
          markerDef("arrowTeal", "#14b8a6") +
        "</defs>" +
        svgPaths.join("") +
      "</svg>";
    document.getElementById("flowLabelsLayer").innerHTML =
      '<svg width="' + layout.width + '" height="' + layout.height + '">' +
        svgLabels.join("") +
      "</svg>";

    const nodesHtml = steps.map((st) => {
      const pos = layout.positions.get(st.id);
      const km = KIND_META[st.kind] || KIND_META.step;
      const lyr = layerById.get(st.layer_id) || { name: st.layer || "Layer", color: "#38bdf8", bg: "rgba(56,189,248,0.12)" };
      const isAct = st.id === state.activeStepId ? " active" : "";
      const offSc = scenarioSet && !scenarioSet.has(st.id) ? " off-scenario" : "";
      const locLabel = basename(st.file) + (st.line_start ? ":" + st.line_start : "");
      const seqNum = activeScenario && scenarioSet.has(st.id)
        ? (activeScenario.steps.indexOf(st.id) + 1) + ". "
        : "";
      return (
        '<div class="step-card kind-' + esc(st.kind || "step") + isAct + offSc + '" tabindex="0" data-step-id="' + esc(st.id) + '" ' +
        'style="left:' + pos.x + "px;top:" + pos.y + 'px">' +
          '<div class="step-card-header">' +
            '<span class="kind-pill ' + km.cls + '">' + km.icon + " " + km.label + "</span>" +
            '<span class="layer-tag" style="background:' + lyr.bg + ";color:" + lyr.color + '">' + esc(lyr.name) + "</span>" +
          "</div>" +
          '<div class="step-card-title">' + esc(seqNum + st.title) + "</div>" +
          '<div class="step-card-sym mono">' + esc(st.symbol) + "</div>" +
          '<div class="step-card-summary">' + esc(st.summary) + "</div>" +
          '<div class="step-file-chip mono" title="' + esc(st.file) + '">' +
            '<span>' + esc(locLabel) + '</span><span aria-hidden="true">↗</span>' +
          "</div>" +
        "</div>"
      );
    }).join("");

    const nodesLayer = document.getElementById("flowNodesLayer");
    nodesLayer.style.width = layout.width + "px";
    nodesLayer.style.height = layout.height + "px";
    nodesLayer.innerHTML = nodesHtml;

    nodesLayer.querySelectorAll(".step-card").forEach((card) => {
      const activate = () => selectStepById(card.dataset.stepId);
      card.addEventListener("click", activate);
      card.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          activate();
        }
      });
    });

    if (fitAfter) fitFlowCanvas(true);
    const curStep = stepById.get(state.activeStepId) || steps[0];
    if (curStep) {
      inspectModule(curStep.file, curStep.line_start, curStep.line_end, curStep.title + " — " + curStep.summary);
    }
  }

  function markerDef(id, color) {
    return (
      '<marker id="' + id + '" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">' +
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="' + color + '" />' +
      "</marker>"
    );
  }

  function selectStepById(stepId) {
    const flow = flowById.get(state.activeFlowId);
    if (!flow) return;
    const st = (flow.steps || []).find((s) => s.id === stepId);
    if (!st) return;
    state.activeStepId = st.id;
    const walkIds = currentWalkOrder(flow);
    const idx = walkIds.indexOf(st.id);
    if (idx >= 0) {
      document.getElementById("stepCounter").textContent = "Step " + (idx + 1) + " / " + walkIds.length;
    }
    document.querySelectorAll("#flowNodesLayer .step-card").forEach((el) => {
      el.classList.toggle("active", el.dataset.stepId === st.id);
    });
    document.getElementById("rightInspector").classList.remove("collapsed");
    inspectModule(st.file, st.line_start, st.line_end, st.title + " — " + st.summary);
  }

  function stepDelta(delta) {
    const flow = flowById.get(state.activeFlowId);
    if (!flow) return;
    const walkIds = currentWalkOrder(flow);
    if (!walkIds.length) return;
    const cur = Math.max(0, walkIds.indexOf(state.activeStepId));
    const next = Math.max(0, Math.min(walkIds.length - 1, cur + delta));
    selectStepById(walkIds[next]);
  }

  function applyTransform() {
    const canvas = document.getElementById("flowCanvas");
    canvas.style.transform = "translate(" + state.panX + "px," + state.panY + "px) scale(" + state.scale + ")";
  }

  function fitFlowCanvas(fitWholeGraph) {
    const vp = document.getElementById("flowViewport");
    const vw = vp.clientWidth || 820;
    const vh = vp.clientHeight || 560;
    const sx = (vw - 36) / Math.max(state.canvasW, 320);
    const sy = (vh - 36) / Math.max(state.canvasH, 300);
    if (fitWholeGraph) {
      state.scale = Math.max(0.42, Math.min(1.0, Math.min(sx, sy)));
      state.panX = Math.max(14, Math.round((vw - state.canvasW * state.scale) / 2));
      state.panY = Math.max(14, Math.round((vh - state.canvasH * state.scale) / 2));
    } else if (state.orient === "TB") {
      state.scale = Math.max(0.68, Math.min(0.98, Math.max(Math.min(sx, sy), Math.min(sx, 0.90))));
      state.panX = Math.max(16, Math.round((vw - state.canvasW * state.scale) / 2));
      state.panY = state.canvasH * state.scale <= vh - 24
        ? Math.max(18, Math.round((vh - state.canvasH * state.scale) / 2))
        : 20;
    } else {
      state.scale = Math.max(0.55, Math.min(1.0, Math.min(sx, sy)));
      state.panX = 24;
      state.panY = Math.max(18, Math.round((vh - state.canvasH * state.scale) / 2));
    }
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
    // Trackpad two-finger scroll pans smoothly; pinch / Cmd+scroll zooms!
    vp.addEventListener("wheel", (e) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) {
        const factor = e.deltaY < 0 ? 1.08 : 0.92;
        state.scale = Math.max(0.35, Math.min(2.2, state.scale * factor));
      } else {
        state.panX -= e.deltaX;
        state.panY -= e.deltaY;
      }
      applyTransform();
    }, { passive: false });

    document.getElementById("zoomInBtn").addEventListener("click", () => {
      state.scale = Math.min(2.2, state.scale * 1.16);
      applyTransform();
    });
    document.getElementById("zoomOutBtn").addEventListener("click", () => {
      state.scale = Math.max(0.35, state.scale * 0.85);
      applyTransform();
    });
    document.getElementById("zoomFitBtn").addEventListener("click", () => fitFlowCanvas(true));
    document.getElementById("orientBtn").addEventListener("click", (e) => {
      state.orient = state.orient === "TB" ? "LR" : "TB";
      e.currentTarget.textContent = state.orient === "TB" ? "Layout: TB ↕" : "Layout: LR ↔";
      renderActiveFlow(true);
    });
    document.getElementById("prevStepBtn").addEventListener("click", () => stepDelta(-1));
    document.getElementById("nextStepBtn").addEventListener("click", () => stepDelta(1));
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
              s.flow_count + (s.flow_count === 1 ? " workflow" : " workflows") +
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
        (flowBtns ? '<div><div class="insp-section-title">Participates in Workflows</div><div class="pill-list">' + flowBtns + "</div></div>" : "") +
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
        state.activeScenarioId = "all";
        const fl = flowById.get(state.activeFlowId);
        const st = fl ? fl.steps.find((s) => s.file === state.selectedFile) : null;
        state.activeStepId = st ? st.id : null;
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
          hits.push({ kind: "Workflow", label: fl.title, sub: fl.steps.length + " nodes · " + fl.subsystem_id, flowId: fl.id });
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
            state.activeScenarioId = "all";
            state.activeStepId = null;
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
        if (e.key === "ArrowRight") stepDelta(1);
        if (e.key === "ArrowLeft") stepDelta(-1);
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
