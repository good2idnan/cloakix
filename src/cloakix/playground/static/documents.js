"use strict";

const docs = byId("docs-panel"), textPanel = byId("text-panel");
function workspace(useDocs) {
  docs.hidden = !useDocs;
  textPanel.hidden = useDocs;
  byId("text-tab").setAttribute("aria-pressed", String(!useDocs));
  byId("docs-tab").setAttribute("aria-pressed", String(useDocs));
}
byId("text-tab").onclick = () => workspace(false);
byId("docs-tab").onclick = () => workspace(true);

const formats = ["txt", "csv", "json", "jsonl", "docx", "xlsx", "pdf"];
const languages = {eng:"English / Roman Urdu", ara:"Arabic", urd:"Urdu", hin:"Hindi",
                   fra:"French", deu:"German", spa:"Spanish"};
const drop = byId("drop"), files = byId("files"), rows = byId("rows");
const ocr = byId("ocr"), preserve = byId("preserve"), processFiles = byId("process");
const queue = docs.querySelector(".queue"), review = byId("review");
const fileError = byId("file-error"), zip = byId("zip");
const limit = 1024 * 1024;
let items = [], selected, active, nextId = 1;
const urls = new Set();

async function getLanguages() {
  try {
    const response = await fetch("/api/ocr", {cache:"no-store"});
    const {languages: packs} = await response.json();
    for (const code of packs) if (languages[code]) ocr.add(new Option(languages[code], code));
  } catch { /* Text files still work without Tesseract. */ }
  byId("ocr-info").textContent = ocr.length > 1
    ? "Choose a language for scanned pages. Digital PDFs use their text directly."
    : "To read scans, install the PDF extra and Tesseract language packs, then reload.";
}
getLanguages();

function ready() { return items.filter(item => item.bytes); }
function nameFor(item) { return "masked-" + String(item.id).padStart(2, "0") + "." + item.ext; }

function preview() {
  breakdown(byId("file-counts"), selected);
  review.hidden = !selected;
  byId("selection").textContent = selected?.file.name || "";
  if (!selected) {
    byId("before").textContent = byId("after").textContent = byId("preview-info").textContent = "";
    byId("download").disabled = true;
    return;
  }
  byId("before").textContent = selected?.original ?? (selected?.error || "Mask files to extract the text.");
  byId("after").textContent = selected?.masked ?? (selected?.error || "Your result will appear here.");
  if (selected.bytes) highlight(byId("after"), selected.masked);
  byId("download").disabled = !selected?.bytes;
  byId("preview-info").textContent = !selected?.bytes ? "" :
    (selected.truncated ? "Partial preview · " : "") +
    "Text preview only. Check the downloaded layout and all pages before sharing.";
}
function render() {
  const successes = ready().length, failed = items.filter(i => i.error).length;
  const complete = successes + failed, pending = items.length - complete;
  queue.hidden = !items.length;
  byId("batch-status").textContent = active ? "Processing " + (complete + 1) + " of " + items.length :
    pending ? pending + " waiting · " + successes + " ready" : successes + " ready · " + failed + " failed";
  byId("progress").max = items.length || 1;
  byId("progress").value = complete;
  byId("progress").hidden = !active && !complete;
  for (const control of [ocr, preserve, byId("browse"), byId("demo")]) control.disabled = !!active;
  byId("stop").hidden = !active;
  processFiles.hidden = !!active || (!pending && !failed);
  detection.disabled = !!active || !catalog;
  processFiles.disabled = !configured();
  processFiles.textContent = pending ? "Mask files" : "Retry failed";
  zip.hidden = !successes || !!active;
  zip.textContent = "Download ZIP (" + successes + ")";
  rows.replaceChildren();
  for (const item of items) {
    const row = document.createElement("div"), open = document.createElement("button");
    const ext = document.createElement("b"), name = document.createElement("bdi"), state = document.createElement("span");
    ext.textContent = item.ext.toUpperCase();
    name.textContent = item.file.name;
    state.textContent = item.error || (item.bytes ? item.replacements + " masked" : item.running ? "Processing…" : "Waiting");
    state.className = item.error ? "failed" : item.bytes ? "ready" : "";
    open.append(ext, name, state);
    open.setAttribute("aria-pressed", String(item === selected));
    open.onclick = () => {selected = item; render();};
    row.append(open);
    if (!active) {
      const remove = document.createElement("button");
      remove.textContent = "×";
      remove.setAttribute("aria-label", "Remove " + item.file.name);
      remove.onclick = () => {
        items = items.filter(other => other !== item);
        if (selected === item) selected = items[0];
        render();
      };
      row.append(remove);
    }
    rows.append(row);
  }
  preview();
}

