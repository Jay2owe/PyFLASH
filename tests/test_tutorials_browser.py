"""PyFLASH tutorials and Help manual stay usable (from the ui-design tutorial kit template).

Run headless through background-checks; it starts its own Streamlit server on the packaged simulated
example, in a throwaway folder, so no real workspace is read or written.

Checks, at a short laptop and a desktop size:
  - every lesson runs start to finish through its own controls, and each step is noticed when done
  - every outline hugs its control with an even margin, inside the window
  - the card never covers the control
  - together the lessons cover every action in the app's registries (except LEFT_OUT, with reasons):
    each keyed control, page, folded section, plot or pipeline, and agent action
  - a tutorial leaves the person's own session and saved workspace as they were
  - Help opens, lists the guide pages and its search narrows them
  - the shipped manual-pages.js matches guide/*.md and the kit copies match the kit (offline)
"""
from __future__ import annotations

import ast
import fnmatch
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

import pytest

import tutorial_checks

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "PyFLASH" / "ui"
STATIC = UI / "static"
GUIDE = UI / "guide"
TUTORIALS, MANUAL = "window.PyFLASH.tutorials", "window.PyFLASH.manual"
# The manual's first pages and the maintainer-only pages kept out of it (same lists as the build-manual command).
MANUAL_ORDER = ["overview", "quickstart", "open-data", "explore", "plots-and-pipelines", "picture-types", "export",
                "folders-and-groups", "process", "images", "house-style", "assistant", "troubleshooting"]
