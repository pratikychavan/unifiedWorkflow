document.body.addEventListener("htmx:afterSwap", (event) => {
  const chip = event.target.querySelector?.(".state-chip");
  if (chip) {
    chip.classList.add("pulse");
  }
  enhanceCollapsibleSections(event.target);
});

document.addEventListener("DOMContentLoaded", () => {
  const chip = document.querySelector(".state-chip");
  if (chip && document.body.dataset.pulseState === "1") {
    chip.classList.add("pulse");
  }
  enhanceCollapsibleSections(document);
  ensureCollapseToolbar();
});

/* —— Collapsible panels / sections —— */

function collapseStorageKey(panel, title) {
  return `causality.collapse:${location.pathname}::${title}`;
}

function readCollapsed(panel, title) {
  try {
    const raw = localStorage.getItem(collapseStorageKey(panel, title));
    if (raw === "1") return true;
    if (raw === "0") return false;
  } catch (_) {
    /* ignore */
  }
  return panel.dataset.collapse === "closed";
}

function writeCollapsed(panel, title, collapsed) {
  try {
    localStorage.setItem(collapseStorageKey(panel, title), collapsed ? "1" : "0");
  } catch (_) {
    /* ignore */
  }
}

function setPanelCollapsed(panel, collapsed) {
  panel.classList.toggle("is-collapsed", collapsed);
  const btn = panel.querySelector(":scope > .panel-toggle");
  if (btn) btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
  const title = panel.dataset.collapseTitle || "";
  if (title) writeCollapsed(panel, title, collapsed);
}

function enhanceCollapsibleSections(root) {
  const scope = root && root.querySelectorAll ? root : document;
  scope.querySelectorAll(".panel, .details-panel, .ide-panel").forEach((panel) => {
    if (panel.dataset.collapse === "off") return;
    if (panel.classList.contains("is-collapsible")) return;

    let heading = panel.querySelector(":scope > h2");
    let toolbar = null;
    if (!heading && panel.classList.contains("ide-panel")) {
      toolbar = panel.querySelector(":scope > .ide-toolbar");
      heading = toolbar?.querySelector("h2") || null;
    }
    if (!heading) return;

    const title = (heading.textContent || "").trim();
    if (!title) return;

    panel.dataset.collapseTitle = title;
    panel.classList.add("is-collapsible");

    const body = document.createElement("div");
    body.className = "panel-body";

    if (toolbar) {
      // IDE: keep toolbar as toggle chrome; body is everything after it
      let node = toolbar.nextSibling;
      while (node) {
        const next = node.nextSibling;
        body.appendChild(node);
        node = next;
      }
      panel.appendChild(body);

      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "panel-toggle panel-toggle-ide";
      toggle.setAttribute("aria-expanded", "true");
      toggle.setAttribute("aria-label", `Toggle ${title}`);
      toggle.innerHTML = '<span class="panel-chevron" aria-hidden="true"></span>';
      const left = toolbar.querySelector(".ide-toolbar-left") || toolbar;
      left.insertBefore(toggle, left.firstChild);
      toggle.addEventListener("click", (e) => {
        e.preventDefault();
        setPanelCollapsed(panel, !panel.classList.contains("is-collapsed"));
      });
    } else {
      const kids = Array.from(panel.childNodes);
      let passedHeading = false;
      kids.forEach((node) => {
        if (node === heading) {
          passedHeading = true;
          return;
        }
        if (passedHeading) body.appendChild(node);
      });

      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "panel-toggle";
      toggle.setAttribute("aria-expanded", "true");
      toggle.innerHTML =
        '<span class="panel-chevron" aria-hidden="true"></span><span class="panel-toggle-label"></span>';
      toggle.querySelector(".panel-toggle-label").appendChild(heading);
      panel.insertBefore(toggle, panel.firstChild);
      panel.appendChild(body);

      toggle.addEventListener("click", () => {
        setPanelCollapsed(panel, !panel.classList.contains("is-collapsed"));
      });
    }

    if (readCollapsed(panel, title)) {
      setPanelCollapsed(panel, true);
    }
  });
}

function ensureCollapseToolbar() {
  const workspace = document.querySelector("main.workspace");
  if (!workspace) return;
  if (workspace.querySelector(".collapse-toolbar")) return;
  const panels = workspace.querySelectorAll(".is-collapsible");
  if (panels.length < 2) return;

  const bar = document.createElement("div");
  bar.className = "collapse-toolbar";
  bar.innerHTML =
    '<button type="button" class="btn secondary" data-collapse-all>Collapse all</button>' +
    '<button type="button" class="btn secondary" data-expand-all>Expand all</button>';

  const head = workspace.querySelector(".page-head");
  if (head && head.nextSibling) {
    workspace.insertBefore(bar, head.nextSibling);
  } else {
    workspace.insertBefore(bar, workspace.firstChild);
  }

  bar.querySelector("[data-collapse-all]")?.addEventListener("click", () => {
    workspace.querySelectorAll(".is-collapsible").forEach((p) => setPanelCollapsed(p, true));
  });
  bar.querySelector("[data-expand-all]")?.addEventListener("click", () => {
    workspace.querySelectorAll(".is-collapsible").forEach((p) => setPanelCollapsed(p, false));
  });
}

window.enhanceCollapsibleSections = enhanceCollapsibleSections;

function removeRow(btn) {
  const row = btn.closest("tr");
  const tbody = row?.parentElement;
  if (!tbody) return;
  if (tbody.querySelectorAll("tr.row-item").length <= 1) {
    row.querySelectorAll("input").forEach((el) => {
      if (el.type === "checkbox") el.checked = false;
      else el.value = "";
    });
    return;
  }
  row.remove();
}

