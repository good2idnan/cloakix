"use strict";
const byId = id => document.getElementById(id);
const examples = {
  "English": "Send the report to nora@example.org or call +971 50 123 4567.",
  "Arabic": "المريض أحمد محمد يحتاج موعدا.",
  "Urdu": "آج صبا اقبال ہسپتال گئیں۔",
  "Roman Urdu": "Mera naam Fatima Noor hai.",
  "Hindi": "मेरा नाम विवेक शर्मा है।",
  "French": "Je m'appelle Marie-Claire D'Aubigné.",
  "German": "Ich heiße Jürgen Groß.",
  "Spanish": "Me llamo Sofía del Campo López."
};
const input = byId("input"), output = byId("output"), samples = byId("samples");
const mask = byId("mask"), copy = byId("copy"), summary = byId("summary");
const mode = byId("mode"), language = byId("language"), choices = byId("choices");
const detection = byId("detection"), choose = byId("choose");
const labels = {PERSON:"Name", MRN:"Medical record", NATIONAL_ID:"National ID", ID_NUMBER:"ID number",
  SOCIAL_HANDLE:"Social handle", IP_ADDRESS:"IP address", URL:"URL", IBAN:"IBAN"};
function label(kind) {
  return labels[kind] || kind[0] + kind.slice(1).toLowerCase().replaceAll("_", " ");
}
let revision = 0, catalog, statusTimer;
function settings() {
  return {mode:mode.value, language:language.value, operator:byId("operator").value,
    categories:Array.from(choices.querySelectorAll(":checked"), box => box.value)};
}
function modelsAvailable() {
  return catalog.profiles[language.value].every(code => ["loaded","loading","cached"].includes(catalog.models[code].state));
}
function configured() {
  return catalog && choices.querySelector(":checked") && (mode.value === "rules" || modelsAvailable());
}
function showModels() {
  const models = byId("models"), help = byId("model-help");
  const hybrid = mode.value === "hybrid";
  models.replaceChildren();
  if (hybrid) {
    for (const code of catalog.profiles[language.value]) {
      const model = catalog.models[code], chip = document.createElement("span");
      chip.className = model.state;
      chip.textContent = model.name + " · " + model.state;
      models.append(chip);
    }
  } else models.textContent = "Rules Only · Patterns and language rules. Some names and places may be missed.";
  help.hidden = modelsAvailable();
  help.textContent = "AI needs local models for this language. Choose another language, use Rules Only or install the models and restart.";
}
async function refreshModels() {
  clearTimeout(statusTimer);
  try {
    const response = await fetch("/api/detection", {cache:"no-store"});
    if (!response.ok) throw Error();
    const info = await response.json();
    if (!catalog) {
      catalog = info;
      for (const kind of catalog.categories) {
        const row = document.createElement("label"), box = document.createElement("input");
        box.type = "checkbox";
        box.value = kind;
        box.checked = true;
        row.append(box, label(kind));
        choices.append(row);
      }
      if (!modelsAvailable()) mode.value = "rules";
      detection.disabled = false;
      reset();
      render();
    } else catalog = info;
    showModels();
    if (Object.values(catalog.models).some(m => m.state === "loading")) watchModels();
  } catch {
    byId("models").textContent = "Model status unavailable. Reload to retry.";
  }
}
function watchModels() {
  clearTimeout(statusTimer);
  if (mode.value === "hybrid") statusTimer = setTimeout(refreshModels, 700);
}
function changeSettings() {
  const count = settings().categories.length, total = catalog.categories.length;
  choose.textContent = count === total ? "All categories" : count + " of " + total;
  const warning = byId("category-warning");
  warning.hidden = count === total;
  warning.textContent = count ? "Unchecked categories may remain visible in previews and downloads." : "Select at least one category.";
  showModels();
  reset();
  resetResults();
}
choose.onclick = () => {
  const panel = byId("categories");
  panel.hidden = !panel.hidden;
  choose.setAttribute("aria-expanded", String(!panel.hidden));
};
byId("all").onclick = () => {
  for (const box of choices.querySelectorAll("input")) box.checked = true;
  changeSettings();
};
detection.onchange = changeSettings;
function highlight(target, text) {
  const fragment = document.createDocumentFragment();
  let offset = 0;
  for (const match of text.matchAll(/\[REDACTED\]|<([A-Z_]+?)(?:_\d+)?>/g)) {
    if (match[1] && !catalog.categories.includes(match[1])) continue;
    const mark = document.createElement("mark");
    mark.dir = "ltr";
    mark.dataset.kind = match[1] || "";
    mark.textContent = match[0];
    fragment.append(text.slice(offset, match.index), mark);
    offset = match.index + match[0].length;
  }
  fragment.append(text.slice(offset));
  target.replaceChildren(fragment);
}
function breakdown(target, result) {
  target.replaceChildren();
  for (const [group, title] of [["counts","Masked"],["kept","Left visible"]]) {
    const entries = Object.entries(result?.[group] || {});
    if (!entries.length) continue;
    const heading = document.createElement("strong");
    heading.textContent = title;
    target.append(heading);
    for (const [kind,count] of entries) {
      const badge = document.createElement("span");
      badge.dataset.kind = group === "kept" ? "visible" : kind;
      badge.textContent = label(kind) + " × " + count;
      target.append(badge);
    }
  }
  target.hidden = !target.childElementCount;
}
for (const name of Object.keys(examples)) samples.add(new Option(name, name));
function reset() {
  revision++;
  output.textContent = "";
  copy.disabled = true;
  summary.textContent = "Ready";
  byId("length").textContent = input.value.length + " / 20,000";
  breakdown(byId("text-counts"));
  mask.disabled = !input.value.trim() || !configured();
}
async function protect() {
  if (mask.disabled) return;
  reset();
  const current = revision;
  mask.disabled = true;
  summary.textContent = "Scanning…";
  watchModels();
  try {
    const response = await fetch("/api/mask", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text: input.value, ...settings()}),
      cache: "no-store"
    });
    const result = await response.json();
    if (current !== revision) return;
    if (!response.ok) {
      summary.textContent = response.status === 403 ? "Blocked by credential policy" :
        result.error === "model_unavailable" ? "AI model unavailable" : "Cannot process this input";
      return;
    }
    highlight(output, result.masked_text);
    breakdown(byId("text-counts"), result);
    const total = Object.values(result.counts).reduce((a,b) => a+b, 0);
    summary.textContent = total + " masked";
    copy.disabled = false;
  } catch {
    if (current === revision) summary.textContent = "Local service unavailable";
  } finally {
    if (mode.value === "hybrid") await refreshModels();
    if (current === revision) mask.disabled = !configured();
  }
}
function sample() {input.value = examples[samples.value]; reset(); protect();}
samples.onchange = sample;
input.oninput = reset;
input.onkeydown = e => {if ((e.ctrlKey || e.metaKey) && e.key === "Enter") protect();};
byId("clear").onclick = () => {input.value = ""; reset(); input.focus();};
copy.onclick = async () => {
  try {await navigator.clipboard.writeText(output.textContent); summary.textContent = "Copied";}
  catch {summary.textContent = "Select and copy the result manually";}
};
mask.onclick = protect;
window.addEventListener("pagehide", () => {input.value = ""; reset();});
window.addEventListener("DOMContentLoaded", () => {
  input.value = examples[samples.value];
  reset();
  refreshModels();
});
