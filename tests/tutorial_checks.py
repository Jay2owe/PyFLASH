"""tutorial_checks.py - tutorial-kit 1.3 (ui-design skill). Copied into an app's tests folder by
`tutorial_kit.py install --tests <folder>`; do not edit the copy.

Playwright helpers that check an app's tutorials the way BioSchematic's were checked after Jamie
saw outlines that did not surround the buttons:

  walk(page, handle, lesson)    run every step through its own control and report problems:
                                missing or hidden controls, steps the tutorial did not notice,
                                outlines that do not hug the control, cards that cover it
  coverage(page, handle, scope, left_out)
                                controls with an id inside `scope` that no lesson names
  manual_problems(page, manual) the Help window opens, lists pages and its search filters them
  manual_pages / render_manual  build manual-pages.js from guide/*.md (tutorial_kit.py build-manual
                                uses these too), so a test can compare the shipped file offline:
                                assert render_manual(manual_pages(GUIDE, ORDER, EXCLUDE)) == shipped

`handle` is the JavaScript expression for the object AppTutorials.install returned, for example
"window.myApp.tutorials". Everything is measured in CSS pixels at the page's current size.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

# Distance from the edge of the control to the outer edge of the outline: 2px gap + 3px line.
MARGIN_MIN, MARGIN_MAX, EVEN = 2.0, 7.5, 1.5
SIZES = {"laptop": (1366, 768), "desktop": (1920, 1080)}

MEASURE = r"""([handle,objects])=>{
const t=eval(handle),probe=t.probe(),raw=t.aim(),hl=document.getElementById('app-tutorial-highlight');
const vw=document.documentElement.clientWidth,vh=document.documentElement.clientHeight,out={probe,vw,vh,target:null,highlight:null,card:null};
const box=r=>({left:r.left,top:r.top,right:r.right,bottom:r.bottom});
const drawn=n=>!!n&&n.getClientRects().length>0&&(!n.checkVisibility||n.checkVisibility({visibilityProperty:true}));
if(hl&&!hl.hidden&&hl.getClientRects().length)out.highlight=box(hl.getBoundingClientRect());
const card=document.getElementById('app-tutorial-panel');if(card&&!card.hidden&&card.getClientRects().length)out.card=box(card.getBoundingClientRect());
out.objects=[];
if(raw&&objects&&typeof raw.rect!=='function'&&raw.getBoundingClientRect().width*raw.getBoundingClientRect().height>vw*vh*.25){const w=raw.getBoundingClientRect();
  for(const n of raw.querySelectorAll(objects)){const r=n.getBoundingClientRect(),c={left:Math.max(r.left,w.left),top:Math.max(r.top,w.top),right:Math.min(r.right,w.right),bottom:Math.min(r.bottom,w.bottom)};if(c.right-c.left>2&&c.bottom-c.top>2)out.objects.push(c);}}
if(!raw)return out;
if(typeof raw.rect==='function'){const r=raw.rect();out.target={visible:r.width>0&&r.height>0,seen:{left:Math.max(0,r.left),top:Math.max(0,r.top),right:Math.min(vw,r.right),bottom:Math.min(vh,r.bottom)},label:'embedded'};return out;}
const node=window.AppTutorials.standIn(raw),up=n=>n.parentElement||n.getRootNode().host||null;
const full=node.getBoundingClientRect(),clip={left:0,top:0,right:vw,bottom:vh};
for(let p=up(node);p&&p!==document.documentElement;p=up(p)){
  const s=getComputedStyle(p);
  if(s.overflowX!=='visible'||s.overflowY!=='visible'){const r=p.getBoundingClientRect(),l=r.left+p.clientLeft,u=r.top+p.clientTop;
    if(s.overflowX!=='visible'){clip.left=Math.max(clip.left,l);clip.right=Math.min(clip.right,l+p.clientWidth);}
    if(s.overflowY!=='visible'){clip.top=Math.max(clip.top,u);clip.bottom=Math.min(clip.bottom,u+p.clientHeight);}}
  if(s.position==='fixed'||(p.localName==='dialog'&&p.matches(':modal')))break;
}
const seen={left:Math.max(full.left,clip.left),top:Math.max(full.top,clip.top),right:Math.min(full.right,clip.right),bottom:Math.min(full.bottom,clip.bottom)};
out.target={visible:drawn(node)&&full.width>0&&full.height>0,seen,label:node.localName+(node.id?'#'+node.id:'')};
return out;}"""


def margins(found: dict) -> dict | None:
    """Distance from each edge of the visible control out to the outline, or None when either is absent."""
    target, outline = found.get("target"), found.get("highlight")
    if not target or not outline or not target["visible"]:
        return None
    seen = target["seen"]
    if seen["right"] - seen["left"] <= 0 or seen["bottom"] - seen["top"] <= 0:
        return None
    return {"left": seen["left"] - outline["left"], "top": seen["top"] - outline["top"],
            "right": outline["right"] - seen["right"], "bottom": outline["bottom"] - seen["bottom"]}


def _overlap(a: dict, b: dict) -> bool:
    return min(a["right"], b["right"]) - max(a["left"], b["left"]) > 2 and min(a["bottom"], b["bottom"]) - max(a["top"], b["top"]) > 2


def outline_faults(found: dict) -> list[str]:
    """The outline must sit an even small distance outside the visible control, inside the window."""
    wrong = []
    target, outline = found.get("target"), found.get("highlight")
    seen = target and target["visible"] and target["seen"]
    if seen and seen["right"] - seen["left"] >= 1 and seen["bottom"] - seen["top"] >= 1 and not outline:
        wrong.append("no outline round a visible control")
    if outline and (outline["left"] < -.5 or outline["top"] < -.5 or outline["right"] > found["vw"] + .5 or outline["bottom"] > found["vh"] + .5):
        wrong.append("outline runs off the window")
    gap = margins(found)
    if gap:
        # An edge clamped at the window border is allowed to be tighter.
        clamped = {"left": outline["left"] <= .5, "top": outline["top"] <= .5,
                   "right": outline["right"] >= found["vw"] - .5, "bottom": outline["bottom"] >= found["vh"] - .5}
        free = [side for side in gap if not clamped[side]]
        for side in free:
            if not MARGIN_MIN <= gap[side] <= MARGIN_MAX:
                wrong.append(f"outline {side} margin {gap[side]:.1f}px")
        if free and max(gap[s] for s in free) - min(gap[s] for s in free) > EVEN:
            wrong.append("outline margins uneven: " + ", ".join(f"{s} {gap[s]:.1f}" for s in free))
    return wrong


def card_faults(found: dict) -> list[str]:
    """The card must stay inside the window, must not hide a small control the step points at, and on a
    step about the whole page must not cover the objects drawn on it."""
    card, wrong = found.get("card"), []
    if not card:
        return wrong
    if card["left"] < -.5 or card["top"] < -.5 or card["right"] > found["vw"] + .5 or card["bottom"] > found["vh"] + .5:
        wrong.append("card runs off the window")
    if any(_overlap(card, item) for item in found.get("objects") or []):
        wrong.append("card covers the drawing")
    target = found.get("target")
    aim = found.get("highlight") or (target and target["visible"] and target["seen"])
    if aim and (aim["right"] - aim["left"]) * (aim["bottom"] - aim["top"]) < found["vw"] * found["vh"] * .25 and _overlap(card, aim):
        wrong.append("card covers the control")
    return wrong


def measure(page, handle: str, objects: str | None = None) -> dict:
    """Outline, card and target boxes for the current step. `objects` selects the things drawn inside a
    whole-page target (the card must not cover them)."""
    page.wait_for_timeout(120)  # two animation frames and one 4-per-second check
    return page.evaluate(MEASURE, [handle, objects])


def walk(page, handle: str, lesson: str, perform: bool | None = None, settle_ms: int = 350,
         objects: str | None = None) -> dict:
    """Run one lesson from first step to last through its own controls. Returns {steps, problems}."""
    info = page.evaluate("([h,id])=>eval(h).all().find(item=>item.id===id)", [handle, lesson])
    assert info, f"no tutorial called {lesson}"
    perform = (not info["external"]) if perform is None else perform
    page.evaluate("([h,id])=>eval(h).start(id)", [handle, lesson])
    steps, problems, by_hand = [], [], False
    for number in range(info["steps"]):
        page.wait_for_timeout(settle_ms)
        seen = page.evaluate("(h)=>eval(h).probe()", handle)
        if not seen or seen["step"] != number + 1:
            problems.append(f"{lesson}: expected step {number + 1}, tutorial is at {seen and seen['step']}")
            break
        label = f"{lesson} step {number + 1} ({seen['title']})"
        found = measure(page, handle, objects)
        if seen["wants"] and not seen["found"] and (perform or number == 0):
            problems.append(label + ": its control does not exist")
        if perform and not by_hand and seen["wants"] and not seen["visible"]:
            problems.append(label + ": its control is not on screen")
        problems += [label + ": " + fault for fault in outline_faults(found) + card_faults(found)]
        result = page.evaluate("([h,p])=>eval(h).auto(p)", [handle, perform])
        steps.append({**seen, **result, "measured": found})
        if result.get("error"):
            problems.append(label + ": " + result["error"])
        by_hand = by_hand or result.get("manual")
        if result.get("expects") and result.get("how") == "next":
            problems.append(label + ": the tutorial did not notice the step being done")
    page.wait_for_timeout(300)
    if page.evaluate("(h)=>eval(h).current()", handle):
        problems.append(lesson + ": still running after the last step")
        page.evaluate("(h)=>eval(h).stop()", handle)
    return {"steps": steps, "problems": problems}


def coverage(page, handle: str, scope: str = "body", left_out: dict | None = None, attribute: str = "id",
             actions: list[str] | None = None) -> dict:
    """What no lesson names as an action or in `covers`. With `actions` (the app's action registry, the
    preferred source: every action a user or agent can run), every action must be named. Without it, every
    control inside `scope` carrying `attribute` (id by default; use data-action etc.) must be. Controls in
    `scope` with no such attribute are reported as `unnamed` so they can be given one. A control a step only
    outlines by '#id' counts as taught; `unknown` lists only `action`/`covers` names missing from the page, since
    an outlined control may exist only in a later state. `left_out` maps a name to the reason it is deliberately
    absent."""
    found = page.evaluate(r"""([h,scope,attr,actions])=>{const t=eval(h),covered=new Set(t.covered()),named=t.named?t.named():[...covered];
      const tut=n=>n.closest('#app-tutorials,#app-tutorial-panel,#app-manual')||/^app-(manual|tutorial)/.test(n.id||'');
      const drawn=n=>n.getClientRects().length>0;
      const controls=[...document.querySelectorAll(scope)].flatMap(root=>[...root.querySelectorAll('button,input,select,textarea,summary,[role=button],[role=tab]')]).filter(n=>!tut(n));
      const names=[...new Set(actions||controls.map(n=>n.getAttribute(attr)).filter(Boolean))];
      // A button inside a named choice row (a list shown as buttons) belongs to that named control.
      const unnamed=controls.filter(n=>drawn(n)&&!n.getAttribute(attr)&&!n.closest('[role=radiogroup],[data-options-for]')).slice(0,50)
        .map(n=>n.localName+(n.className&&typeof n.className==='string'?'.'+n.className.trim().split(/\s+/).join('.'):'')+' "'+(n.textContent||n.value||n.getAttribute('aria-label')||'').trim().slice(0,40)+'"');
      // [data-tab="progress"] is one value of the registered family [data-tab].
      const family=name=>{const m=/^\[([\w-]+)\s*[~|^$*]?=/.exec(name);return m?'['+m[1]+']':name;};
      const exists=name=>{if(document.getElementById(name))return true;try{return Boolean(document.querySelector(name));}catch{return false;}};
      return {controls:names,missing:names.filter(name=>!covered.has(name)),unknown:named.filter(name=>!(actions&&(actions.includes(name)||actions.includes(family(name))))&&!exists(name)),
        unnamed,lessons:t.all().length};}""",
                          [handle, scope, attribute, actions])
    left_out = left_out or {}
    found["missing"] = sorted(set(found["missing"]) - set(left_out))
    return found


def manual_problems(page, manual: str, query: str) -> list[str]:
    """Open the Help window, check it lists pages and shows one, and that searching `query` narrows the list."""
    wrong = []
    page.evaluate("(m)=>eval(m).open()", manual)
    page.wait_for_timeout(250)
    topics = page.locator("#app-manual-topics .app-manual-topic").count()
    if not topics:
        wrong.append("the manual lists no pages")
    if not page.locator("#app-manual-page h2").count():
        wrong.append("the manual shows no page title")
    page.fill("#app-manual-search", query)
    page.wait_for_timeout(400)
    narrowed = page.locator("#app-manual-topics .app-manual-topic").count()
    if not 0 < narrowed <= topics:
        wrong.append(f"searching '{query}' left {narrowed} of {topics} pages")
    page.evaluate("(m)=>eval(m).close()", manual)
    return wrong


# ---------------------------------------------------------------- manual pages
LINK = re.compile(r"\]\(([A-Za-z0-9_-]+)\.md(?:#[^)]*)?\)")
FIRST = ("overview", "quickstart", "basics")


def _title(topic: str, text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            if not line.startswith("# "):
                raise ValueError(f"{topic}.md must open with a '# ' title line")
            return line[2:].strip()
    raise ValueError(f"{topic}.md is empty")


def manual_pages(guide: Path, order: list[str] | None = None, exclude: list[str] | None = None) -> dict:
    """The manual's pages from guide/*.md: every page except README and excluded (maintainer) pages,
    in the given order, then overview/quickstart/basics, then alphabetical. Raises on broken links."""
    exclude = set(exclude or [])
    pages = {path.stem: path.read_text(encoding="utf-8") for path in sorted(guide.glob("*.md")) if path.stem.lower() != "readme"}
    unknown = sorted((set(order or []) | exclude) - set(pages))
    if unknown:
        raise ValueError("Unknown guide pages named in order/exclude: " + ", ".join(unknown))
    keep = [topic for topic in pages if topic not in exclude]
    ranked = [t for t in (order or []) if t in keep]
    ranked += [t for t in FIRST if t in keep and t not in ranked]
    ranked += sorted(t for t in keep if t not in ranked)
    broken = [(topic, target) for topic in ranked for target in LINK.findall(pages[topic]) if target not in keep]
    if broken:
        raise ValueError("Links to pages the manual does not show: "
                         + ", ".join(f"{a}.md -> {b}.md" for a, b in broken))
    return {"topics": [{"topic": t, "title": _title(t, pages[t]), "content": pages[t].replace("\r\n", "\n")} for t in ranked]}


def render_manual(data: dict) -> str:
    body = json.dumps(data, ensure_ascii=False, indent=0)
    return ("/* manual-pages.js - generated by tutorial_kit.py build-manual from the package's guide pages.\n"
            "   Do not edit: change guide/*.md and rebuild. Read by app-manual.js. */\n"
            f"window.APP_MANUAL_PAGES={body};\n")