function cloneTemplate(templateId, tableId) {
  const tpl = document.getElementById(templateId);
  const table = document.getElementById(tableId);
  if (!tpl || !table) return;
  const node = tpl.content.cloneNode(true);
  table.querySelector("tbody").appendChild(node);
  reindexRequired(table.closest("form") || document);
}

function addFieldRow() {
  cloneTemplate("field-row-template", "field-rows");
}

function addStateRow() {
  cloneTemplate("state-row-template", "state-rows");
}

function addStateInputMapRow() {
  cloneTemplate("state-input-map-row-template", "state-input-map-rows");
  refreshStateInputMapStateOptions();
}

/** UDF attached to a state key in the States table. */
function udfForStateKey(stateKey) {
  const key = (stateKey || "").trim();
  if (!key) return "";
  const table = document.getElementById("state-rows");
  if (!table) return "";
  for (const tr of table.querySelectorAll("tbody tr.row-item")) {
    const keyInput = tr.querySelector('input[name="state_key"]');
    const udfSelect = tr.querySelector('select[name="state_pipeline"]');
    if (keyInput && keyInput.value.trim() === key && udfSelect) {
      return udfSelect.value || "";
    }
  }
  return "";
}

function syncStateInputMapUdf(stateSelect) {
  const tr = stateSelect?.closest("tr");
  if (!tr) return;
  const udfSelect = tr.querySelector("select.sim-udf, select[name='sim_udf']");
  if (!udfSelect) return;
  const fromState = udfForStateKey(stateSelect.value);
  if (fromState) {
    udfSelect.value = fromState;
  }
}

function refreshStateInputMapStateOptions() {
  const stateTable = document.getElementById("state-rows");
  const mapTable = document.getElementById("state-input-map-rows");
  if (!stateTable || !mapTable) return;
  const states = [];
  stateTable.querySelectorAll("tbody tr.row-item").forEach((tr) => {
    const keyInput = tr.querySelector('input[name="state_key"]');
    const udfSelect = tr.querySelector('select[name="state_pipeline"]');
    const key = (keyInput?.value || "").trim();
    if (!key) return;
    states.push({ key, udf: udfSelect?.value || "" });
  });
  mapTable.querySelectorAll("select.sim-state").forEach((sel) => {
    const current = sel.value;
    sel.innerHTML = '<option value="">— state —</option>';
    states.forEach(({ key, udf }) => {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = key;
      opt.dataset.udf = udf;
      if (key === current) opt.selected = true;
      sel.appendChild(opt);
    });
    if (current && !states.some((s) => s.key === current)) {
      const opt = document.createElement("option");
      opt.value = current;
      opt.textContent = current;
      opt.selected = true;
      sel.appendChild(opt);
    }
  });
}

document.addEventListener("change", (ev) => {
  const t = ev.target;
  if (!(t instanceof HTMLElement)) return;
  if (t.matches('#state-rows select[name="state_pipeline"], #state-rows input[name="state_key"]')) {
    refreshStateInputMapStateOptions();
    document.querySelectorAll("#state-input-map-rows select.sim-state").forEach((sel) => {
      if (sel.value) syncStateInputMapUdf(sel);
    });
  }
  if (t.matches("#state-input-map-rows select.sim-udf, #state-input-map-rows select[name='sim_udf']")) {
    const tr = t.closest("tr");
    const stateKey = (tr?.querySelector("select.sim-state")?.value || "").trim();
    if (!stateKey) return;
    const stateTable = document.getElementById("state-rows");
    stateTable?.querySelectorAll("tbody tr.row-item").forEach((row) => {
      const keyInput = row.querySelector('input[name="state_key"]');
      const udfSelect = row.querySelector('select[name="state_pipeline"]');
      if (keyInput && keyInput.value.trim() === stateKey && udfSelect) {
        udfSelect.value = t.value;
      }
    });
  }
});

function addTransitionRow() {
  cloneTemplate("transition-row-template", "transition-rows");
}

function addEventDefRow() {
  cloneTemplate("event-def-row-template", "event-rows");
}

function addPayloadRow() {
  cloneTemplate("payload-row-template", "payload-rows");
}

function addOutputRow(tableId) {
  cloneTemplate("output-row-template", tableId || "output-rows");
}

function addStepRow() {
  cloneTemplate("step-row-template", "step-rows");
}

function toggleOutputExtras(_select) {
  // Reserved for showing/hiding filename/mime by type; fields stay visible for now.
}

function addInputRow() {
  cloneTemplate("input-row-template", "input-rows");
}

function addMapRow() {
  cloneTemplate("map-row-template", "map-rows");
}

function addAutoRow() {
  cloneTemplate("auto-row-template", "auto-rows");
}

function reindexRequired(root) {
  const scope = root || document;
  scope.querySelectorAll("#field-rows tbody tr.row-item").forEach((tr, i) => {
    const box = tr.querySelector('input[name="field_required_idx"]');
    if (box) box.value = String(i);
  });
}

window.removeRow = removeRow;
window.addFieldRow = addFieldRow;
window.addStateRow = addStateRow;
window.addStateInputMapRow = addStateInputMapRow;
window.syncStateInputMapUdf = syncStateInputMapUdf;
window.refreshStateInputMapStateOptions = refreshStateInputMapStateOptions;
window.addTransitionRow = addTransitionRow;
window.addEventDefRow = addEventDefRow;
window.addPayloadRow = addPayloadRow;
window.addOutputRow = addOutputRow;
window.addStepRow = addStepRow;
window.toggleOutputExtras = toggleOutputExtras;
window.addInputRow = addInputRow;
window.addMapRow = addMapRow;
window.addAutoRow = addAutoRow;
window.reindexRequired = reindexRequired;