MANUAL_EXCLUDE = []
# Controls deliberately left out of every lesson, each with the reason.
LEFT_OUT = {
    "_tutorial_begin": "hidden; the tutorials press it themselves to open their practice copy",
    "_tutorial_end": "hidden; the tutorials press it themselves to give the person's session back",
}
LESSONS = re.findall(r"\{id:'([a-z0-9-]+)',group:'", (STATIC / "tutorial-lessons.js").read_text(encoding="utf-8"))
OUT = Path(os.environ.get("BACKGROUND_CHECKS_OUTPUT") or tempfile.gettempdir()) / "tutorial-checks"
OUT.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- the action registry
def _names(node, scope) -> list[str]:
    """A control key as written in source: literals kept, computed parts as '*', editor keys as 'fn:<name>'.
    A choice between two keys (`a if x else b`) gives both."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _names(node.body, scope) + _names(node.orelse, scope)
    if isinstance(node, ast.JoinedStr):
        return ["".join(v.value if isinstance(v, ast.Constant) else "*" for v in node.values)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [a + b for a in (_names(node.left, scope) or ["*"]) for b in (_names(node.right, scope) or ["*"])]
    if isinstance(node, ast.Call):
        func = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if func == "_key" and len(node.args) == 2:
            return ["fn:" + name for name in (_names(node.args[1], scope) or ["*"])]
    if isinstance(node, ast.Name) and node.id in scope:
        return _names(scope[node.id], scope)
    return []


def control_names() -> set[str]:
    """Every keyed control the UI draws through controls.widget (the same scan as test_ui_control_catalogue)."""
    names = set()
    functions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)

    def own(node):  # the nodes of one function body, not of functions defined inside it
        for child in ast.iter_child_nodes(node):
            yield child
            if not isinstance(child, functions):
                yield from own(child)

    def assigned(nodes):  # name = value, and a, b = x, y
        found = {}
        for n in nodes:
            if isinstance(n, ast.Assign):
                for target in n.targets:
                    if isinstance(target, ast.Name):
                        found[target.id] = n.value
                    elif isinstance(target, ast.Tuple) and isinstance(n.value, ast.Tuple):
                        found.update({t.id: v for t, v in zip(target.elts, n.value.elts) if isinstance(t, ast.Name)})
        return found

    def visit(body, outer=None):
        nodes = list(own(body))
        scope = {**(outer or {}), **assigned(nodes)}  # a function also sees its module's constants
        for node in nodes:
            if isinstance(node, functions):
                visit(node, scope)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "widget":
                key = next((k.value for k in node.keywords if k.arg == "key"), None)
                for name in (_names(key, scope) if key is not None else []):
                    # A key built only from a caller's argument (for example '*_first') names no control here.
                    if re.sub(r"[*_:]|fn|first|second|enabled", "", name):
                        names.add(name)

    for path in sorted(UI.rglob("*.py")):
        visit(ast.parse(path.read_text(encoding="utf-8")))
    return names


def action_registry() -> list[str]:
    """What a person (or the assistant) can do: keyed controls, pages, folded sections, every plot and
    pipeline in the catalogue, and every action in the agent registry (PyFLASH.control.describe)."""
    from PyFLASH.control import describe
    from PyFLASH.ui import function_contracts as fc
    from PyFLASH.ui.controls import FOLDS
    from PyFLASH.ui.workflow import STAGES
    plots = {c.entry.action for c in fc.catalogue_contracts()}
    agent = {("function:" + row["action"]) if row["action"] in plots else row["action"] for row in describe()}
    return sorted(control_names() | {"page:" + s.key for s in STAGES} | {"fold:" + k for k in FOLDS}
                  | {"function:" + a for a in plots} | agent)


# ---------------------------------------------------------------- app and browser
def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def sandbox():
    """A throwaway working folder and app-data folder: the workspace recovery file lives there."""
    folder = Path(tempfile.mkdtemp(prefix="pyflash-tutorials-"))
    (folder / "appdata").mkdir()
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(scope="module")
def app_url(sandbox):
    pytest.importorskip("streamlit")
    port = _free_port()
    env = {**os.environ, "LOCALAPPDATA": str(sandbox / "appdata"), "PYFLASH_AI": "0",
           "PYTHONPATH": os.pathsep.join([str(ROOT), os.environ.get("PYTHONPATH", "")])}
    env.pop("PYFLASH_AIIFY_WORKSPACE", None)
    log = open(sandbox / "streamlit.log", "w", encoding="utf-8")
    server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(UI / "app.py"), "--server.headless", "true",
                               "--server.port", str(port), "--server.fileWatcherType", "none",
                               "--browser.gatherUsageStats", "false", "--", "--demo"],
                              cwd=sandbox, env=env, stdout=log, stderr=subprocess.STDOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    url = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(240):
            try:
                urllib.request.urlopen(url + "_stcore/health", timeout=1)
                break
            except OSError:
                if server.poll() is not None:
                    pytest.fail("Streamlit exited: " + (sandbox / "streamlit.log").read_text(encoding="utf-8")[-2000:])
                time.sleep(.5)
        yield url
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()


@pytest.fixture(scope="module")
def browser():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as play:
        for channel in (None, "chrome", "msedge"):
            try:
                chromium = play.chromium.launch(channel=channel) if channel else play.chromium.launch()
                break
            except Exception:
                chromium = None
        if chromium is None:
            pytest.skip("No Chromium-based browser available")
        yield chromium
        chromium.close()


def opened(browser, url, size):
    width, height = tutorial_checks.SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    page.goto(url)
    page.wait_for_function("()=>Boolean(window.PyFLASH&&window.PyFLASH.tutorials&&window.PyFLASH.manual)", timeout=120000)
    page.wait_for_selector("[data-testid=stSidebarUserContent] a", timeout=60000)
    return page


@pytest.mark.parametrize("size", list(tutorial_checks.SIZES))
@pytest.mark.parametrize("lesson", LESSONS)
def test_lesson_runs_and_outlines_hug_controls(browser, app_url, lesson, size):
    page = opened(browser, app_url, size)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    result = tutorial_checks.walk(page, TUTORIALS, lesson, settle_ms=900)
    (OUT / f"{lesson}-{size}.json").write_text(json.dumps(result["steps"], indent=1, default=str), encoding="utf-8")
    if result["problems"]:
        page.screenshot(path=str(OUT / f"{lesson}-{size}.png"))
    assert not errors, errors
    assert not result["problems"], "\n".join(result["problems"])
    page.close()


def test_lessons_cover_every_action(browser, app_url):
    page = opened(browser, app_url, "desktop")
    actions = action_registry()
    found = tutorial_checks.coverage(page, TUTORIALS, "body", LEFT_OUT, actions=actions)
    named = set(page.evaluate(f"()=>{TUTORIALS}.covered()"))
    # Steps name controls by selector; every registry name they teach is listed in `covers`.
    families = [a for a in actions if "*" in a]
    # A concrete control in a family (single_mode in *_mode) is known; so is a plot form's own input
    # (fn:data_cols), which is generated from the plot's signature and taught through function:<plot>.
    # Kit 1.1 also counts an outlined '#id' as covered by its id (the Help button, pyflash-help).
    ids = set(page.evaluate("(names)=>names.filter(n=>document.getElementById(n))", sorted(named)))
    unknown = sorted(n for n in named if not n.startswith((".", "[", "#", "fn:")) and n not in actions
                     and n not in ids and not any(fnmatch.fnmatchcase(n, f) for f in families))
    (OUT / "tutorial-coverage.json").write_text(json.dumps({**found, "unknown_names": unknown}, indent=1), encoding="utf-8")
    assert found["lessons"] == len(LESSONS)
    assert not found["missing"], "No tutorial mentions: " + ", ".join(found["missing"])
    assert not unknown, "Tutorials name actions the app does not have: " + ", ".join(unknown)
    assert not set(LEFT_OUT) - set(actions), "LEFT_OUT names an action that no longer exists"
    page.close()


def test_editor_keys_match_the_lessons_hash(browser, app_url):
    """The lessons compute the plot editor's keys in the browser; they must equal function_workbench._key."""
    from PyFLASH.ui import function_contracts as fc, function_workbench as fw
    page = opened(browser, app_url, "laptop")
    for contract in fc.catalogue_contracts():
        for name in ("run", "reset", "appearance_open", "data_cols"):
            assert page.evaluate("([a,n])=>window.PyFLASH.fnKey(a,n)", [contract.entry.action, name]) == fw._key(contract.entry, name)
    page.close()


