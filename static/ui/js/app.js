document.body.addEventListener("htmx:afterSwap", (event) => {
  const chip = event.target.querySelector?.(".state-chip");
  if (chip) {
    chip.classList.add("pulse");
  }
});

document.addEventListener("DOMContentLoaded", () => {
  const chip = document.querySelector(".state-chip");
  if (chip && document.body.dataset.pulseState === "1") {
    chip.classList.add("pulse");
  }
});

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
window.addTransitionRow = addTransitionRow;
window.addEventDefRow = addEventDefRow;
window.addPayloadRow = addPayloadRow;
window.addOutputRow = addOutputRow;
window.addStepRow = addStepRow;
window.toggleOutputExtras = toggleOutputExtras;
window.addMapRow = addMapRow;
window.addAutoRow = addAutoRow;
window.reindexRequired = reindexRequired;