function enqueue(incoming) {
  if (active) return;
  let total = items.reduce((n,i) => n+i.file.size, 0), rejected = 0;
  for (const file of incoming) {
    const ext = file.name.split(".").pop().toLowerCase();
    if (!file.name.includes(".") || !formats.includes(ext) || !file.size ||
        file.size > 16*limit || total+file.size > 48*limit || items.length >= 20) {
      rejected++;
      continue;
    }
    total += file.size;
    items.push({file, ext, id:nextId++});
  }
  fileError.textContent = rejected ? rejected + " skipped. Check file types, empty files and size limits." : "";
  selected ??= items[0];
  render();
}

byId("browse").onclick = () => files.click();
files.onchange = () => {enqueue(files.files); files.value = "";};
byId("demo").onclick = () => enqueue([
  new File(["Dr. Sara Ahmed will meet John Smith in Dubai.\nEmail nora@example.org or call +971 50 123 4567.\nالمريض أحمد محمد يحتاج موعدا."], "visit.txt"),
  new File(["team,contact\nSupport,help@example.org\nSales,sales@example.org"], "teams.csv")
]);
window.addEventListener("dragover", e => e.preventDefault());
window.addEventListener("drop", e => e.preventDefault());
drop.ondragover = e => {e.preventDefault(); if (!active) drop.classList.add("drag");};
drop.ondragleave = () => drop.classList.remove("drag");
drop.ondrop = e => {e.preventDefault(); drop.classList.remove("drag"); enqueue(e.dataTransfer.files);};

const errors = {
  model_unavailable:"AI model unavailable", scan_failed:"Detection failed",
  policy_blocked:"Blocked by credential policy", image_requires_ocr:"Choose an OCR language for scans",
  unsupported_layout:"Unsupported layout", unsupported_object:"Unsupported embedded content",
  ocr_pack_missing:"Install the selected OCR pack", ocr_failed:"Could not read scan",
  font_required:"Install a font for this script", output_mismatch:"Output verification failed",
  install_office:'Run pip install "cloakix[office,pdf]"', install_pdf:'Run pip install "cloakix[office,pdf]"',
  document_limit:"Document exceeds limits", busy:"Service busy. Retry in a moment.",
  unsupported_text:"Try keeping formatting", invalid_header:"Invalid CSV header"
};

