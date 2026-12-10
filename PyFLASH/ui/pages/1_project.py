"""Open actual inputs and manage saved project setup."""
from pathlib import Path
import streamlit as st
from PyFLASH.ui.controls import fold, widget
from PyFLASH.ui import dialogs, services, workspace
from PyFLASH.ui.project_io import Project

st.title("Workspace")


def _activate(batch, source):
    workspace.activate_dataset(st.session_state, batch, source)
    st.switch_page(str(Path(__file__).with_name("5_summary.py")))


# ── Start from one location ─────────────────────────────────────────────────
from PyFLASH.ui import intake, jobs

if st.session_state.get("_picked_start"):
    st.session_state["ui_start_path"] = st.session_state.pop("_picked_start")
path_col, browse_col = st.columns([4, 1], gap="small", vertical_alignment="bottom")
start_path = widget(path_col, 'text_input', "Experiments folder, saved analysis or subject table", key="ui_start_path",
                    placeholder="Paste a path, e.g. D:\\Data\\My experiment",
                    help="A folder of FLASH experiments, one experiment folder, a saved analysis (.pkl), a subject table (.csv) or a saved project setup (.json).")
if widget(browse_col, 'button', "Browse", icon=":material/folder_open:", key='_control_event_1_project_010',
          help="Choose the folder on this computer."):
    picked = dialogs.pick_directory(initial=start_path or None)
    if picked:
        st.session_state["_picked_start"] = picked
        st.rerun()

cached = st.session_state.get("_start_read")
if start_path.strip() and (cached is None or cached["path_typed"] != start_path):
    with st.spinner("Reading…"):
        read = intake.read_location(start_path)
    read["path_typed"] = start_path
    st.session_state["_start_read"] = cached = read
    for key in ("_start_experiments_table", "_start_groups_table"):
        st.session_state.pop(key, None)
    # The browser keeps a field's last value, so a new folder sets its name explicitly.
    st.session_state["ui_start_name"] = read["name"]
read = cached if start_path.strip() else None

if read is not None and read["message"]:
    st.warning(read["message"])
elif read is not None and read["kind"] in {"analysis", "table"}:
    start_group_col, start_subject_col = "Condition", "AnimalName"
    if read["kind"] == "table":
        a, b = st.columns(2)
        start_group_col = widget(a, 'text_input', "Group column", value="Condition", key='ui_control_1_project_011',
                                 help="The column defining groups.")
        start_subject_col = widget(b, 'text_input', "Subject column", value="AnimalName", key='ui_control_1_project_012',
                                   help="The column identifying subjects.")
    open_label = "Open analysis" if read["kind"] == "analysis" else "Open table"
    if widget(st, 'button', open_label, type="primary", icon=":material/upload:", key='_control_event_1_project_011',
              help="Open these measurements for exploring and plotting."):
        try:
            start_source = ({"kind": "pickle", "path": read["path"]} if read["kind"] == "analysis" else
                            {"kind": "csv", "path": read["path"], "group_col": start_group_col,
                             "subject_col": start_subject_col})
            with st.spinner("Opening measurements…"):
                from PyFLASH.ui.loading import open_source
                opened = open_source(start_source)
            _activate(opened, start_source)
        except Exception as exc:
            st.error(f"Could not open data: {exc}")
elif read is not None and read["kind"] == "setup":
    if widget(st, 'button', "Load setup", type="primary", icon=":material/restore:", key='_control_event_1_project_012',
              help="Restore folders and groups from this saved setup without processing."):
        try:
            st.session_state["project"] = Project.from_json(Path(read["path"]).read_text(encoding="utf-8"))
        except Exception as exc:
            st.error(f"Could not load setup: {exc}")
        else:
            st.switch_page(str(Path(__file__).with_name("4_process.py")))
