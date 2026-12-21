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
let revision = 0;
for (const name of Object.keys(examples)) samples.add(new Option(name, name));
function reset() {
  revision++;
  output.textContent = "";
  copy.disabled = true;
  summary.textContent = "Ready";
  byId("length").textContent = input.value.length + " / 20,000";
  mask.disabled = !input.value.trim();
}
async function protect() {
  if (mask.disabled) return;
  reset();
  const current = revision;
  mask.disabled = true;
  summary.textContent = "Scanning…";
  try {
    const response = await fetch("/api/mask", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text: input.value, operator: byId("operator").value}),
      cache: "no-store"
    });
    const result = await response.json();
    if (current !== revision) return;
    if (!response.ok) {
      summary.textContent = response.status === 403 ? "Blocked by credential policy" : "Cannot process this input";
      return;
    }
    output.textContent = result.masked_text;
    summary.textContent = Object.entries(result.counts).map(([k,v]) => k + " × " + v).join("  ·  ") || "No matches";
    copy.disabled = false;
  } catch {
    if (current === revision) summary.textContent = "Local service unavailable";
  } finally {
    if (current === revision) mask.disabled = false;
  }
}
function sample() {input.value = examples[samples.value]; reset(); protect();}
samples.onchange = sample;
byId("operator").onchange = reset;
input.oninput = reset;
input.onkeydown = e => {if ((e.ctrlKey || e.metaKey) && e.key === "Enter") protect();};
byId("clear").onclick = () => {input.value = ""; reset(); input.focus();};
copy.onclick = async () => {
  try {await navigator.clipboard.writeText(output.textContent); summary.textContent = "Copied";}
  catch {summary.textContent = "Select and copy the result manually";}
};
mask.onclick = protect;
window.addEventListener("pagehide", () => {input.value = ""; reset();});
sample();
