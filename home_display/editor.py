"""Browser editor for local layout documents."""
EDITOR = """<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Home Display layouts</title>
<style>
body{font:16px system-ui;background:#10141c;color:#f2f5f8;margin:2rem;max-width:1100px}
button,select,input,textarea{font:inherit;margin:.3rem;background:#242d3b;color:inherit;border:1px solid #586679;padding:.35rem}
#board{position:relative;width:min(100%,900px);aspect-ratio:16/9;background:#1b2331;
background-image:linear-gradient(to right,#374554 1px,transparent 1px),linear-gradient(to bottom,#374554 1px,transparent 1px);
background-size:5% 5%;touch-action:none}
.tile{position:absolute;box-sizing:border-box;background:#275d70;border:1px solid #a5e7dc;padding:.5rem;overflow:hidden;cursor:move}
.handle{position:absolute;right:0;bottom:0;background:#a5e7dc;width:14px;height:14px;cursor:nwse-resize}
textarea{box-sizing:border-box;display:block;width:100%;min-height:18em}
a{color:#a5e7dc}
</style>
<body><a href="/">Home Display</a><h1>Layouts</h1>
<p id="message" aria-live="polite"></p>
<main hidden>
<label>Page <select id="pages"></select></label>
<button id="undo">Undo</button><button id="redo">Redo</button>
<button id="preset">Even grid</button>
<div id="board" aria-label="Layout geometry preview"></div>
<div id="geometry"></div>
<details><summary>YAML</summary><textarea id="yaml" aria-label="Layout YAML"></textarea>
<button id="parse">Use YAML</button></details>
<button id="save">Save</button><button id="discard">Discard</button>
</main>
<script>
const get = selector => document.querySelector(selector);
const board = get("#board"), pages = get("#pages"), yaml = get("#yaml"), message = get("#message");
const geometry = get("#geometry");
let documentData, revision, csrf, selected = -1, drag, undo = [], redo = [], yamlRequest = 0;
const current = () => documentData.pages[pages.value];
const copy = value => JSON.parse(JSON.stringify(value));
const report = error => { message.textContent = error.message; };
async function call(path, method="GET", body) {
  const response = await fetch("/v1/"+path, {method, cache:"no-store",
    headers:{"Content-Type":"application/json","X-CSRF-Token":csrf || ""},
    body:body === undefined ? undefined : JSON.stringify(body)});
  if (!response.ok) throw Error(response.status === 409 ? "Layout changed on disk. Discard to reload before saving." :
    response.status === 423 ? "Unlock the display locally to edit." : "Request failed ("+response.status+")");
  return response.json();
}
function checkpoint() { undo.push(copy(documentData)); redo = []; }
function refreshPages() {
  const previous = pages.value;
  pages.replaceChildren(...Object.keys(documentData.pages).map(name => new Option(name,name)));
  if (Object.hasOwn(documentData.pages,previous)) pages.value = previous;
}
function render() {
  board.replaceChildren();
  current().forEach((tile,index) => {
    const [x,y,w,h] = tile.rect, item = document.createElement("div");
    item.className = "tile";
    Object.assign(item.style,{left:x*100+"%",top:y*100+"%",width:w*100+"%",height:h*100+"%",zIndex:tile.layer || 0});
    item.textContent = tile.label || tile.id;
    const handle = document.createElement("span"); handle.className = "handle"; item.append(handle);
    item.onpointerdown = event => {
      selected = index; checkpoint(); renderGeometry();
      board.setPointerCapture(event.pointerId);
      drag = {index,start:[event.clientX,event.clientY],rect:[...tile.rect],resize:event.target === handle};
    };
    board.append(item);
  });
}
function renderGeometry() {
  geometry.replaceChildren();
  const tile = current()[selected];
  if (!tile) return;
  ["X","Y","Width","Height"].forEach((name,index) => {
    const label = document.createElement("label"), input = document.createElement("input");
    label.textContent = name; input.type = "number"; input.step = ".01";
    input.min = "0"; input.max = "1"; input.value = tile.rect[index]; label.append(input);
    input.onchange = () => {
      const rect = [...tile.rect]; rect[index] = input.valueAsNumber;
      if (!rect.every(Number.isFinite) || Math.min(...rect) < 0 || rect[2] <= 0 || rect[3] <= 0 ||
          rect[0]+rect[2] > 1.000001 || rect[1]+rect[3] > 1.000001) {
        report(Error("Geometry must stay within the display.")); renderGeometry(); return;
      }
      checkpoint(); tile.rect = rect; render(); syncYaml();
    };
    geometry.append(label);
  });
}
function draw() { render(); renderGeometry(); }
const clamp = (n,min,max) => Math.max(min,Math.min(max,n));
const snap = n => Math.round(n*20)/20;
board.onpointermove = event => {
  if (!drag) return;
  const dx = (event.clientX-drag.start[0])/board.clientWidth;
  const dy = (event.clientY-drag.start[1])/board.clientHeight;
  const [x,y,w,h] = drag.rect;
  current()[drag.index].rect = drag.resize ?
    [x,y,clamp(snap(w+dx),.05,1-x),clamp(snap(h+dy),.05,1-y)] :
    [clamp(snap(x+dx),0,1-w),clamp(snap(y+dy),0,1-h),w,h];
  draw();
};
board.onlostpointercapture = () => { drag = undefined; syncYaml(); };
async function syncYaml() {
  const request = ++yamlRequest;
  try {
    const result = await call("editor/format","POST",{layout:documentData});
    if (request === yamlRequest) yaml.value = result.yaml;
  } catch(error) { report(error); }
}
async function load() {
  const result = await call("editor");
  revision = result.revision; documentData = result.layout; yaml.value = result.yaml;
  undo = []; redo = []; selected = -1; refreshPages(); draw(); get("main").hidden = false;
}
pages.onchange = () => { selected = -1; draw(); };
get("#undo").onclick = () => {
  if (!undo.length) return;
  redo.push(copy(documentData)); documentData = undo.pop(); refreshPages(); draw(); syncYaml();
};
get("#redo").onclick = () => {
  if (!redo.length) return;
  undo.push(copy(documentData)); documentData = redo.pop(); refreshPages(); draw(); syncYaml();
};
get("#preset").onclick = () => {
  const tiles = current(), cols = Math.max(1,Math.ceil(Math.sqrt(tiles.length)));
  const rows = Math.max(1,Math.ceil(tiles.length/cols));
  checkpoint();
  tiles.forEach((tile,index) => { tile.rect = [(index%cols)/cols,Math.floor(index/cols)/rows,1/cols,1/rows]; });
  draw(); syncYaml();
};
get("#parse").onclick = async () => {
  try {
    const result = await call("editor/parse","POST",{yaml:yaml.value});
    checkpoint(); documentData = result.layout; selected = -1; refreshPages(); draw();
  } catch(error) { report(error); }
};
get("#discard").onclick = () => load().catch(report);
get("#save").onclick = async () => {
  try {
    await call("editor","PUT",{layout:documentData,revision}); await load();
    message.textContent = "Saved. The display will reload and lock.";
  } catch(error) { report(error); }
};
call("session").then(session => { csrf = session.csrf; return load(); }).catch(report);
</script></body></html>"""