elif read is not None and read["kind"] in {"experiments", "experiment"}:
    rows = read["experiments"]
    # Table edits are forgotten when the page is left; ticks and typed names live
    # with the folder read and re-seed the tables on return.
    if "_start_experiments_table" not in st.session_state or "exp_seed" not in read:
        ticks = read.get("ticks", {})
        read["exp_seed"] = [
            {"Process": ticks.get(row["name"], row["valid"]), "Experiment": row["name"], "Animals": len(row["animals"]) or None,
             "Group codes": ", ".join(row["codes"]), "Images": "Yes" if row["has_images"] else "No",
             "Status": "Ready" if row["valid"] else row["problem"]} for row in rows]
    table = widget(st, 'data_editor', read["exp_seed"],
        key="_start_experiments_table", hide_index=True, use_container_width=True,
        disabled=["Experiment", "Animals", "Group codes", "Images", "Status"],
        column_config={"Process": st.column_config.CheckboxColumn("Process", help="Include this experiment."),
                       "Animals": st.column_config.NumberColumn("Animals", help="Animal names found in the measurement tables."),
                       "Group codes": st.column_config.TextColumn(
                           "Group codes", help="The letters of each animal name, which PyFLASH uses to place animals in groups.")})
    read["ticks"] = {rows[i]["name"]: bool(row.get("Process")) for i, row in enumerate(table)}
    chosen = [rows[i]["name"] for i, row in enumerate(table) if row.get("Process") and rows[i]["valid"]]
    st.markdown("**Groups**")
    if "_start_groups_table" not in st.session_state or "group_seed" not in read:
        read["group_seed"] = (read.get("group_rows") or [{"Code": code, "Group name": ""} for code in read["codes"]]
                              or [{"Code": "", "Group name": ""}])
    group_rows = widget(st, 'data_editor', read["group_seed"],
                        key="_start_groups_table", num_rows="dynamic", hide_index=True, use_container_width=True,
                        column_config={"Code": st.column_config.TextColumn("Code", help="Letters in the animal names, e.g. WT for WT1, WT2."),
                                       "Group name": st.column_config.TextColumn(
                                           "Group name", help="The name used on figures. Leave empty to leave this code out.")})
    read["group_rows"] = [dict(g) for g in group_rows]
    groups = [{"code": g.get("Code"), "name": g.get("Group name")} for g in group_rows]
    with fold('start.options'):
        a, b = st.columns(2)
        st.session_state.setdefault("ui_start_name", read["name"])
        start_name = widget(a, 'text_input', "Analysis name", key="ui_start_name",
                            help="Names the processed analysis.")
        start_threshold = widget(b, 'number_input', "Object threshold", min_value=0, value=int(Project().threshold),
                                 key="ui_start_threshold", help="Passed unchanged to the package's experiment processing.")
        c, d = st.columns(2)
        start_images = widget(c, 'toggle', "Import microscopy images", value=False, key="ui_start_images",
                              help="Leave off for a measurement-only analysis.")
        start_cache = widget(d, 'text_input', "Analysis cache folder", value="", key="ui_start_cache",
                             help="Optional location for saved analyses that avoid processing again.")
        start_rerun = widget(st, 'toggle', "Reprocess cached analysis", value=False, key="ui_start_rerun",
                             help="Ignore an existing saved analysis and process the experiment files again.")
    count, line = intake.readiness(read, chosen=chosen, groups=groups)
    named = any(str(g["code"] or "").strip() and str(g["name"] or "").strip() for g in groups)
    active = jobs.latest_job()
    busy = active is not None and active["status"] in jobs.ACTIVE_STATES
    process_label = f"Process {count} experiment{'s' if count != 1 else ''}"
    if widget(st, 'button', process_label, type="primary", icon=":material/play_arrow:",
              disabled=count == 0 or not named or busy, key='_control_event_1_project_013',
              help="Process the ticked experiments in the background."):
        project = intake.build_project(read, chosen=chosen, groups=groups, name=start_name,
                                       threshold=start_threshold, import_images=start_images, cache=start_cache)
        try:
            services.build_conditions(project.conditions)
            st.session_state["project"] = project
            jobs.start_processing(project.to_dict(), rerun=bool(start_rerun), reimport_images=False)
            st.rerun()
        except Exception as exc:
            st.error(f"Processing failed: {exc}")
    st.caption("Processing is already running." if busy else line)

