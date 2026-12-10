"""Tutorials and the Help manual on top of the Streamlit app (from the ui-design tutorial kit).

The kit scripts (static/app-tutorials.js, app-manual.js, app-tutorials.css) are copies; change the kit
and reinstall, never the copies. static/tutorial-lessons.js holds PyFLASH's lessons and the Help button;
static/manual-pages.js is built from guide/*.md by the kit's build-manual command.

A tutorial runs in a practice copy of the session: ``begin`` keeps the person's own session aside and
opens the packaged simulated example; ``end`` puts their session back. While practising, workspace
recovery is not written (``workspace.checkpoint_session`` checks ``SANDBOX``), so the saved workspace
and the person's own data are never changed by a tutorial.
"""
from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path

STATIC = Path(__file__).parent / "static"
SCRIPTS = ("app-tutorials.js", "app-manual.js", "manual-pages.js", "tutorial-lessons.js")
SANDBOX = "_ui_tutorial_session"
STASH = "_ui_tutorial_stash"
LATEST = "_ui_tutorial_latest_run"  # the person's "latest run" pointer, put back when the tutorial ends
BEGIN, END = "_tutorial_begin", "_tutorial_end"
# Keys the app needs for the running session itself; everything else belongs to the person's work.
_SESSION_KEYS = {"_workspace_initialised", SANDBOX, STASH, LATEST}


# Streamlit refuses a stored value for these controls (it raises when the control is next drawn).
_UNSETTABLE_KINDS = {"button", "download_button", "file_uploader", "form_submit_button", "data_editor"}
_UNSETTABLE_PREFIXES = ("_control_event_", "_function_event_", "_dependency_repair_", "_tutorial_",
                        "_start_experiments_table", "_start_groups_table", "dl_", "job_replay_",
                        "result_script_", "cancel_grid_", "open_job_", "grid_replay_", "grid_apply_",
                        "explore_download_")
_UNSETTABLE_KEYS = {"distribution_view", "relationship_view", "function_cards"}


def assignable(key: str) -> bool:
    """Whether Streamlit accepts a stored value for this key (it refuses buttons, uploads and tables)."""
    from PyFLASH.ui.controls import CONTROL_CATALOGUE
    return not (key in _UNSETTABLE_KEYS or key.startswith(_UNSETTABLE_PREFIXES)
                or CONTROL_CATALOGUE.get(key, {}).get("kind") in _UNSETTABLE_KINDS)


@lru_cache(maxsize=1)
def _payload() -> str:
    return json.dumps({"css": (STATIC / "app-tutorials.css").read_text(encoding="utf-8"),
                       "js": [(STATIC / name).read_text(encoding="utf-8") for name in SCRIPTS]}
                      ).replace("</", "<\\/")  # no text in the scripts may close the <script> element


def inject_tutorials() -> None:
    """Add the kit to the Streamlit page once. The component's frame shares the app's origin, so it
    places the scripts in the parent page, where they stay across reruns and page changes.

    components.v1.html is the kit template's proven route; Streamlit 1.58 marks it deprecated, and
    st.html drops a script this size, so the kit needs a replacement route before it is removed."""
    import streamlit.components.v1 as components
    from PyFLASH.ui import workspace
    config = {"assistant": bool(os.environ.get("PYFLASH_AIIFY_WORKSPACE")),
              "demoPath": str(workspace.DEMO_PATH)}
    components.html("""<script>
const P=window.parent,D=P.document,data=%s;
P.PYFLASH_TUTORIAL_CONFIG=%s;
if(!P.AppTutorials){
  const style=D.createElement('style');style.textContent=data.css;D.head.append(style);
  for(const code of data.js){const s=D.createElement('script');s.textContent=code;D.head.append(s);}
}
</script>""" % (_payload(), json.dumps(config)), height=0)


def _begin() -> None:
    """Keep the person's session aside and open a fresh practice copy of the simulated example."""
    import streamlit as st
    from PyFLASH.ui import workspace
    from PyFLASH.ui.loading import open_source
    from PyFLASH.ui.project_io import Project
    state = st.session_state
    if not state.get(SANDBOX):
        state[STASH] = {key: value for key, value in state.items() if key not in _SESSION_KEYS}
        pointer = _latest_pointer()
        state[LATEST] = pointer.read_bytes() if pointer.is_file() else None
    for key in list(state):
        if key not in _SESSION_KEYS:
            try:
                del state[key]
            except Exception:  # a control Streamlit will not let go of keeps its value
                pass
    state[SANDBOX] = True
    source = {"kind": "demo", "path": str(workspace.DEMO_PATH)}
    workspace.activate_dataset(state, open_source(source), source)
    # The example's two groups, so Groups and Process have something to show.
    state["project"] = Project(name="Tutorial example", conditions={
        "factor": "Group", "comparisons": {"mode": "all_pairs"},
        "entries": [{"label": "Group A", "short": "A", "color": "blue", "style": "fill"},
                    {"label": "Group B", "short": "B", "color": "orange", "style": "fill"}]})
    state["ui_project_name"] = "Tutorial example"


def _end() -> None:
    """Put the person's own session back exactly as it was before the tutorial."""
    import streamlit as st
    state = st.session_state
    if not state.get(SANDBOX):
        return
    saved = state.get(STASH) or {}
    for key in list(state):
        if key not in saved and key not in _SESSION_KEYS:
            try:
                del state[key]
            except Exception:
                pass
    for key, value in saved.items():
        if not assignable(key):
            continue  # buttons, uploads, tables and charts start fresh
        try:
            state[key] = value
        except Exception:
            pass
    _restore_latest(state.pop(LATEST, None))
    state.pop(STASH, None)
    state.pop(SANDBOX, None)


def _latest_pointer() -> Path:
    from PyFLASH.ui import jobs
    return jobs.jobs_root() / "latest.json"


def _restore_latest(saved: bytes | None) -> None:
    """Practice runs move the sidebar's "latest run" pointer; point it back at the person's own run.
    The practice runs' folders stay in the job history."""
    from PyFLASH.ui import jobs
    pointer = _latest_pointer()
    try:
        with jobs._locked(pointer.parent):  # the same lock job submission holds while moving it
            if saved is None:
                pointer.unlink(missing_ok=True)
            else:
                temporary = pointer.with_name(pointer.name + ".tutorial")
                temporary.write_bytes(saved)
                os.replace(temporary, pointer)
    except Exception:  # a busy lock or a locked file
        pass  # the pointer is a convenience; the person's results and saved workspace are unaffected


def sandbox_controls() -> None:
    """Two hidden buttons the tutorials press to enter and leave the practice copy."""
    import streamlit as st
    from PyFLASH.ui.controls import widget
    with st.sidebar:
        st.html("<style>.st-key-%s,.st-key-%s{display:none!important}</style>" % (BEGIN, END))
        if st.session_state.get(SANDBOX):
            widget(st, 'button', "Leave the tutorial example", key=END, on_click=_end,
                   help="Return to your own session after a tutorial.")
        else:
            widget(st, 'button', "Open the tutorial example", key=BEGIN, on_click=_begin,
                   help="Open a practice copy of the simulated example for a tutorial.")