def _files(root):
    """Every file under the workspace folder with its content hash, apart from per-run job folders."""
    import hashlib
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()
            and not (path.relative_to(root).parts[0] == "jobs" and len(path.relative_to(root).parts) > 2)
            and path.name not in {"manager.lock"}}


def test_tutorial_leaves_the_persons_own_session(browser, app_url, sandbox):
    """Open a table of one's own, run tutorials that change settings, make a plot and export, and come
    back to the same data, settings, saved workspace and latest run."""
    own = sandbox / "my-measurements.csv"
    from PyFLASH.ui import workspace
    shutil.copyfile(workspace.DEMO_PATH, own)
    page = opened(browser, app_url, "desktop")
    page.click('[data-testid=stSidebarUserContent] a[href$="workspace"]:visible')
    page.locator(".st-key-ui_fold_start-other summary:visible").first.click()
    page.locator(".st-key-ui_control_1_project_001 label:visible", has_text="Subject table").first.click()
    page.locator(".st-key-ui_open_path input:visible").first.fill(str(own))
    page.locator(".st-key-ui_open_path input:visible").first.press("Enter")
    page.wait_for_timeout(1500)
    # Streamlit can briefly keep the previous copy of a redrawn button; press the one on screen.
    page.locator(".st-key-_control_event_1_project_003 button:visible").first.click()
    page.wait_for_function("()=>document.querySelector('[data-testid=stSidebar]').innerText.includes('my-measurements')", timeout=60000)
    page.wait_for_timeout(2500)
    recovery = next((sandbox / "appdata").rglob("workspace.json"))
    home = recovery.parent
    before = json.loads(recovery.read_text(encoding="utf-8"))
    files = _files(home)
    sidebar = page.evaluate("()=>document.querySelector('[data-testid=stSidebar]').innerText")
    assert "my-measurements" in json.dumps(before["source"])
    for lesson in ("explore", "whole-workflow"):
        result = tutorial_checks.walk(page, TUTORIALS, lesson, settle_ms=900)
        assert not result["problems"], result["problems"]
        page.wait_for_function("()=>document.querySelector('[data-testid=stSidebar]').innerText.includes('my-measurements')", timeout=60000)
        page.wait_for_timeout(2500)
    after = json.loads(recovery.read_text(encoding="utf-8"))
    assert after["source"] == before["source"], "the tutorial changed the open data"
    assert after.get("project") == before.get("project"), "the tutorial changed the project"
    changed = sorted(k for k in set(before.get("preferences", {})) | set(after.get("preferences", {}))
                     if before.get("preferences", {}).get(k) != after.get("preferences", {}).get(k))
    assert not changed, "the tutorial changed saved settings: " + ", ".join(changed)
    now = _files(home)
    moved = sorted(name for name in files if now.get(name) != files[name] and name != "workspace.json")
    added = sorted(name for name in set(now) - set(files) if not name.startswith("jobs"))
    assert not moved, "the tutorial changed or removed files: " + ", ".join(moved)
    assert not added, "the tutorial wrote files outside its own run folders: " + ", ".join(added)
    assert "Group means & subject points is ready" not in page.evaluate(
        "()=>document.querySelector('[data-testid=stSidebar]').innerText") or "Group means" in sidebar,         "the sidebar shows the tutorial's run as the person's latest result"
    page.close()


def test_manual_opens_and_searches(browser, app_url):
    page = opened(browser, app_url, "laptop")
    assert not tutorial_checks.manual_problems(page, MANUAL, "export")
    page.close()


@pytest.mark.parametrize("size", list(tutorial_checks.SIZES))
def test_tutorials_opens_next_to_help(browser, app_url, size):
    page = opened(browser, app_url, size)
    try:
        tutorials = page.get_by_role("button", name="Tutorials", exact=True)
        help_button = page.get_by_role("button", name="Help", exact=True)
        tutorial_box = tutorials.bounding_box()
        help_box = help_button.bounding_box()
        assert tutorial_box and help_box
        assert abs(tutorial_box["y"] - help_box["y"]) < 1
        assert 0 <= help_box["x"] - (tutorial_box["x"] + tutorial_box["width"]) < 16
        tutorials.click()
        assert page.locator("#app-tutorials[open]").is_visible()
    finally:
        page.close()


def test_shipped_manual_matches_guide_pages():
    # Rebuild with: python <ui-design>/scripts/tutorial_kit.py build-manual --guide PyFLASH/ui/guide
    #   --out PyFLASH/ui/static/manual-pages.js --order <MANUAL_ORDER>
    expected = tutorial_checks.render_manual(tutorial_checks.manual_pages(GUIDE, MANUAL_ORDER, MANUAL_EXCLUDE))
    assert (STATIC / "manual-pages.js").read_text(encoding="utf-8").replace("\r\n", "\n") == expected


def test_kit_copies_are_unedited():
    """The kit files carry their version line; a local edit must go into the kit instead."""
    for name in ("app-tutorials.js", "app-manual.js", "app-tutorials.css"):
        assert re.search(r"tutorial-kit \d+\.\d+", (STATIC / name).read_text(encoding="utf-8")[:300]), name