with fold('start.other'):
    open_col, setup_col = st.columns([3, 2], gap="small")
    with open_col:
        st.subheader("Open data")
        kind = widget(st, 'radio', "Input", ["Saved analysis", "Subject table"], horizontal=True,
                        help="Saved analysis: processed measurements. Subject table: a CSV file.", key='ui_control_1_project_001')
        if st.session_state.get("_picked_source"):
            st.session_state["ui_open_path"] = st.session_state.pop("_picked_source")
        path = widget(st, 'text_input', "File path", key="ui_open_path", help="A .pkl analysis or .csv subject table on this computer.")
        if widget(st, 'button', "Browse", icon=":material/folder_open:", key='_control_event_1_project_002'):
            picked = dialogs.pick_file([("Analysis or subject table", "*.pkl *.csv")])
            if picked:
                st.session_state["_picked_source"] = picked
                st.rerun()
        group_col, subject_col = "Condition", "AnimalName"
        if kind == "Subject table":
            a, b = st.columns(2)
            group_col = widget(a, 'text_input', "Group column", value="Condition", help="The column defining groups.", key='ui_control_1_project_007')
            subject_col = widget(b, 'text_input', "Subject column", value="AnimalName", help="The column identifying subjects.", key='ui_control_1_project_008')
        if widget(st, 'button', "Open data", type="primary", icon=":material/upload:", disabled=not path.strip(), key='_control_event_1_project_003'):
            try:
                with st.spinner("Opening measurements…"):
                    if kind == "Saved analysis":
                        source = {"kind": "pickle", "path": str(Path(path).resolve())}
                    else:
                        source = {"kind": "csv", "path": str(Path(path).resolve()), "group_col": group_col, "subject_col": subject_col}
                    from PyFLASH.ui.loading import open_source
                    batch = open_source(source)
                _activate(batch, source)
            except Exception as exc:
                st.error(f"Could not open data: {exc}")
        if widget(st, 'button', "Use simulated example", icon=":material/science:", help="12 simulated subjects in two groups; no real microscopy images.", key='_control_event_1_project_004'):
            from PyFLASH.ui.loading import open_source
            source = {"kind": "demo", "path": str(workspace.DEMO_PATH)}
            _activate(open_source(source), source)

    with setup_col:
        st.subheader("Project setup")
        project = st.session_state.get("project") or Project()
        if "_restored_name" in st.session_state:
            st.session_state["ui_project_name"] = st.session_state.pop("_restored_name")
        project.name = widget(st, 'text_input', "Project name", value=project.name, key="ui_project_name", help="Names the batch created in Process.")
        st.session_state["project"] = project
        st.page_link(str(Path(__file__).with_name("2_experiments.py")), label="Choose experiment folders", icon=":material/folder_copy:")
        uploaded = widget(st, 'file_uploader', "Load project setup", type=["json"], help="Restore folder and group definitions without processing.", key='_control_event_1_project_005')
        if uploaded and widget(st, 'button', "Restore setup", icon=":material/restore:", key='_control_event_1_project_009'):
            try:
                restored = Project.from_json(uploaded.getvalue().decode("utf-8"))
                for key in list(st.session_state):
                    if key.startswith(("single_", "cross1_", "cross2_", "cross_cmp_", "ui_group_", "ui_folder_")):
                        del st.session_state[key]
                st.session_state["project"] = restored
                st.session_state["_restored_name"] = restored.name
                st.rerun()
            except Exception as exc:
                st.error(f"Could not restore setup: {exc}")
        widget(st, 'download_button', "Save project setup", project.to_json(), "pyflash-project.json", mime="application/json", icon=":material/download:", key='_control_event_1_project_006')

batch = st.session_state.get("batch")
if batch is not None:
    with fold('workspace.provenance'):
        st.json(services.batch_overview(batch))
        st.json(st.session_state.get("ui_source", {}))

from PyFLASH.ui import appearance, function_tools
appearance.render()
with fold('workspace.dependencies'):
    from PyFLASH.ui import dependency_controls
    dependency_controls.render(None)
function_tools.render("workspace", "Other package functions")
