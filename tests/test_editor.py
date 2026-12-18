"""Exercise editor handlers in Node with a small DOM stub and validate every draft."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

import yaml

from home_display.config import parse
from home_display.editor import EDITOR


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class EditorTest(unittest.TestCase):
    def test_layout_management(self):
        layouts = [yaml.safe_load(Path("examples", name + ".yaml").read_text())
                   for name in ("clock-and-countdown", "display", "clock-only")]
        js = EDITOR.split("<script>")[1].split("</script>")[0]
        script = r"""
const assert = require("node:assert/strict");
const elements = new Map();
class Element {
  constructor(title="",value=""){this.value=value;this.style={};this.children=[];}
  replaceChildren(...items){this.children=items;this.value=items[0]?.value ?? "";}
  append(...items){this.children.push(...items);}
  querySelector(id){return document.querySelector(id);}
  setAttribute(k,v){this[k]=v;}
  setCustomValidity(v){this.error=v;}
  reportValidity(){return !this.error;}
}
const document = {createElement:()=>new Element(),querySelector:id=>{
  if (!elements.has(id)) elements.set(id,new Element());
  return elements.get(id);
}};
const Option=Element, drafts=[];
let name="", allow=true, disk=layouts[0];
const prompt=()=>name, confirm=()=>allow;
async function fetch(path,req) {
  if(req.body) {
    const body=JSON.parse(req.body);
    drafts.push(body.layout);
    if(req.method==="PUT") disk=body.layout;
  }
  return {ok:true,json:async()=>({layout:structuredClone(disk),revision:"test",yaml:""})};
}
""" + js + """
setImmediate(async()=>{
  const click=id=>get("#"+id).onclick();
  const go=page=>{pages.value=page;pages.onchange();};
  assert.equal(get("#deck-controls").hidden,true);
  for (const [model,keys] of [["mini",6],["standard",15],["plus",8],["xl",32]]) {
    get("#deck-model").onchange({target:{value:model}});
    assert.equal(get("#deck-keys").children.length,keys);
  }
  get("#deck-model").onchange({target:{value:"plus"}});
  assert.equal(get("#deck-dials").hidden,false);
  const dialFields = get("#deck-dials").children;
  dialFields[1].children[1].value = "Layout";
  const rightAction = dialFields[4].children[1];
  rightAction.value = "select";
  rightAction.onchange();
  dialFields[5].children[1].value = "clock";
  dialFields.at(-1).onclick();
  assert.equal(documentData.deck_dials.main["1"].right.target,"clock");
  get("#deck-model").onchange({target:{value:"mini"}});
  assert.equal(documentData.deck_model,"plus");
  click("undo");
  assert.ok(!documentData.deck_dials);
  name="more";click("deck-new");
  assert.equal(documentData.controls.more[0].target,"main");
  click("undo");
  assert.ok(!Object.hasOwn(documentData.controls,"more"));
  name="Local";click("rename-page");
  assert.equal(documentData.controls.main[0].target,name);
  assert.equal(documentData.pages.countdown[0].settings.return_layout,name);
  go("countdown");
  name="local-time";click("change-id");assert.equal(current()[0].id,"main-timer");
  assert.match(message.textContent,/Local/);
  name="   ";click("change-id");assert.equal(current()[0].id,"main-timer");
  name="  Kitchen timer  ";click("change-id");assert.equal(current()[0].id,"Kitchen timer");
  assert.equal(controls()[2].target,"Kitchen timer");
  assert.equal(controls()[1].target,"countdown");
  click("undo");assert.equal(controls()[2].target,"main-timer");click("redo");
  click("delete-widget");assert.equal(current().length,1);
  name="Lobby";click("new-page");get("#kind").value="clock";click("add-widget");
  allow=false;click("copy-widget");assert.equal(current().length,1);
  allow=true;click("copy-widget");assert.deepEqual(current()[0].rect,[0,0,.5,1]);
  click("undo");assert.deepEqual(current()[0].rect,[0,0,1,1]);
  click("redo");name="West";click("rename-widget");click("default-page");
  name="Other";click("copy-page");assert.equal(current()[1].label,"West");
  assert.equal(new Set(allTiles().map(t=>t.id)).size,allTiles().length);
  click("delete-page");assert.equal(pages.value,"Lobby");
  click("delete-widget");get("#kind").value="text";click("add-widget");
  assert.deepEqual(current()[1].rect,[0,0,.5,.5]);
  await click("save");assert.equal(disk.default,"Lobby");
  disk=layouts[1];disk.pages.focus[0].id="left";await load();
  assert.ok(get("#save").disabled);go("focus");name="zoom";click("change-id");
  assert.ok(!get("#save").disabled);go("clock");
  assert.ok(get("#delete-widget").disabled && get("#default-page").disabled);
  assert.ok(!available("camera") && !available("diagnostics"));
  go("overview");get("#kind").value="camera";click("add-widget");
  assert.equal(current()[2].source,"camera_a");
  disk=layouts[2];await load();get("#kind").value="countdown";click("add-widget");
  assert.ok(documentData.modules.includes("countdown"));
  get("#kind").value="text";click("add-widget");
  const scope=clockSettings.querySelector("div").children.find(f=>f.children?.[0]==="All unlocked pages").children[1];
  scope.checked=true;scope.onchange();
  assert.equal(current()[selected].settings.all_pages,true);
  click("undo");assert.ok(!current()[selected].settings.all_pages);click("redo");
  const before=JSON.stringify(current());
  allow=false;get("#kind").value="overlay";click("add-widget");
  assert.ok(current()[selected].settings.all_pages);
  assert.equal(JSON.stringify(current().slice(0,-1)),before);
  allow=true;click("undo");
  get("#kind").value="date";click("add-widget");
  assert.ok(documentData.modules.includes("date"));
  const fields=clockSettings.querySelector("div").children;
  const format=fields.find(f=>f.children?.[0]==="Format").children[1];
  format.value="YYYY-MM-DD";format.oninput();format.onchange();
  assert.equal(current()[selected].settings.date_format,"YYYY-MM-DD");
  const year=clockSettings.querySelector("div").children.find(f=>f.children?.[0]==="Year").children[1];
  year.value="#112233";year.onchange();
  assert.equal(current()[selected].settings.year_color,"#112233");
  selected=0;draw();
  const minutes=clockSettings.querySelector("div").children.find(f=>f.children?.[0]==="Minutes").children[1];
  minutes.value="#8899aa";minutes.onchange();
  assert.equal(current()[0].settings.digital_minute_color,"#8899aa");
  console.log(JSON.stringify(drafts));
});
"""
        result = subprocess.run(["node"], input="const layouts="+json.dumps(layouts)+";"+script,
                                text=True, stdout=subprocess.PIPE, check=True)
        drafts = json.loads(result.stdout)
        self.assertGreater(len(drafts), 10)
        for draft in drafts:
            parse(yaml.safe_dump(draft))