async function runBatch() {
  if (active || !configured()) return;
  const options = JSON.stringify(settings());
  const retry = !items.some(i => !i.bytes && !i.error);
  const batch = new AbortController();
  active = batch;
  fileError.textContent = "";
  if (retry) for (const item of items) delete item.error;
  let size = ready().reduce((n,i) => n+i.bytes.length, 0);
  for (const item of items) {
    if (item.bytes || item.error) continue;
    item.running = true;
    selected = item;
    render();
    try {
      watchModels();
      const headers = {"Content-Type":"application/octet-stream", "X-Cloakix-Format":item.ext,
        "X-Cloakix-Settings":options,
        "X-Cloakix-Layout":preserve.checked ? "preserve" : "simple"};
      if (item.ext === "pdf" && ocr.value) headers["X-Cloakix-OCR"] = ocr.value;
      const response = await fetch("/api/document", {method:"POST", headers, body:item.file,
        signal:batch.signal, cache:"no-store"});
      const data = await response.json();
      if (active !== batch) return;
      if (!response.ok) item.error = errors[data.error] || "Cannot process this file";
      else {
        const bytes = Uint8Array.from(atob(data.content), c => c.charCodeAt(0));
        if (size + bytes.length > 64*limit) item.error = "Output limit. Run in a smaller batch.";
        else {
          size += bytes.length;
          Object.assign(item, {bytes, original:data.original, masked:data.masked,
            counts:data.counts, kept:data.kept,
            truncated:data.truncated, replacements:data.replacements});
        }
      }
    } catch {
      if (active !== batch) return;
      item.error = "Local service unavailable";
    } finally {
      item.running = false;
      if (mode.value === "hybrid") await refreshModels();
    }
    if (active !== batch) return;
  }
  if (active === batch) {active = null; selected = ready()[0] || items[0]; render();}
}
processFiles.onclick = runBatch;
function stop() {
  active?.abort();
  active = null;
  for (const item of items) item.running = false;
  render();
}
byId("stop").onclick = stop;
function clearFiles() {
  items = [];
  selected = null;
  files.value = fileError.textContent = "";
  nextId = 1;
  for (const url of urls) URL.revokeObjectURL(url);
  urls.clear();
  stop();
}
byId("clear-files").onclick = clearFiles;
window.addEventListener("pagehide", clearFiles);
function resetResults() {
  items = items.map(({file, ext, id}) => ({file, ext, id}));
  selected = items[0];
  render();
}
ocr.onchange = preserve.onchange = resetResults;

function download(blob, name) {
  const link = document.createElement("a");
  link.download = name;
  const url = URL.createObjectURL(blob);
  urls.add(url);
  link.href = url;
  link.click();
  setTimeout(() => {URL.revokeObjectURL(url); urls.delete(url);}, 30000);
}
byId("download").onclick = () => {
  if (selected?.bytes) download(new Blob([selected.bytes], {type:"application/octet-stream"}),nameFor(selected));
};

// ZIP STORE, limited to the bounded queue and generated ASCII names. No originals.
const crcTable = Uint32Array.from({length:256}, (_, n) => {
  for (let i=0;i<8;i++) n = n&1 ? 0xedb88320 ^ (n>>>1) : n>>>1;
  return n;
});
function archive(entries) {
  const parts = [], index = [];
  let offset = 0, indexSize = 0;
  for (const item of entries) {
    const name = new TextEncoder().encode(nameFor(item)), data = item.bytes;
    let crc = 0xffffffff;
    for (const b of data) crc = crcTable[(crc^b)&255] ^ (crc>>>8);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0,0x04034b50,true);
    local.setUint16(4,20,true);
    local.setUint16(12,0x21,true);
    local.setUint32(14,~crc,true);
    local.setUint32(18,data.length,true);
    local.setUint32(22,data.length,true);
    local.setUint16(26,name.length,true);
    const central = new DataView(new ArrayBuffer(46));
    central.setUint32(0,0x02014b50,true);
    central.setUint16(4,20,true);
    new Uint8Array(central.buffer,6,26).set(new Uint8Array(local.buffer,4));
    central.setUint32(42,offset,true);
    parts.push(local,name,data);
    index.push(central,name);
    offset += 30+name.length+data.length;
    indexSize += 46+name.length;
  }
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0,0x06054b50,true);
  end.setUint16(8,entries.length,true);
  end.setUint16(10,entries.length,true);
  end.setUint32(12,indexSize,true);
  end.setUint32(16,offset,true);
  return new Blob([...parts,...index,end],{type:"application/zip"});
}
zip.onclick = () => download(archive(ready()),"cloakix-masked.zip");
