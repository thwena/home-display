"""Browser editor for local layout documents."""
import json

from .modules import DECK_MODELS
from .web_theme import WEB_THEME

EDITOR = """<!doctype html>
<html lang="en"><meta name="viewport" content="width=device-width, initial-scale=1"><meta charset="utf-8"><title>Home Display layouts</title>
<style>
__WEB_THEME__
nav{justify-content:space-between;padding:.55rem;background:#19192db3;border:1px solid var(--line);border-radius:.9rem}
nav button[aria-pressed=true]{background:linear-gradient(135deg,#ffffff1b,#a970e535);border-color:#bf9ce876}
.editor-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(18rem,22rem);gap:1rem;align-items:start}
#board{position:relative;aspect-ratio:16/9;touch-action:none;width:100%;margin-inline:auto;
max-width:min(900px,calc(80vh * var(--layout-ratio,1.7778)));isolation:isolate;overflow:hidden;
border:1px solid #a58bc94d;border-radius:.65rem;background:#161627;
background-image:linear-gradient(to right,#a59ac72b 1px,transparent 1px),linear-gradient(to bottom,#a59ac72b 1px,transparent 1px);
background-size:var(--grid-size,5%) var(--grid-size,5%)}
#board[data-snap="0"]{background-image:none}
.tile{position:absolute;background:#534277;border:1px solid #c8a8ed;border-radius:.3rem;padding:.45rem;
overflow:hidden;cursor:move;white-space:nowrap;text-overflow:ellipsis;color:#f4eaff}
.tile.active{outline:2px solid #e2c2ff;outline-offset:-3px;background:#60498a}
.handle{position:absolute;right:0;bottom:0;background:#e2c2ff;width:14px;height:14px;cursor:nwse-resize;border-top-left-radius:.3rem}
#geometry{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.5rem}
#geometry input{width:100%;min-width:0}
#clock-settings{border:1px solid var(--line);border-radius:.7rem;margin:1rem 0 0;padding:.65rem;min-width:0}
#clock-settings label{margin:.25rem}
#clock-settings input[type=number]{width:5.5em}
#clock-settings input[type=color]{width:3em;min-height:32px;padding:.15rem}
select,input,textarea{max-width:100%}
textarea{display:block;width:100%;min-height:18em;margin:.75rem 0;font-family:ui-monospace,monospace}
#message,#id-error{color:#ffe3a5;margin:.65rem 0}
#message:empty,#id-error:empty{display:none}
#delete-widget,#delete-page,#camera-delete,#deck-delete{color:#ffb8c2}
#identity{color:var(--accent);overflow-wrap:anywhere}
#deck-keys{display:grid;grid-template-columns:repeat(3,minmax(0,6rem));gap:.4rem;margin:.5rem 0}
#deck-keys button{aspect-ratio:1;overflow-wrap:anywhere}
#deck-keys button[aria-pressed=true]{border-color:var(--accent);background:#534277}
#deck-fields label:not([hidden]){display:inline-block}
#camera-form label{display:grid;gap:.3rem;margin-bottom:.6rem}
#camera-form input{width:min(32rem,100%)}
details{margin-top:1rem}
summary{cursor:pointer;color:var(--accent)}
.form-footer{margin-top:1rem;justify-content:flex-end}
@media(max-width:880px){.editor-grid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:550px){.shell{width:calc(100% - 1rem)}.header-inner{min-height:58px}
button,select,input{font-size:.9rem}.toolbar,.button-group{gap:.4rem}}
#background-settings{margin-top:1rem}
#background-settings label{display:inline-flex;flex-wrap:wrap;gap:.35rem;align-items:center}
#background-color{width:3.5rem}
#background-photo{max-width:min(100%,20rem)}
#preview-dialog{width:min(96vw,1000px);max-height:94vh;color:inherit;background:var(--panel);
border:1px solid var(--line);border-radius:1rem;padding:1rem}
#preview-dialog::backdrop{background:#080912cc}
#preview-image{display:block;max-width:100%;max-height:75vh;margin-inline:auto}
</style>
<body>
<header><div class="shell header-inner"><a class="brand" href="/">Home Display</a><h1>Layout editor</h1></div></header>
<div class="shell" aria-live="polite">
<p id="message"></p><button id="retry-load" type="button" hidden>Retry loading editor</button>
</div>
<main class="shell" hidden>
<p id="id-error" role="alert"></p>
<nav class="toolbar" aria-label="Editor views">
<div class="button-group"><button id="show-layout" aria-pressed="true">Layouts</button>
<button id="show-cameras" aria-pressed="false">Cameras</button>
<button id="show-deck" aria-pressed="false">Stream Deck</button></div>
<div class="button-group"><button id="undo">Undo</button><button id="redo">Redo</button></div>
</nav>
<section id="layout-view" class="editor-grid" aria-label="Layouts">
<div class="panel"><h2>Canvas</h2>
<div class="toolbar"><label>Page <select id="pages"></select></label>
<button id="new-page">New page</button><button id="rename-page">Rename page</button>
<button id="copy-page">Duplicate page</button><button id="delete-page">Delete page</button>
<button id="default-page">Set as startup</button></div>
<div class="toolbar"><label>Type <select id="kind"></select></label><button id="add-widget">Add widget</button>
<button id="preset">Even grid</button>
<label>Grid snap <select id="grid-snap">
<option value="0">Off</option><option value="0.0025">0.25%</option>
<option value="0.005">0.5%</option><option value="0.01">1%</option>
<option value="0.025">2.5%</option><option value="0.05" selected>5%</option><option value="0.1">10%</option>
</select></label>
<label><input id="show-on-screen-controls" type="checkbox" checked> Show on-screen controls</label>
<label>Lock after display disable (seconds) <input id="sleep-lock-seconds" type="number" min="0" max="86400" step="1" required></label>
</div>
<div class="toolbar"><button id="preview-layout" type="button">Preview layout</button></div>
<div id="board" aria-label="Layout geometry preview"></div>
<details id="rotation-settings">
<summary>Layout rotation</summary>
<div id="rotation-steps"></div>
<button id="add-rotation-step" type="button">Add rotation step</button>
</details>
<details id="background-settings">
<summary>Page background</summary>
<div class="toolbar">
<label>Color <input type="color" id="background-color" value="#10141c"></label>
<label>Photo <input type="file" id="background-photo" accept="image/jpeg,image/png,image/webp"></label>
<button type="button" id="remove-background">Remove photo</button>
<label>Fit <select id="background-fit"><option value="fill">Fill</option><option value="fit">Fit</option></select></label>
<label>Dim <input type="range" id="background-dim" min="0" max="100" value="0"><output id="dim-value">0%</output></label>
</div>
</details>
</div>
<aside class="panel" aria-label="Widget inspector"><h2>Widget inspector</h2>
<div class="toolbar" id="selection"><label>Widget <select id="widgets"></select></label>
<button id="rename-widget">Rename label</button><button id="change-id">Change ID</button><button id="copy-widget">Duplicate widget</button>
<button id="delete-widget">Delete widget</button><span id="identity"></span></div>
<div id="geometry"></div>
<fieldset id="clock-settings" hidden><legend>Widget settings</legend><div></div></fieldset></aside>
</section>
<section class="panel" id="cameras-view" aria-label="Cameras" hidden>
<div class="toolbar"><label>Camera <select id="camera-sources"></select></label></div>
<form id="camera-form">
<label>Source ID <input id="camera-id" required></label>
<label>Main RTSP URL <input id="camera-main" type="url" required placeholder="rtsp://camera-address:554/stream1"></label>
<label>Substream RTSP URL <input id="camera-sub" type="url" placeholder="rtsp://camera-address:554/stream2"></label>
<label>Credential ID <input id="camera-credential" placeholder="Defaults to the source ID"></label>
<p>Use URLs without credentials. Cameras can share a credential ID from your credentials file.</p>
<button id="camera-apply" type="submit">Add source</button>
<button id="camera-delete" type="button" hidden>Delete source</button>
</form>
</section>
<section class="panel" id="deck-view" aria-label="Stream Deck" hidden>
<div class="toolbar"><label>Physical model <select id="deck-model"></select></label></div>
<div class="toolbar"><label><input type="checkbox" id="deck-enabled">Enable physical Stream Deck</label></div>
<div id="deck-controls" hidden>
<div class="toolbar"><label>Button page <select id="deck-pages"></select></label>
<button id="deck-new">New button page</button><button id="deck-delete">Delete button page</button></div>
<div id="deck-keys" aria-label="Stream Deck keys"></div>
<div id="deck-fields"></div>
<div id="deck-dials" hidden></div>
</div>
</section>
<details><summary>YAML</summary><textarea id="yaml" aria-label="Layout YAML"></textarea>
<button id="parse">Use YAML</button></details>
<label><input type="checkbox" id="live-preview"> Allow live output snapshots for signed-in admins</label>
<dialog id="preview-dialog" aria-label="Layout preview">
<div class="toolbar"><button id="close-preview" type="button">Close preview</button></div>
<img id="preview-image" alt="Preview of the selected Home Display layout">
</dialog>
<div class="form-footer"><button id="discard">Discard</button><button id="save">Save</button></div>
</main>
<script>
const get = selector => document.querySelector(selector);
const board = get("#board"), pages = get("#pages"), yaml = get("#yaml"), message = get("#message");
const geometry = get("#geometry"), clockSettings = get("#clock-settings");
let activeView = "layout";
function editorView(view) {
  activeView = view;
  for (const name of ["layout","cameras","deck"]) {
    get("#"+name+"-view").hidden = name !== view;
    get("#show-"+name).setAttribute("aria-pressed", String(name === view));
  }
  if (view === "cameras") renderCameras();
}
get("#show-layout").onclick = () => editorView("layout");
get("#show-cameras").onclick = () => editorView("cameras");
get("#show-deck").onclick = () => editorView("deck");
let documentData, revision, csrf, selected = -1, drag, undo = [], redo = [], yamlRequest = 0;
const current = () => documentData.pages[pages.value];
const copy = value => JSON.parse(JSON.stringify(value));
const report = error => { message.textContent = error.message; };
async function call(path, method="GET", body) {
  const response = await fetch("/v1/"+path, {method, cache:"no-store",
    headers:{"Content-Type":"application/json","X-CSRF-Token":csrf || ""},
    body:body === undefined ? undefined : JSON.stringify(body)});
  if (!response.ok) {
    if (response.status === 400) {
      const error = await response.json().catch(() => null);
      if (typeof error?.detail === "string" && error.detail) throw Error(error.detail);
    }
    throw Error(response.status === 409 ? "Layout changed on disk. Discard to reload before saving." :
      response.status === 423 ? "Wake and unlock Home Display, then retry. You can use the kiosk PIN or an authorized remote unlock." :
      response.status === 401 ? "Sign in from the Home Display page, then return to the editor." :
      "Request failed ("+response.status+")");
  }
  return response.json();
}
function snapshot() { return {layout:copy(documentData),page:pages.value,index:selected}; }
function checkpoint() { undo.push(snapshot()); redo = []; message.textContent = ""; }
function restore(from,to) {
  if (!from.length) return;
  to.push(snapshot());
  const state = from.pop();
  documentData = state.layout;
  finish(state.page,state.index);
}
const kinds = {clock:"Clock", date:"Date", countdown:"Countdown", label:"Plain text", text:"Announcement", camera:"Camera", entity_status:"HA entity status", weather:"Current weather", weather_forecast:"Weather forecast", web_page:"Web page", slideshow:"Slideshow", diagnostics:"Diagnostics"};
const dialActions = dials => Object.values(dials || {}).flatMap(dial =>
  ["left","right","press"].map(event => dial[event]).filter(Boolean)
    .flatMap(step => [step, ...(step.then || [])]));
const keyActions = buttons => buttons.flatMap(button => [button, ...(button.then || [])]);
const controls = (tiles = allTiles()) => keyActions(Object.values(documentData.controls || {}).flat())
  .concat(Object.values(documentData.deck_dials || {}).flatMap(dialActions),
    tiles.flatMap(tile => tile.settings?.expiry_actions || []));
const allTiles = () => Object.values(documentData.pages).flat();
const moduleName = kind => kind === "text" ? "announcements" : kind;
function available(kind) {
  if (kind === "countdown-overlay") return pages.value !== documentData.lock_page && available("countdown");
  if (kind === "overlay" || kind === "lock-overlay") return pages.value !== documentData.lock_page && available("text");
  if (documentData.disabled_modules?.includes(moduleName(kind))) return false;
  if (pages.value === documentData.lock_page && ["camera","diagnostics","entity_status","slideshow"].includes(kind)) return false;
  return kind !== "camera" || Object.keys(documentData.sources || {}).length > 0;
}
function finish(page,index) {
  refreshPages(); pages.value = page; selected = index;
  draw(); syncYaml();
}
function uniqueId(kind, used = new Set(allTiles().map(t => t.id))) {
  let i = 1;
  while (used.has(kind+"-"+i)) i++;
  const id = kind+"-"+i;
  used.add(id);
  return id;
}
function pageName(initial) {
  const name = prompt("Page name",initial)?.trim();
  if (!name) return;
  if (Object.hasOwn(documentData.pages,name) || name === "__proto__") {
    report(Error("Choose a unique page name.")); return;
  }
  return name;
}
function createPage(duplicate) {
  const name = pageName(duplicate ? pages.value+" copy" : "");
  if (!name) return;
  const tiles = duplicate ? copy(current()) : [];
  const used = new Set(allTiles().map(t => t.id));
  for (const tile of tiles) tile.id = uniqueId(tile.kind,used);
  checkpoint(); documentData.pages[name] = tiles;
  if (duplicate && documentData.backgrounds?.[pages.value]) {
    documentData.backgrounds[name] = copy(documentData.backgrounds[pages.value]);
  }
  finish(name,tiles.length ? 0 : -1);
}
get("#new-page").onclick = () => createPage(false);
get("#copy-page").onclick = () => createPage(true);
get("#rename-page").onclick = () => {
  const old = pages.value, name = pageName(old);
  if (!name) return;
  checkpoint();
  documentData.pages = Object.fromEntries(Object.entries(documentData.pages).map(([k,v]) => [k===old ? name : k,v]));
  if (documentData.backgrounds?.[old]) {
    documentData.backgrounds[name] = documentData.backgrounds[old];
    delete documentData.backgrounds[old];
  }
  for (const key of ["default","lock_page"]) if (documentData[key] === old) documentData[key] = name;
  for (const step of documentData.layout_rotation || []) if (step.layout === old) step.layout = name;
  for (const button of controls()) if (button.action === "select" && button.target === old) button.target = name;
  for (const tile of allTiles()) if (tile.settings?.return_layout === old) tile.settings.return_layout = name;
  finish(name,selected);
};
function referenced(removed) {
  const kept = allTiles().filter(t => !removed.includes(t));
  return kept.some(tile => removed.some(t => t.id === tile.settings?.expiry_announcement)) ||
    controls(kept).some(b => b.action.includes(".") && removed.some(t =>
    t.id === b.target && !kept.some(k => k.kind === t.kind && k.id === t.id)));
}
get("#delete-page").onclick = () => {
  const name = pages.value;
  if (controls(allTiles().filter(tile => !current().includes(tile)))
      .some(b => b.action === "select" && b.target === name) || referenced(current()) ||
      allTiles().some(t => !current().includes(t) && t.settings?.return_layout === name))
    return report(Error("Update controls or countdowns referencing this page or its widgets first."));
  const globalCount = current().filter(t => t.settings?.all_pages).length;
  const warning = globalCount ? " This removes "+globalCount+" announcement(s) from all pages." : "";
  if (!confirm("Delete page “"+name+"” and its widgets?"+warning)) return;
  checkpoint(); delete documentData.pages[name];
  if (documentData.layout_rotation) documentData.layout_rotation = documentData.layout_rotation.filter(step => step.layout !== name);
  if (documentData.backgrounds) delete documentData.backgrounds[name];
  finish(documentData.default,documentData.pages[documentData.default].length ? 0 : -1);
};
get("#default-page").onclick = () => {
  checkpoint(); documentData.default = pages.value; finish(pages.value,selected);
};
function freeRect(width,height) {
  if (!current().length) return [0,0,1,1];
  const boxes = current().map(t => t.rect);
  const xs = new Set([0,...boxes.map(([x,y,w]) => x+w)]);
  const ys = new Set([0,...boxes.map(([x,y,w,h]) => y+h)]);
  for (const [w,h] of [[width,height],[.5,.5],[.25,.25],[.1,.1]]) {
    for (const y of ys) for (const x of xs) {
      if (x+w <= 1 && y+h <= 1 && boxes.every(([a,b,c,d]) =>
          x+w <= a || x >= a+c || y+h <= b || y >= b+d)) return [x,y,w,h];
    }
  }
}
function grid() {
  const tiles = current(), cols = Math.ceil(Math.sqrt(tiles.length)), rows = Math.ceil(tiles.length/cols);
  tiles.forEach((t,i) => {t.rect = [(i%cols)/cols,Math.floor(i/cols)/rows,1/cols,1/rows];});
}
function addWidget(original) {
  const choice = get("#kind").value;
  const overlay = !original && ["overlay","lock-overlay","countdown-overlay"].includes(choice);
  if (overlay && !available(choice)) return;
  const kind = overlay ? (choice === "countdown-overlay" ? "countdown" : "text") : original?.kind || get("#kind").value;
  if (!kind || !available(kind)) return;
  const tile = original ? copy(original) : {kind,settings:{}};
  tile.id = uniqueId(kind);
  if (original && tile.label) tile.label += " copy";
  if (!original && kind === "web_page") {
    const url = prompt("HTTPS page URL")?.trim();
    if (!url) return;
    if (!url.startsWith("https://")) return report(Error("Enter an HTTPS page URL."));
    tile.settings.url = url;
  }
  if (!original && kind === "camera") tile.source = Object.keys(documentData.sources)[0];
  if (!original && ["entity_status","weather","weather_forecast"].includes(kind)) {
    const example = kind !== "entity_status" ? "weather.home" : "cover.garage_door";
    const domain = kind !== "entity_status" ? "weather" : "[a-z0-9_]+";
    const id = prompt("Home Assistant entity ID (for example "+example+")")?.trim();
    if (!id) return;
    if (!new RegExp("^"+domain+"[.][a-z0-9_]+$").test(id) || id.length > 255)
      return report(Error("Enter a Home Assistant entity ID such as "+example+"."));
    tile.settings.entity_id = id;
  }
  if (!original && kind === "countdown") tile.settings.duration = 300;
  if (overlay) {
    tile.settings = {all_pages:true,background:"#10141c"};
    if (kind === "countdown") Object.assign(tile.settings, {duration:300,on_expiry:"hide"});
    if (choice === "lock-overlay") tile.settings.show_when_locked = true;
    tile.rect = [.05,.05,.9,.2];
  } else if (!original && kind === "text") tile.settings.text = "Announcement";
  if (!original && kind === "label") tile.settings.text = "Plain text";
  const defaultSize = kind === "slideshow" && !current().length ? 1 : .5;
  const rect = tile.settings?.all_pages ? [...tile.rect] : freeRect(tile.rect?.[2] ?? defaultSize,tile.rect?.[3] ?? defaultSize);
  if (!rect && !confirm("No free space. Reflow this page into an even grid?")) return;
  checkpoint();
  if (documentData.modules && !documentData.modules.includes(moduleName(kind))) documentData.modules.push(moduleName(kind));
  tile.rect = rect; current().push(tile);
  if (!rect) grid();
  finish(pages.value,current().length-1);
}
get("#add-widget").onclick = () => addWidget();
get("#copy-widget").onclick = () => addWidget(current()[selected]);
function invalidId(id) {
  return !id || id !== id.trim() || Array.from(id).length > 120 ||
      Array.from(id).some(c => c.codePointAt(0) < 32 || c.codePointAt(0) === 127);
}
function idError(id, tile) {
  if (invalidId(id))
    return "Use a widget ID of 1–120 characters without outer whitespace or control characters.";
  for (const [page, tiles] of Object.entries(documentData.pages)) {
    if (tiles.some(other => other !== tile && other.id === id))
      return "Widget ID “"+id+"” is already used on page “"+page+"”.";
  }
  return "";
}
function checkIds() {
  const used = new Map();
  let problem = "";
  for (const [page, tiles] of Object.entries(documentData.pages)) {
    for (const tile of tiles) {
      if (used.has(tile.id)) {
        problem = "Duplicate ID “"+tile.id+"” on pages “"+used.get(tile.id)+"” and “"+page+"”. Change one ID before saving.";
        break;
      }
      used.set(tile.id,page);
      if (invalidId(tile.id)) {
        problem = "Invalid widget ID on page “"+page+"”. Select the widget and choose Change ID.";
        break;
      }
    }
    if (problem) break;
  }
  get("#id-error").textContent = problem;
  get("#save").disabled = !!problem;
  return !problem;
}
get("#change-id").onclick = () => {
  const tile = current()[selected], old = tile.id;
  const id = prompt("New widget ID (update any external automations using the old ID)",old)?.trim();
  if (id === undefined || id === old) return;
  const error = idError(id,tile);
  if (error) return report(Error(error));
  checkpoint();
  tile.id = id;
  // Leave shared legacy targets pointing to the remaining widget.
  const prefix = {text:"announcement.",countdown:"countdown.",camera:"camera."}[tile.kind];
  if (prefix && !allTiles().some(t => t.kind === tile.kind && t.id === old)) {
    if (tile.kind === "text") for (const other of allTiles()) {
      if (other.settings?.expiry_announcement === old) other.settings.expiry_announcement = id;
    }
    for (const button of controls()) {
      if (button.action.startsWith(prefix) && button.target === old) button.target = id;
    }
  }
  finish(pages.value,selected);
  message.textContent = "ID changed to “"+id+"”. Update external automations using “"+old+"” after saving.";
};
get("#rename-widget").onclick = () => {
  const tile = current()[selected], name = prompt("Widget label (ID stays unchanged)",tile.label || tile.id);
  if (name === null) return;
  checkpoint(); tile.label = name.trim(); finish(pages.value,selected);
};
get("#delete-widget").onclick = () => {
  const tile = current()[selected];
  if (referenced([tile])) return report(Error("A control still targets this widget. Update the control first."));
  if (!confirm("Delete widget “"+(tile.label || tile.id)+"”?")) return;
  checkpoint(); current().splice(selected,1); finish(pages.value,Math.min(selected,current().length-1));
};
get("#widgets").onchange = event => { selected = Number(event.target.value); draw(); };
function toolbar() {
  checkIds();
  const lock = pages.value === documentData.lock_page, startup = pages.value === documentData.default;
  get("#delete-page").disabled = lock || startup;
  get("#default-page").disabled = lock || startup;
  get("#default-page").textContent = startup ? "Startup page" : lock ? "Lock page" : "Set as startup";
  const menu = get("#kind"), last = menu.value;
  menu.replaceChildren(...Object.entries({...kinds,overlay:"Announcement overlay (all unlocked pages)",
    "countdown-overlay":"Countdown overlay (all unlocked pages)",
    "lock-overlay":"Announcement overlay (including lock screen)"}).map(([kind,name]) => {
    const option = new Option(name,kind); option.disabled = !available(kind); return option;
  }));
  menu.value = last && available(last) ? last : Object.keys(kinds).find(available) || "";
  get("#add-widget").disabled = !menu.value;
  const tile = current()[selected], widgets = get("#widgets");
  widgets.replaceChildren(...current().map((t,i) => new Option(t.label || t.id,i)));
  widgets.selectedIndex = selected;
  get("#selection").style.display = tile ? "flex" : "none";
  get("#identity").textContent = tile ? "ID: "+tile.id : "";
  get("#delete-widget").disabled = lock && current().length === 1;
  get("#copy-widget").disabled = !tile || !available(tile.kind);
  get("#undo").disabled = !undo.length; get("#redo").disabled = !redo.length;
}
function refreshPages() {
  const previous = Object.hasOwn(documentData.pages,pages.value) ? pages.value : documentData.default;
  pages.replaceChildren(...Object.keys(documentData.pages).map(name => new Option(name+(name===documentData.default ? " (startup)" : name===documentData.lock_page ? " (lock)" : ""),name)));
  if (Object.hasOwn(documentData.pages,previous)) pages.value = previous;
}
function render() {
  board.replaceChildren();
  current().forEach((tile,index) => {
    const [x,y,w,h] = tile.rect, item = document.createElement("div");
    item.className = index === selected ? "tile active" : "tile";
    Object.assign(item.style,{left:x*100+"%",top:y*100+"%",width:w*100+"%",height:h*100+"%",zIndex:tile.layer || 0});
    item.textContent = (tile.settings?.all_pages ? (tile.settings.show_when_locked ? "Includes lock screen · " : "All unlocked pages · ") : "") + (tile.label || tile.id);
    const handle = document.createElement("span"); handle.className = "handle"; item.append(handle);
    item.onpointerdown = event => {
      selected = index; toolbar(); renderGeometry(); renderClockSettings();
      for (const child of board.children) child.classList.toggle("active",child===item);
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
    label.textContent = name; input.type = "number"; input.step = gridSnap.value === "0" ? "any" : gridSnap.value;
    input.min = "0"; input.max = "1"; input.value = tile.rect[index]; label.append(input);
    input.onchange = () => {
      const rect = [...tile.rect]; rect[index] = input.valueAsNumber;
      if (!rect.every(Number.isFinite) || Math.min(...rect) < 0 || rect[2] <= 0 || rect[3] <= 0 ||
          rect[0]+rect[2] > 1.000001 || rect[1]+rect[3] > 1.000001) {
        report(Error("Geometry must stay within the display.")); renderGeometry(); return;
      }
      checkpoint(); tile.rect = rect; draw(); syncYaml();
    };
    geometry.append(label);
  });
}
function renderClockSettings() {
  const tile = current()[selected];
  const fields = clockSettings.querySelector("div");
  fields.replaceChildren();
  clockSettings.hidden = !tile;
  if (tile) clockSettings.querySelector("legend").textContent = kinds[tile.kind]+" settings";
  if (clockSettings.hidden) return;

  const settings = tile.settings || {};
  const analog = settings.style === "analog";
  function field(key, title, control, read) {
    const label = document.createElement("label");
    label.append(title, control);
    fields.append(label);
    control.onchange = () => {
      if (!control.reportValidity()) return;
      checkpoint();
      const value = read(control);
      if (value === undefined) delete settings[key];
      else settings[key] = value;
      tile.settings = settings;
      toolbar(); renderClockSettings();
      syncYaml();
    };
  }
  function select(key, label, choices, fallback, convert = value => value) {
    const control = document.createElement("select");
    control.replaceChildren(...choices.map(([value, title]) => new Option(title, value)));
    control.value = settings[key] ?? fallback;
    field(key, label, control, input => convert(input.value));
  }
  function color(key, label, fallback) {
    const control = document.createElement("input");
    control.type = "color";
    control.value = settings[key] ?? fallback;
    field(key, label, control, input => input.value);
  }
  function toggle(key, label, fallback) {
    const control = document.createElement("input");
    control.type = "checkbox";
    control.checked = settings[key] ?? fallback;
    field(key, label, control, input => input.checked);
  }

  function property(key,title,options,fallback) {
    const control = document.createElement("select");
    control.replaceChildren(...options.map(value => new Option(value,value)));
    control.value = tile[key] ?? fallback;
    control.onchange = () => {checkpoint(); tile[key] = control.value; draw(); syncYaml();};
    const label = document.createElement("label"); label.append(title,control); fields.append(label);
  }
  const layer = document.createElement("input");
  layer.type = "number"; layer.value = tile.layer ?? 0;
  layer.onchange = () => {
    if (!Number.isSafeInteger(layer.valueAsNumber)) {layer.value = tile.layer ?? 0; return;}
    checkpoint(); tile.layer = layer.valueAsNumber; draw(); syncYaml();
  };
  const label = document.createElement("label"); label.append("Layer",layer); fields.append(label);
  if (tile.kind === "slideshow") {
    const interval = document.createElement("input");
    interval.type = "number";
    interval.min = "2";
    interval.max = "3600";
    interval.required = true;
    interval.value = settings.interval ?? 10;
    field("interval", "Seconds per photo", interval, control => control.valueAsNumber);
    property("fit", "Fit", ["contain", "cover"], "contain");
    renderSlideshowPhotos(fields, tile);
    return;
  }
  if (tile.kind === "web_page") {
    const input = document.createElement("input");
    input.type = "url";
    input.value = settings.url ?? "";
    field("url", "HTTPS page URL", input, control => control.value.trim());
    toggle("keep_cameras_loaded", "Keep previous camera streams loaded", false);
    toggle("keep_loaded", "Keep page loaded when hidden", true);
    return;
  }
  if (tile.kind === "camera") {
    property("source","Camera source ID",Object.keys(documentData.sources),tile.source);
    property("fit","Fit",["contain","cover"],"contain");
    property("quality","Stream",["auto","main","sub"],"auto");
    toggle("show_label","Show camera label",true);
    toggle("all_pages","All unlocked pages",false);
    toggle("show_by_default","Show camera by default",!settings.all_pages);
    return;
  }
  if (tile.kind === "diagnostics") return;
  if (["entity_status","weather","weather_forecast"].includes(tile.kind)) {
    const input = document.createElement("input");
    input.required = true;
    input.pattern = tile.kind !== "entity_status" ? "weather[.][a-z0-9_]+" : "[a-z0-9_]+[.][a-z0-9_]+";
    input.maxLength = 255;
    input.value = settings.entity_id ?? "";
    field("entity_id","Entity ID",input,el => el.value);
    const caption = document.createElement("input");
    caption.value = tile.label ?? "";
    caption.onchange = () => {
      checkpoint(); tile.label = caption.value.trim(); caption.value = tile.label;
      draw(); syncYaml();
    };
    const captionLabel = document.createElement("label");
    captionLabel.append("Label",caption); fields.append(captionLabel);
    if (tile.kind === "entity_status") {
      select("icon","Icon",[
      ["auto","Automatic"],["lock","Padlock"],["garage","Garage door"],["door","Door"],
      ["window","Window"],["gate","Gate"],["light","Light bulb"],["power","Power"],["text","Text only"]
    ],"auto");
      if (settings.icon !== "text") toggle("show_state","Show state text",true);
    }
    color("foreground","Text color","#f2f5f8"); color("background","Background","#10141c");
    return;
  }
  function partColors(parts) {
    for (const [key,title] of parts) color(key,title,settings.foreground ?? "#f2f5f8");
    const reset = document.createElement("button");
    reset.textContent = "Use main color for all parts";
    reset.onclick = () => {
      checkpoint();
      for (const [key] of parts) delete settings[key];
      tile.settings = settings; draw(); syncYaml();
    };
    fields.append(reset);
  }
  if (tile.kind === "date") {
    const pattern = document.createElement("input"), preview = document.createElement("div");
    const presets = ["dddd, MMMM D, YYYY","ddd, MMM D","MM/DD/YYYY","DD/MM/YYYY","YYYY-MM-DD","MMMM D","dddd"];
    const formats = document.createElement("datalist");
    formats.id = "date-presets";
    for (const format of presets) formats.append(new Option(format,format));
    fields.append(formats);
    pattern.setAttribute("list",formats.id);
    pattern.maxLength = 80;
    pattern.value = settings.date_format ?? presets[0];
    const sample = {dddd:"Thursday",ddd:"Thu",MMMM:"December",MMM:"Dec",M:"12",MM:"12",
                    D:"3",DD:"03",YY:"26",YYYY:"2026"};
    const colors = {d:"weekday_color",M:"month_color",D:"day_color",Y:"year_color"};
    preview.style.cssText = "padding:.6rem;font-size:1.2rem;overflow-wrap:anywhere;white-space:pre-wrap";
    preview.style.background = settings.background || "#10141c";
    pattern.oninput = () => {
      preview.replaceChildren();
      const pieces = pattern.value.split(/(dddd|ddd|MMMM|MMM|MM|M|DD|D|YYYY|YY)/);
      const valid = pieces.length > 1 && !pieces.some((v,i) => i%2===0 && /[a-z%]/i.test(v));
      pattern.setCustomValidity(valid ? "" : "Use date tokens and separators.");
      if (!valid) { preview.textContent = "Use the tokens listed below."; return; }
      pieces.forEach((value,i) => {
        const span = document.createElement("span");
        span.textContent = i%2 ? sample[value] : value;
        span.style.color = settings[i%2 ? colors[value[0]] : "separator_color"] ?? settings.foreground ?? "#f2f5f8";
        preview.append(span);
      });
    };
    field("date_format","Format",pattern,input => input.value);
    const hint = document.createElement("p");
    hint.textContent = "Weekday dddd / ddd • Month MMMM / MMM / MM / M • Day DD / D • Year YYYY / YY";
    fields.append("Sample",preview,hint);
    pattern.oninput();
    const width = document.createElement("input");
    width.type = "number"; width.min = 1; width.max = 100; width.step = "any";
    width.value = settings.size_percent ?? 100;
    field("size_percent","Width (%)",width,input => input.value ? input.valueAsNumber : undefined);
    select("alignment","Align",[["left","Left"],["center","Center"],["right","Right"]],"center");
    color("foreground","Main color","#f2f5f8"); color("background","Background","#10141c");
    partColors([["weekday_color","Weekday"],["month_color","Month"],["day_color","Day"],
                ["year_color","Year"],["separator_color","Separators"]]);
    return;
  }
  if (tile.kind === "text" || tile.kind === "label" || tile.kind === "countdown") {
    const input = document.createElement("input");
    if (tile.kind === "text" || tile.kind === "label") {
      if (tile.kind === "text") {
        toggle("flash","Flash",false);
        if (settings.flash) {
          select("flash_speed","Flash speed",[
            ["0.5","Slow (every 2 seconds)"],["1","Normal (once per second)"],["2","Fast (twice per second)"]
          ],"1",Number);
        }
      }
      if (tile.kind === "text" && pages.value !== documentData.lock_page) {
        const expiryTarget = allTiles().some(other => other.settings?.expiry_announcement === tile.id);
        if (!settings.show_when_locked && !expiryTarget) toggle("all_pages","All unlocked pages",false);
        if (settings.all_pages && !expiryTarget) toggle("show_when_locked","Include lock screen",false);
      }
      if (settings.all_pages) {
        const note = document.createElement("p");
        note.textContent = settings.show_when_locked
          ? "Triggered text can be seen on the lock screen."
          : "Hidden until triggered. Shows above every unlocked page until cleared or expired.";
        fields.append(note);
      } else {
        input.maxLength = 4096; input.value = settings.text ?? "";
        field("text","Text",input,el => el.value);
      }
    } else {
      input.type = "number"; input.min = "0.001"; input.max = "86400"; input.step = "any";
      input.value = settings.duration ?? ""; input.required = true;
      field("duration","Duration (s)",input,el => el.valueAsNumber);
      if (settings.all_pages) toggle("show_when_locked","Include lock screen",false);
      select("on_expiry","On expiry",[["zero","Show zero"],["hide","Hide"]],"zero");
      select("return_layout","Return to",[["","Stay here"],...Object.keys(documentData.pages)
        .filter(n => n !== documentData.lock_page).map(n => [n,n])],"",value => value || undefined);
      const overlays = allTiles().filter(widget => widget.kind === "text" && widget.settings?.all_pages
        && !widget.settings.show_when_locked);
      select("expiry_announcement","Expiry announcement",[["","None"],...overlays.map(widget =>
        [widget.id, widget.label || widget.id])],"",value => value || undefined);
      if (settings.expiry_announcement) {
        const text = document.createElement("input");
        text.maxLength = 4096; text.value = settings.expiry_text ?? "";
        text.placeholder = "Countdown complete";
        field("expiry_text","Expiry message",text,el => el.value || undefined);
        const seconds = document.createElement("input");
        seconds.type = "number"; seconds.min = ".001"; seconds.max = "86400"; seconds.step = "any";
        seconds.value = settings.expiry_seconds ?? 15; seconds.required = true;
        field("expiry_seconds","Announcement duration (s)",seconds,el => el.valueAsNumber);
      }
      if (pages.value !== documentData.lock_page) renderExpiryActions(fields, tile, settings);
    }
    color("foreground","Text color","#f2f5f8"); color("background","Background","#10141c");
    return;
  }
  select("style", "Style", [["digital","Digital"],["analog","Analog"]], "digital");
  if (analog) {
    const handStyles = [["bars","Bars"],["spade","Spade"],["diamond","Diamond"],
      ["beveled-blade","Beveled blade"],["inlaid-sword","Inlaid sword"]];
    select("hand_style", "Shared hand style", handStyles, "bars");
    for (const [key, label, fallback] of [
      ["hour_hand_style","Hour hand","Use shared style"],
      ["minute_hand_style","Minute hand","Use shared style"],
      ["second_hand_style","Second hand","Default (bar)"]
    ]) {
      select(key, label, [["",fallback], ...handStyles], "", value => value || undefined);
    }
    select("face", "Face", [["ticks","Ticks"],["numbers","Numbers"],["railway","Railway"],["minimal","Minimal"],["classic","Classic"],
      ["quarter-numbers","Quarter numbers"],["quarter-diamonds","Quarter diamonds"]], "ticks");
  } else {
    select("format", "Time format", [[12,"12-hour"],[24,"24-hour"]], 24, Number);
  }
  const size = document.createElement("input");
  size.type = "number"; size.min = "1"; size.max = "100"; size.step = "any";
  size.placeholder = "Auto";
  if ("size" in settings && !("size_percent" in settings)) size.placeholder = "Pixels";
  size.value = settings.size_percent ?? "";
  field("size_percent", analog ? "Height (%)" : "Width (%)", size,
        input => input.value === "" ? undefined : input.valueAsNumber);
  color("foreground", "Clock color", "#f2f5f8");
  color("background", "Background", "#10141c");
  if (analog) {
    const classic = settings.face === "classic";
    function handSize(key, label, min, max, fallback) {
      const input = document.createElement("input");
      input.type = "number";
      input.min = min;
      input.max = max;
      input.step = "any";
      input.placeholder = fallback;
      input.value = settings[key] ?? "";
      input.title = min + "–" + max + "% • Clear to restore the default";
      field(key, label, input, el => el.value === "" ? undefined : el.valueAsNumber);
    }
    for (const [hand, length] of [["Hour", classic ? 49 : 50], ["Minute", 72], ["Second", classic ? 79 : 84]]) {
      if (hand === "Second" && !settings.seconds) continue;
      const prefix = hand.toLowerCase();
      handSize(prefix + "_length_percent", hand + " length (% of radius)", 10, 90, length);
      handSize(prefix + "_thickness_percent", hand + " thickness (% of default)", 25, 200, 100);
    }
    color("hour_color", "Hour hand", settings.foreground ?? "#f2f5f8");
    color("minute_color", "Minute hand", settings.foreground ?? "#f2f5f8");
    color("second_color", "Second hand",
          settings.face === "classic" ? "#e54747" : settings.foreground ?? "#f2f5f8");
  }
  if (!analog) {
    partColors([["digital_hour_color","Hours"],["digital_minute_color","Minutes"],
                ["digital_second_color","Seconds"],["separator_color","Colons"],["period_color","AM/PM"]]);
  }
  toggle("seconds", "Seconds", false);
  toggle("date", "Date", true);
}
function selectFirstWidget() { selected = current().length ? 0 : -1; }
const deckModels = __DECK_MODELS__;
let deckPage = "main", deckKey = 0;
const deckActions = {
  select:"Show layout", page:"Open button page", auto:"Auto", pin:"Pin layout",
  "display.disable":"Disable display", "display.enable":"Enable display",
  "tv.wake":"Wake TV", "tv.standby":"TV standby", "tv.show_display":"Show Home Display on TV",
  lock:"Lock", diagnostics:"Diagnostics", fullscreen:"Fullscreen", blank:"Blank", restore:"Restore",
  "countdown.start":"Start countdown", "countdown.pause":"Pause countdown",
  "countdown.resume":"Resume countdown", "countdown.stop":"Stop countdown",
  "countdown.reset":"Reset countdown", "announcement.show":"Show announcement",
  "announcement.clear":"Clear announcement",
  "camera.show":"Show camera", "camera.hide":"Hide camera"
};
function deckTargets(action) {
  if (action === "select") return Object.keys(documentData.pages).filter(name => name !== documentData.lock_page);
  if (action === "page") return Object.keys(documentData.controls || {});
  if (/^(camera|countdown|announcement)[.]/.test(action)) {
    const kind = {camera:"camera",countdown:"countdown",announcement:"text"}[action.split(".")[0]];
    return [...new Set(allTiles().filter(tile => tile.kind === kind).map(tile => tile.id))];
  }
  return null;
}
function layoutTiming(action, spec) {
  const panel = document.createElement("span");
  const modeLabel = document.createElement("label"), secondsLabel = document.createElement("label");
  const mode = document.createElement("select"), seconds = document.createElement("input");
  mode.replaceChildren(new Option("Timed","timed"),new Option("Stay until changed","stay"));
  mode.value = spec?.duration === null ? "stay" : "timed";
  seconds.type = "number"; seconds.min = "0.001"; seconds.max = "86400"; seconds.step = "any";
  seconds.value = spec?.duration ?? 30;
  modeLabel.append("Layout duration",mode); secondsLabel.append("Seconds",seconds);
  panel.append(modeLabel,secondsLabel);
  function refresh() {
    panel.hidden = action.value !== "select";
    secondsLabel.hidden = mode.value !== "timed";
  }
  mode.onchange = refresh;
  refresh();
  return {panel, refresh, write(step) {
    if (step.action !== "select") return true;
    const value = Number(seconds.value);
    if (mode.value === "timed" && !(value > 0 && value <= 86400)) {
      report(Error("Set the layout duration to more than 0 and at most 86400 seconds."));
      return false;
    }
    step.duration = mode.value === "stay" ? null : value;
    return true;
  }};
}
function announcementFields(action, spec) {
  const panel = document.createElement("span");
  const text = document.createElement("input"), seconds = document.createElement("input");
  text.maxLength = 4096; text.value = spec?.text ?? ""; text.placeholder = "Use the widget's text";
  seconds.type = "number"; seconds.min = ".001"; seconds.max = "86400"; seconds.step = "any";
  seconds.value = spec?.expires ?? ""; seconds.placeholder = "Until cleared";
  for (const [title, input] of [["Message",text],["Duration (s)",seconds]]) {
    const label = document.createElement("label");
    label.append(title,input); panel.append(label);
  }
  function refresh() { panel.hidden = action.value !== "announcement.show"; }
  refresh();
  return {panel, text, seconds, refresh, write(step) {
    if (step.action !== "announcement.show") return true;
    if (!text.reportValidity() || !seconds.reportValidity()) return false;
    if (text.value) step.text = text.value; else delete step.text;
    if (seconds.value) step.expires = seconds.valueAsNumber; else delete step.expires;
    return true;
  }};
}
function renderExpiryActions(fields, tile, settings) {
  const group = document.createElement("fieldset"), heading = document.createElement("legend");
  heading.textContent = "Expiry actions";
  group.append(heading);
  const steps = settings.expiry_actions || [];
  function update(next) {
    checkpoint();
    if (next.length) settings.expiry_actions = next;
    else delete settings.expiry_actions;
    tile.settings = settings;
    renderClockSettings();
    syncYaml();
  }
  function targets(action) {
    if (action === "select") return deckTargets(action);
    if (!/^(announcement|countdown)[.]/.test(action)) return null;
    const kind = action.startsWith("countdown.") ? "countdown" : "text";
    return Object.entries(documentData.pages).filter(([name]) => name !== documentData.lock_page)
      .flatMap(([, widgets]) => widgets.filter(widget => widget.kind === kind
        && (action !== "countdown.start" || widget.settings?.duration > 0)).map(widget => widget.id));
  }
  const actions = Object.entries({...deckActions,wait:"Wait"}).filter(([action]) =>
    (["select","auto","lock","wait"].includes(action) || /^(announcement|countdown|display|tv)[.]/.test(action))
      && targets(action)?.length !== 0);
  for (const [index, step] of steps.entries()) {
    const row = document.createElement("fieldset");
    const title = document.createElement("legend");
    title.textContent = "Action "+(index+1);
    row.append(title);
    function saveStep(next) { update(steps.map((item,i) => i === index ? next : item)); }
    function field(label, control, change) {
      const container = document.createElement("label");
      container.append(label,control);
      control.onchange = () => { if (control.reportValidity()) change(); };
      row.append(container);
    }
    const action = document.createElement("select");
    action.replaceChildren(...actions.map(([value,label]) => new Option(label,value)));
    action.value = step.action;
    field("Action", action, () => {
      if (action.value === "wait") return saveStep({action:"wait",seconds:5});
      const target = targets(action.value)?.[0];
      saveStep(target === undefined ? {action:action.value} : {action:action.value,target});
    });
    const choices = targets(step.action);
    if (choices) {
      const target = document.createElement("select");
      target.replaceChildren(...choices.map(value => new Option(value,value)));
      target.value = step.target;
      field("Target", target, () => saveStep({...step,target:target.value}));
    }
    if (step.action === "wait") {
      const seconds = document.createElement("input");
      seconds.type = "number"; seconds.min = ".001"; seconds.max = "86400"; seconds.step = "any";
      seconds.required = true; seconds.value = step.seconds;
      field("Wait (s)",seconds,() => saveStep({...step,seconds:seconds.valueAsNumber}));
    }
    if (step.action === "announcement.show") {
      const message = announcementFields(action, step);
      const save = () => {
        const next = {...step};
        if (message.write(next)) saveStep(next);
      };
      message.text.onchange = message.seconds.onchange = save;
      row.append(message.panel);
    }
    const remove = document.createElement("button");
    remove.type = "button"; remove.textContent = "Remove action";
    remove.onclick = () => update(steps.filter((_,i) => i !== index));
    row.append(remove);
    group.append(row);
  }
  const add = document.createElement("button");
  add.type = "button"; add.textContent = "Add expiry action"; add.disabled = steps.length >= 8;
  add.onclick = () => update([...steps,{action:"auto"}]);
  group.append(add);
  fields.append(group);
}
function waitFields(action, spec) {
  const input = document.createElement("input"), label = document.createElement("label");
  input.type = "number"; input.min = ".001"; input.max = "86400"; input.step = "any";
  input.required = true; input.value = spec?.action === "wait" ? spec.seconds ?? 5 : 5;
  label.append("Wait (s)",input);
  return {label, refresh() { label.hidden = action.value !== "wait"; }, write(step) {
    if (step.action !== "wait") return true;
    if (!input.reportValidity()) return false;
    step.seconds = input.valueAsNumber;
    return true;
  }};
}
function followupFields(panel, initial) {
  const steps = document.createElement("div");
  const actionRows = [];
  const addStep = document.createElement("button");
  addStep.textContent = "Add action";
  function addRow(spec = {}) {
    if (actionRows.length >= 7) return;
    const row = document.createElement("div");
    const selector = document.createElement("select"), choice = document.createElement("select");
    selector.setAttribute("aria-label", "Additional action");
    choice.setAttribute("aria-label", "Additional action target");
    selector.replaceChildren(...Object.entries({...deckActions,wait:"Wait"})
      .filter(([value]) => deckTargets(value)?.length !== 0)
      .map(([value, caption]) => new Option(caption, value)));
    selector.value = spec.action || "auto";
    const timing = layoutTiming(selector, spec);
    const announcement = announcementFields(selector, spec);
    const wait = document.createElement("input"), waitLabel = document.createElement("label");
    wait.type = "number"; wait.min = ".001"; wait.max = "86400"; wait.step = "any";
    wait.required = true; wait.value = spec.action === "wait" ? spec.seconds ?? 5 : 5;
    waitLabel.append("Wait (s)",wait);
    function targets() {
      const options = deckTargets(selector.value);
      choice.hidden = options === null;
      choice.replaceChildren(...(options || []).map(value => new Option(value,value)));
      if (selector.value === spec.action && options?.includes(spec.target)) choice.value = spec.target;
      timing.refresh();
      announcement.refresh();
      waitLabel.hidden = selector.value !== "wait";
    }
    selector.onchange = targets; targets();
    const remove = document.createElement("button");
    remove.textContent = "Remove action";
    const entry = {row, selector, choice, spec, timing, announcement, wait};
    remove.onclick = () => {
      actionRows.splice(actionRows.indexOf(entry),1); row.remove(); addStep.disabled = false;
    };
    row.append("Then",selector,choice,timing.panel,announcement.panel,waitLabel,remove);
    steps.append(row); actionRows.push(entry); addStep.disabled = actionRows.length === 7;
  }
  for (const spec of initial) addRow(spec);
  addStep.onclick = () => addRow();
  panel.append(steps,addStep);
  return () => {
    const following = [];
    for (const {selector,choice,spec,timing,announcement,wait} of actionRows) {
      if (selector.value === "wait") {
        if (!wait.reportValidity()) return null;
        following.push({action:"wait",seconds:wait.valueAsNumber});
        continue;
      }
      const options = deckTargets(selector.value);
      if (options && !options.includes(choice.value)) { report(Error("Select a target for each action.")); return null; }
      const step = selector.value === spec.action ? {...spec} : {};
      step.action = selector.value;
      if (options) step.target = choice.value;
      else delete step.target;
      if (!timing.write(step) || !announcement.write(step)) return null;
      following.push(step);
    }
    return following;
  };
}
function renderDeck() {
  const picker = get("#deck-model");
  picker.replaceChildren(new Option("Choose a model", ""),
    ...Object.entries(deckModels).map(([key, [label]]) => new Option(label, key)));
  picker.value = documentData.deck_model || "";
  const model = deckModels[picker.value];
  const enabled = get("#deck-enabled");
  enabled.disabled = !model;
  enabled.checked = Boolean(model && !documentData.disabled_modules?.includes("streamdeck") &&
    (!documentData.modules || documentData.modules.includes("streamdeck")));
  get("#deck-controls").hidden = !model;
  if (!model) return;
  const [, rows, columns] = model;
  const keyCount = rows * columns;
  get("#deck-keys").style.gridTemplateColumns = "repeat("+columns+",minmax(0,6rem))";
  const controlsMap = documentData.controls || {};
  const names = Object.keys(controlsMap);
  if (!Object.hasOwn(controlsMap, deckPage)) deckPage = "main";
  const buttons = controlsMap[deckPage] || [];
  renderDials(picker.value === "plus" && buttons.length > 0);
  deckKey = Math.min(deckKey, buttons.length, keyCount - 1);
  const pagePicker = get("#deck-pages");
  pagePicker.replaceChildren(...(names.length ? names : ["main"]).map(name => new Option(name, name)));
  pagePicker.value = deckPage;
  get("#deck-delete").disabled = !names.length || (deckPage === "main" && names.length > 1);
  const keys = get("#deck-keys");
  keys.replaceChildren();
  for (let index = 0; index < keyCount; index++) {
    const key = document.createElement("button");
    key.type = "button";
    key.textContent = buttons[index]?.label || (index === buttons.length ? "Add key" : "Empty");
    const appearance = buttons[index];
    if (appearance) {
      key.style.backgroundColor = appearance.background || "#10141c";
      key.style.color = appearance.foreground || "#f2f5f8";
      key.style.fontSize = (appearance.font_size || 18) + "px";
    }
    key.disabled = index > buttons.length;
    key.setAttribute("aria-label", "Key "+(index+1)+": "+key.textContent);
    key.setAttribute("aria-pressed", String(index === deckKey));
    key.onclick = () => { deckKey = index; renderDeck(); };
    keys.append(key);
  }
  const fields = get("#deck-fields");
  fields.replaceChildren();
  const original = buttons[deckKey];
  const label = document.createElement("input");
  label.value = original?.label ?? "";
  label.maxLength = 32;
  label.required = true;
  const action = document.createElement("select");
  action.replaceChildren(...Object.entries({...deckActions,wait:"Wait"})
    .filter(([value]) => deckTargets(value)?.length !== 0)
    .map(([value, caption]) => new Option(caption, value)));
  action.value = original?.action || "auto";
  const target = document.createElement("select");
  const targetLabel = document.createElement("label");
  targetLabel.append("Target", target);
  function updateTargets() {
    const choices = deckTargets(action.value);
    targetLabel.hidden = choices === null;
    target.disabled = choices === null;
    const previous = action.value === original?.action ? original.target : undefined;
    target.replaceChildren(...(choices || []).map(value => new Option(value, value)));
    if (choices?.includes(previous)) target.value = previous;
    timing.refresh();
    announcement.refresh();
    wait.refresh();
  }
  const timing = layoutTiming(action, original);
  const announcement = announcementFields(action, original);
  const wait = waitFields(action, original);
  action.onchange = updateTargets;
  updateTargets();
  function appendField(title, input) {
    const container = document.createElement("label");
    container.append(title, input);
    fields.append(container);
  }
  appendField("Label", label);
  appendField("Action", action);
  fields.append(targetLabel,timing.panel,announcement.panel,wait.label);
  const fontSize = document.createElement("input");
  fontSize.type = "number"; fontSize.min = "8"; fontSize.max = "48"; fontSize.step = "1";
  fontSize.value = original?.font_size ?? 18;
  appendField("Font size", fontSize);
  const keyColors = {};
  for (const [name, caption, fallback] of [
    ["foreground","Text color","#f2f5f8"], ["background","Key background","#10141c"]
  ]) {
    const input = document.createElement("input");
    input.type = "color";
    input.value = original?.[name] ?? fallback;
    appendField(caption, input);
    keyColors[name] = input;
  }
  const readFollowing = followupFields(fields, original?.then || []);
  const apply = document.createElement("button");
  apply.textContent = original ? "Apply key" : "Add key";
  apply.onclick = () => {
    const title = label.value.trim();
    const choices = deckTargets(action.value);
    if (!title || title.length > 32 || (choices && !choices.includes(target.value))) {
      return report(Error("Enter a label and select a valid target."));
    }
    const size = Number(fontSize.value);
    if (!Number.isInteger(size) || size < 8 || size > 48) return report(Error("Use a font size from 8 to 48."));
    const following = readFollowing();
    if (!following) return;
    const button = original?.action === action.value ? {...original} : {};
    Object.assign(button, {label:title, action:action.value, font_size:size,
      foreground:keyColors.foreground.value, background:keyColors.background.value});
    if (following.length) button.then = following;
    else delete button.then;
    if (choices) button.target = target.value;
    else delete button.target;
    if (!timing.write(button) || !announcement.write(button) || !wait.write(button)) return;
    checkpoint();
    if (!documentData.controls) documentData.controls = {};
    if (!Object.hasOwn(documentData.controls, deckPage)) documentData.controls[deckPage] = [];
    documentData.controls[deckPage][deckKey] = button;
    draw(); syncYaml();
  };
  fields.append(apply);
  if (original) {
    const remove = document.createElement("button");
    remove.textContent = "Remove key";
    remove.disabled = buttons.length === 1;
    remove.onclick = () => { checkpoint(); buttons.splice(deckKey, 1); draw(); syncYaml(); };
    fields.append(remove);
    for (const [offset, title] of [[-1, "Move earlier"], [1, "Move later"]]) {
      const move = document.createElement("button");
      const neighbor = deckKey + offset;
      move.textContent = title;
      move.disabled = neighbor < 0 || neighbor >= buttons.length;
      move.onclick = () => {
        checkpoint();
        [buttons[deckKey], buttons[neighbor]] = [buttons[neighbor], buttons[deckKey]];
        deckKey = neighbor; draw(); syncYaml();
      };
      fields.append(move);
    }
  }
}
let dialSlot = "1";
function renderDials(visible) {
  const panel = get("#deck-dials");
  panel.hidden = !visible;
  panel.replaceChildren();
  if (!visible) return;
  const dials = documentData.deck_dials?.[deckPage] || {};
  const original = dials[dialSlot] || {};
  function field(text, input) {
    const label = document.createElement("label");
    label.append(text, input);
    panel.append(label);
  }
  const picker = document.createElement("select");
  picker.replaceChildren(...["1","2","3","4"].map(slot =>
    new Option("Dial "+slot+(dials[slot] ? " · "+dials[slot].label : ""),slot)));
  picker.value = dialSlot;
  picker.onchange = () => { dialSlot = picker.value; renderDials(true); };
  field("Plus dials", picker);
  const label = document.createElement("input");
  label.value = original.label || "";
  label.maxLength = 32;
  field("Strip label", label);
  const mappings = {};
  for (const [event, title] of [["left","Turn left"],["right","Turn right"],["press","Press"]]) {
    const action = document.createElement("select"), target = document.createElement("select");
    action.replaceChildren(new Option("Unassigned",""), ...Object.entries({...deckActions,wait:"Wait"})
      .filter(([value]) => deckTargets(value)?.length !== 0)
      .map(([value, caption]) => new Option(caption,value)));
    action.value = original[event]?.action || "";
    field(title, action);
    field(title+" target", target);
    const announcement = announcementFields(action, original[event]);
    const wait = waitFields(action, original[event]);
    panel.append(announcement.panel,wait.label);
    const update = () => {
      const choices = deckTargets(action.value);
      announcement.refresh();
      wait.refresh();
      target.disabled = !choices;
      target.replaceChildren(...(choices || []).map(value => new Option(value,value)));
      if (action.value === original[event]?.action && choices?.includes(original[event].target)) {
        target.value = original[event].target;
      }
    };
    action.onchange = update;
    update();
    const following = document.createElement("div");
    panel.append(following);
    const readFollowing = followupFields(following, original[event]?.then || []);
    mappings[event] = {action,target,announcement,readFollowing,wait};
  }
  const apply = document.createElement("button");
  apply.textContent = "Apply dial";
  apply.onclick = () => {
    const dial = {label:label.value.trim()};
    for (const [event, {action,target,announcement,readFollowing,wait}] of Object.entries(mappings)) {
      if (!action.value) continue;
      const choices = deckTargets(action.value);
      if (choices && !choices.includes(target.value)) return report(Error("Select a valid dial target."));
      const assignment = original[event]?.action === action.value ? {...original[event]} : {};
      assignment.action = action.value;
      if (choices) assignment.target = target.value;
      else delete assignment.target;
      if (!announcement.write(assignment) || !wait.write(assignment)) return;
      const steps = readFollowing();
      if (!steps) return;
      if (steps.length) assignment.then = steps;
      else delete assignment.then;
      dial[event] = assignment;
    }
    if (Object.keys(dial).length > 1 && (!dial.label || dial.label.length > 32)) {
      return report(Error("Enter a dial label of up to 32 characters."));
    }
    checkpoint();
    if (Object.keys(dial).length > 1) {
      if (!documentData.deck_dials) documentData.deck_dials = {};
      documentData.deck_dials[deckPage] = {...dials, [dialSlot]:dial};
    } else if (documentData.deck_dials?.[deckPage]) {
      delete dials[dialSlot];
      if (!Object.keys(dials).length) delete documentData.deck_dials[deckPage];
    }
    draw(); syncYaml();
  };
  panel.append(apply);
}
get("#deck-model").onchange = event => {
  const name = event.target.value;
  const model = deckModels[name];
  if (name !== "plus" && Object.keys(documentData.deck_dials || {}).length) {
    report(Error("Clear the Plus dial assignments before switching models."));
    renderDeck(); return;
  }
  const capacity = model ? model[1] * model[2] : 6;
  if (Object.values(documentData.controls || {}).some(buttons => buttons.length > capacity)) {
    report(Error("Remove keys that exceed this model’s capacity before switching."));
    renderDeck(); return;
  }
  checkpoint();
  if (model) documentData.deck_model = name;
  else delete documentData.deck_model;
  setDeckEnabled(Boolean(model));
  deckKey = 0; draw(); syncYaml();
};
function setDeckEnabled(enabled) {
  if (documentData.modules) {
    documentData.modules = documentData.modules.filter(name => name !== "streamdeck");
    if (enabled) documentData.modules.push("streamdeck");
  }
  const disabled = (documentData.disabled_modules || []).filter(name => name !== "streamdeck");
  if (!enabled) disabled.push("streamdeck");
  if (disabled.length) documentData.disabled_modules = disabled;
  else delete documentData.disabled_modules;
}
get("#deck-enabled").onchange = event => {
  checkpoint();
  setDeckEnabled(event.target.checked);
  draw();
  syncYaml();
};
get("#deck-pages").onchange = event => { deckPage = event.target.value; deckKey = 0; renderDeck(); };
get("#deck-new").onclick = () => {
  const name = prompt("Name for the new button page")?.trim();
  if (!name) return;
  const map = documentData.controls || {};
  if (Object.hasOwn(map, name) || ["__proto__","constructor","prototype"].includes(name)) {
    return report(Error("Choose a unique button page name."));
  }
  if (name !== "main" && !Object.hasOwn(map, "main")) {
    return report(Error("Add a key to main before creating another button page."));
  }
  checkpoint();
  documentData.controls = {...map, [name]: name === "main"
    ? [{label:"Auto", action:"auto"}] : [{label:"Back", action:"page", target:"main"}]};
  deckPage = name; deckKey = 0; draw(); syncYaml();
};
get("#deck-delete").onclick = () => {
  const map = documentData.controls;
  if (!map || !Object.hasOwn(map, deckPage) || (deckPage === "main" && Object.keys(map).length > 1)) return;
  if (Object.entries(map).some(([name, buttons]) => name !== deckPage &&
      keyActions(buttons).concat(dialActions(documentData.deck_dials?.[name]))
        .some(button => button.action === "page" && button.target === deckPage))) {
    return report(Error("Update buttons that link to this page before deleting it."));
  }
  if (!confirm("Delete button page “"+deckPage+"”?")) return;
  checkpoint(); delete map[deckPage];
  if (documentData.deck_dials) delete documentData.deck_dials[deckPage];
  deckPage = "main"; deckKey = 0; draw(); syncYaml();
};
let cameraSource = "";
function renderCameras() {
  const sources = documentData.sources || {};
  if (!Object.hasOwn(sources,cameraSource)) cameraSource = "";
  const picker = get("#camera-sources");
  picker.replaceChildren(new Option("Add a camera",""),
    ...Object.keys(sources).map(id => new Option(id,id)));
  picker.value = cameraSource;
  const source = cameraSource ? sources[cameraSource] : {};
  get("#camera-id").value = cameraSource;
  get("#camera-main").value = source.main ?? "";
  get("#camera-sub").value = source.sub ?? "";
  get("#camera-credential").value = source.credential_id ?? "";
  get("#camera-apply").textContent = cameraSource ? "Apply source" : "Add source";
  get("#camera-delete").hidden = !cameraSource;
}
get("#camera-sources").onchange = event => {
  cameraSource = event.target.value;
  renderCameras();
};
function validCameraUrl(value) {
  try {
    const url = new URL(value);
    return ["rtsp:","rtsps:"].includes(url.protocol) && !!url.hostname &&
      !url.username && !url.password && !url.search && !url.hash &&
      !value.slice(value.indexOf("://")+3).split("/")[0].includes("@");
  } catch { return false; }
}
get("#camera-form").onsubmit = event => {
  event.preventDefault();
  const id = get("#camera-id").value.trim();
  const main = get("#camera-main").value.trim(), sub = get("#camera-sub").value.trim();
  const credentialId = get("#camera-credential").value.trim();
  const sources = documentData.sources || {};
  if (!id || ["__proto__","constructor","prototype"].includes(id)
      || (id !== cameraSource && Object.hasOwn(sources,id)))
    return report(Error("Choose a unique camera source ID."));
  if (!validCameraUrl(main) || (sub && !validCameraUrl(sub)))
    return report(Error("Enter RTSP or RTSPS URLs without credentials, query strings, or fragments."));
  checkpoint();
  const source = {main};
  if (sub) source.sub = sub;
  if (credentialId) source.credential_id = credentialId;
  documentData.sources = {...sources,[id]:source};
  const renamed = cameraSource && cameraSource !== id;
  if (renamed) {
    delete documentData.sources[cameraSource];
    for (const tile of allTiles()) {
      if (tile.kind === "camera" && tile.source === cameraSource) tile.source = id;
    }
  }
  cameraSource = id;
  draw(); syncYaml();
  if (renamed && !credentialId)
    message.textContent = "Camera ID updated. Set Credential ID to keep using the previous credentials entry.";
};
get("#camera-delete").onclick = () => {
  if (!cameraSource) return;
  if (allTiles().some(tile => tile.kind === "camera" && tile.source === cameraSource))
    return report(Error("Reassign or remove the widgets using this camera before deleting it."));
  checkpoint();
  delete documentData.sources[cameraSource];
  cameraSource = "";
  draw(); syncYaml();
};
const showOnScreenControls = get("#show-on-screen-controls");
showOnScreenControls.onchange = () => {
  checkpoint();
  documentData.show_on_screen_controls = showOnScreenControls.checked;
  draw(); syncYaml();
};
const sleepLockSeconds = get("#sleep-lock-seconds");
sleepLockSeconds.onchange = () => {
  if (!sleepLockSeconds.reportValidity()) return;
  checkpoint(); documentData.sleep_lock_seconds = sleepLockSeconds.valueAsNumber; draw(); syncYaml();
};
const backgroundColor = get("#background-color"), backgroundFit = get("#background-fit");
const backgroundDim = get("#background-dim"), backgroundPhoto = get("#background-photo");
const removePhoto = get("#remove-background"), livePreview = get("#live-preview");
const previewDialog = get("#preview-dialog"), previewImage = get("#preview-image");
let previewUrl = "";
function updateBackground(fields) {
  checkpoint();
  const backgrounds = documentData.backgrounds ??= {};
  backgrounds[pages.value] = {...backgrounds[pages.value], ...fields};
  if (!backgrounds[pages.value].image) delete backgrounds[pages.value].image;
  draw(); syncYaml();
}
function renderRotation() {
  const layouts = Object.keys(documentData.pages).filter(name => name !== documentData.lock_page);
  const steps = documentData.layout_rotation || [];
  const container = get("#rotation-steps");
  const add = get("#add-rotation-step");
  function change(update) {
    checkpoint();
    const next = copy(steps);
    update(next);
    documentData.layout_rotation = next;
    renderRotation();
    syncYaml();
  }
  function button(text, disabled, handler) {
    const item = document.createElement("button");
    item.type = "button";
    item.textContent = text;
    item.disabled = disabled;
    item.onclick = handler;
    return item;
  }
  container.replaceChildren();
  steps.forEach((step, index) => {
    const row = document.createElement("div");
    const layout = document.createElement("select");
    layout.setAttribute("aria-label", "Layout for step " + (index + 1));
    layout.replaceChildren(...layouts.map(name => new Option(name, name)));
    layout.value = step.layout;
    layout.onchange = () => change(next => { next[index].layout = layout.value; });
    const seconds = document.createElement("input");
    seconds.type = "number";
    seconds.min = 1;
    seconds.max = 86400;
    seconds.value = step.seconds;
    seconds.setAttribute("aria-label", "Seconds for step " + (index + 1));
    seconds.onchange = () => {
      if (!seconds.value || !seconds.checkValidity()) {
        seconds.value = step.seconds;
        return;
      }
      change(next => { next[index].seconds = seconds.valueAsNumber; });
    };
    const move = direction => change(next => {
      const other = index + direction;
      [next[index], next[other]] = [next[other], next[index]];
    });
    const timing = document.createElement("label");
    timing.append("Seconds ", seconds);
    row.append(layout, timing, button("Move up", index === 0, () => move(-1)),
      button("Move down", index === steps.length - 1, () => move(1)),
      button("Remove", false, () => change(next => next.splice(index, 1))));
    container.append(row);
  });
  add.disabled = layouts.length === 0;
  add.onclick = () => change(next => next.push({
    layout: layouts.find(name => !steps.some(step => step.layout === name)) || layouts[0],
    seconds: 30
  }));
}

function renderBackground() {
  const background = documentData.backgrounds?.[pages.value] ?? {};
  backgroundColor.value = background.color ?? "#10141c";
  backgroundFit.value = background.fit ?? "fill";
  backgroundDim.value = background.dim ?? 0;
  get("#dim-value").textContent = backgroundDim.value + "%";
  removePhoto.disabled = !background.image;
  board.style.backgroundColor = backgroundColor.value;
  livePreview.checked = documentData.live_preview ?? false;
}
backgroundColor.onchange = () => updateBackground({color:backgroundColor.value});
backgroundFit.onchange = () => updateBackground({fit:backgroundFit.value});
backgroundDim.oninput = () => { get("#dim-value").textContent = backgroundDim.value + "%"; };
backgroundDim.onchange = () => updateBackground({dim:backgroundDim.valueAsNumber});
removePhoto.onclick = () => updateBackground({image:undefined});
livePreview.onchange = () => {
  checkpoint(); documentData.live_preview = livePreview.checked; draw(); syncYaml();
};
async function imageRequest(path, body, type) {
  const response = await fetch("/v1/editor/"+path, {
    method:"POST", cache:"no-store", headers:{"X-CSRF-Token":csrf || "", "Content-Type":type}, body
  });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw Error(response.status === 423 ? "Wake and unlock Home Display, then retry." :
      typeof result.detail === "string" ? result.detail : "Request failed ("+response.status+")");
  }
  return response;
}
function renderSlideshowPhotos(fields, tile) {
  const photos = tile.settings?.images ?? [];
  const gallery = document.createElement("ol");
  function savePhotos(images) {
    checkpoint();
    (tile.settings ??= {}).images = images;
    renderClockSettings();
    syncYaml();
  }
  function button(title, disabled, click) {
    const control = document.createElement("button");
    control.type = "button";
    control.textContent = title;
    control.disabled = disabled;
    control.onclick = click;
    return control;
  }
  photos.forEach((photo, index) => {
    const row = document.createElement("li");
    const thumbnail = document.createElement("img");
    thumbnail.src = "/v1/editor/photo/" + encodeURIComponent(photo);
    thumbnail.alt = "Photo " + (index + 1);
    thumbnail.loading = "lazy";
    thumbnail.width = 96;
    thumbnail.height = 54;
    thumbnail.style.objectFit = "contain";
    row.append(thumbnail);
    const move = offset => {
      const reordered = [...photos];
      [reordered[index], reordered[index + offset]] = [reordered[index + offset], reordered[index]];
      savePhotos(reordered);
    };
    row.append(
      button("Move up", index === 0, () => move(-1)),
      button("Move down", index === photos.length - 1, () => move(1)),
      button("Remove", false, () => savePhotos(photos.filter((_, position) => position !== index)))
    );
    gallery.append(row);
  });
  const upload = document.createElement("input");
  upload.type = "file";
  upload.accept = backgroundPhoto.accept;
  upload.multiple = true;
  upload.disabled = photos.length >= 100;
  const label = document.createElement("label");
  label.append("Add photos", upload);
  fields.append(label, gallery);
  upload.onchange = async () => {
    const files = [...upload.files];
    if (photos.length + files.length > 100) {
      upload.value = "";
      return report(Error("A slideshow supports up to 100 photos."));
    }
    upload.disabled = true;
    const images = [...photos];
    try {
      for (const file of files) {
        const response = await imageRequest("photo", file, "application/octet-stream");
        const {image} = await response.json();
        if (!images.includes(image)) images.push(image);
      }
    } catch (error) {
      report(error);
    } finally {
      if (allTiles().includes(tile) && (tile.settings?.images ?? photos) === photos &&
          images.length > photos.length) savePhotos(images);
      upload.value = "";
      upload.disabled = false;
    }
  };
}
backgroundPhoto.onchange = async () => {
  const photo = backgroundPhoto.files[0];
  if (!photo) return;
  const page = pages.value;
  backgroundPhoto.disabled = true;
  try {
    const response = await imageRequest("photo", photo, "application/octet-stream");
    const result = await response.json();
    if (page !== pages.value) throw Error("Layout selection changed. Select it again before uploading.");
    updateBackground({image:result.image});
    message.textContent = "Photo attached to this draft. Preview layout or save to apply it.";
  } catch(error) { report(error); }
  finally { backgroundPhoto.value = ""; backgroundPhoto.disabled = false; }
};
get("#preview-layout").onclick = async () => {
  const button = get("#preview-layout");
  button.disabled = true;
  try {
    const response = await imageRequest("preview", JSON.stringify({layout:documentData,page:pages.value}),
                                        "application/json");
    previewUrl = URL.createObjectURL(await response.blob());
    previewImage.src = previewUrl;
    previewDialog.showModal();
  } catch(error) { report(error); }
  finally { button.disabled = false; }
};
get("#close-preview").onclick = () => previewDialog.close();
previewDialog.onclose = () => {
  previewImage.removeAttribute("src");
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = "";
};
function draw() {
  showOnScreenControls.checked = documentData.show_on_screen_controls ?? true;
  sleepLockSeconds.value = documentData.sleep_lock_seconds ?? 300;
  toolbar(); renderRotation(); renderBackground(); render(); renderGeometry(); renderClockSettings(); renderDeck();
  if (activeView === "cameras") renderCameras();
}
const clamp = (n,min,max) => Math.max(min,Math.min(max,n));
const gridSnap = get("#grid-snap");
const gridPreference = "home-display.grid-snap";
try {
  const saved = localStorage.getItem(gridPreference);
  if ([...gridSnap.options].some(option => option.value === saved)) gridSnap.value = saved;
} catch { /* Browser storage is optional. */ }
function updateGrid() {
  board.dataset.snap = gridSnap.value;
  board.style.setProperty("--grid-size",Number(gridSnap.value)*100+"%");
}
gridSnap.onchange = () => {
  updateGrid();
  renderGeometry();
  try { localStorage.setItem(gridPreference,gridSnap.value); }
  catch { /* Keep the selected grid for this session. */ }
};
updateGrid();
function snap(value, step) {
  return step ? Math.round(value/step)*step : value;
}
board.onpointermove = event => {
  if (!drag) return;
  if (!drag.changed) {checkpoint(); drag.changed = true;}
  const dx = (event.clientX-drag.start[0])/board.clientWidth;
  const dy = (event.clientY-drag.start[1])/board.clientHeight;
  const [x,y,w,h] = drag.rect;
  const step = Number(gridSnap.value), minimum = Math.min(.05,step || .01);
  current()[drag.index].rect = drag.resize ?
    [x,y,clamp(snap(w+dx,step),minimum,1-x),clamp(snap(h+dy,step),minimum,1-y)] :
    [clamp(snap(x+dx,step),0,1-w),clamp(snap(y+dy,step),0,1-h),w,h];
  draw();
};
board.onlostpointercapture = () => { drag = undefined; syncYaml(); };
async function syncYaml() {
  const request = ++yamlRequest;
  try {
    const result = await call("editor/format","POST",{layout:documentData});
    if (request === yamlRequest) yaml.value = result.yaml;
  } catch(error) { if (request === yamlRequest) report(error); }
}
async function load() {
  const result = await call("editor");
  ++yamlRequest; revision = result.revision; documentData = result.layout; yaml.value = result.yaml;
  const [width,height] = result.layout_size ?? [16,9];
  if (width > 0 && height > 0) {
    board.style.aspectRatio = width + " / " + height;
    board.style.setProperty("--layout-ratio", width / height);
  }
  undo = []; redo = []; refreshPages(); selectFirstWidget(); draw(); get("main").hidden = false;
}
pages.onchange = () => { selectFirstWidget(); draw(); };
get("#undo").onclick = () => restore(undo,redo);
get("#redo").onclick = () => restore(redo,undo);
get("#preset").onclick = () => {checkpoint(); grid(); draw(); syncYaml();};
get("#parse").onclick = async () => {
  try {
    const result = await call("editor/parse","POST",{yaml:yaml.value});
    ++yamlRequest; checkpoint(); documentData = result.layout; refreshPages(); selectFirstWidget(); draw();
  } catch(error) { report(error); }
};
get("#discard").onclick = () => load().catch(report);
get("#save").onclick = async () => {
  if (!checkIds()) return;
  try {
    get("main").inert = true;
    await call("editor","PUT",{layout:documentData,revision});
    message.textContent = "Layout saved.";
    try { await load(); }
    catch (error) { message.textContent = "Saved. Unlock the display and reload to continue editing."; }
  } catch(error) { report(error); }
  finally { get("main").inert = false; }
};
async function openEditor() {
  const retry = get("#retry-load");
  retry.hidden = true;
  message.textContent = "";
  try {
    const session = await call("session");
    csrf = session.csrf;
    await load();
  } catch (error) {
    report(error);
    retry.hidden = false;
  }
}
get("#retry-load").onclick = openEditor;
openEditor();
</script></body></html>""".replace("__WEB_THEME__", WEB_THEME).replace("__DECK_MODELS__", json.dumps(DECK_MODELS))
