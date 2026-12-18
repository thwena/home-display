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
#clock-settings{border:1px solid #586679;margin:.75rem 0;padding:.75rem}
#clock-settings label{display:inline-flex;align-items:center;gap:.25rem;margin-right:.5rem}
#clock-settings input[type=number]{width:5em}
#clock-settings input[type=color]{width:3em;height:2em;box-sizing:border-box;padding:.15rem}
</style>
<body><a href="/">Home Display</a><h1>Layouts</h1>
<p id="message" aria-live="polite"></p>
<main hidden>
<label>Page <select id="pages"></select></label>
<button id="undo">Undo</button><button id="redo">Redo</button>
<button id="preset">Even grid</button>
<div id="board" aria-label="Layout geometry preview"></div>
<div id="geometry"></div>
<fieldset id="clock-settings" hidden><legend>Clock settings</legend><div></div></fieldset>
<details><summary>YAML</summary><textarea id="yaml" aria-label="Layout YAML"></textarea>
<button id="parse">Use YAML</button></details>
<button id="save">Save</button><button id="discard">Discard</button>
</main>
<script>
const get = selector => document.querySelector(selector);
const board = get("#board"), pages = get("#pages"), yaml = get("#yaml"), message = get("#message");
const geometry = get("#geometry"), clockSettings = get("#clock-settings");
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
      selected = index; checkpoint(); renderGeometry(); renderClockSettings();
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
function renderClockSettings() {
  const tile = current()[selected];
  const fields = clockSettings.querySelector("div");
  fields.replaceChildren();
  clockSettings.hidden = tile?.kind !== "clock";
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
      renderClockSettings();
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

  select("style", "Style", [["digital","Digital"],["analog","Analog"]], "digital");
  if (analog) {
    select("hand_style", "Hands", [["bars","Bars"],["spade","Spade"],["diamond","Diamond"]], "bars");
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
  toggle("seconds", "Seconds", false);
  toggle("date", "Date", true);
}
function selectFirstClock() { selected = current().findIndex(tile => tile.kind === "clock"); }
function draw() { render(); renderGeometry(); renderClockSettings(); }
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
  undo = []; redo = []; refreshPages(); selectFirstClock(); draw(); get("main").hidden = false;
}
pages.onchange = () => { selectFirstClock(); draw(); };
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
    checkpoint(); documentData = result.layout; refreshPages(); selectFirstClock(); draw();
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
