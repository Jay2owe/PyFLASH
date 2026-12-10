"""One-screen start: reading a location never processes it and never chooses groups."""
from PyFLASH.ui import intake, services


def _experiment(parent, name, animals=(), *, measurements=True, layout="legacy", labels=None):
    """A FLASH export in the legacy (Data Analysis) or current (Results/Tables) layout,
    with a per-ROI table shaped like a real ImageJ export."""
    data = parent / name / ("Data Analysis" if layout == "legacy" else "Results/Tables")
    data.mkdir(parents=True)
    if measurements:
        role = "ROI Intensities" if layout == "legacy" else "Intensity"
        (data / role).mkdir()
        rows = "".join(f"1,{animal},100\n" for animal in animals)
        (data / role / "GFAP.csv").write_text("SCN,Animal Name,IntDen\n" + rows, encoding="utf-8")
        (data / "Objects").mkdir()
    if labels:
        (data / "Condition Labels.csv").write_text(
            "Animal,Label\n" + "".join(f"{a},{b}\n" for a, b in labels.items()), encoding="utf-8")
    return parent / name


def test_reads_a_folder_of_experiments_without_writing(tmp_path):
    _experiment(tmp_path, "Exp B", ["KO1", "KO2", "WT3"], layout="current")
    _experiment(tmp_path, "Exp A", ["WT1", "WT2"])
    _experiment(tmp_path, "Broken", measurements=False)
    (tmp_path / "Not an experiment").mkdir()
    before = sorted((p.relative_to(tmp_path), p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))

    read = intake.read_location(str(tmp_path))

    assert read["kind"] == "experiments"
    assert [row["name"] for row in read["experiments"]] == ["Broken", "Exp A", "Exp B"]
    broken, a, b = read["experiments"]
    assert not broken["valid"] and broken["problem"]
    assert a["animals"] == ["WT1", "WT2"] and a["codes"] == ["WT"]
    assert b["animals"] == ["KO1", "KO2", "WT3"] and b["codes"] == ["KO", "WT"]
    assert read["codes"] == ["KO", "WT"]
    assert sorted((p.relative_to(tmp_path), p.stat().st_mtime_ns) for p in tmp_path.rglob("*")) == before


def test_names_follow_week_rewrite_and_condition_labels(tmp_path):
    one = _experiment(tmp_path, "Exp", ["Week4KO1", "M7"], labels={"M7": "Het7"})
    read = intake.read_location(str(one))
    assert read["kind"] == "experiment"
    assert read["experiments"][0]["animals"] == ["Het7", "WeekFourKO1"]
    assert read["codes"] == ["Het", "WeekFourKO"]


def test_files_missing_and_empty_locations(tmp_path):
    for name, kind in (("a.pkl", "analysis"), ("b.csv", "table"), ("c.json", "setup")):
        (tmp_path / name).write_text("x")
        assert intake.read_location(str(tmp_path / name))["kind"] == kind
    (tmp_path / "d.txt").write_text("x")
    assert intake.read_location(str(tmp_path / "d.txt"))["message"]
    assert intake.read_location(str(tmp_path / "absent"))["message"]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert intake.read_location(str(empty))["message"]
    assert intake.read_location("")["kind"] == "nothing"


def test_codes_follow_the_package_rule():
    from PyFLASH.experiment import _condition_from_animal_name
    names = ["WT1", "KO-12", "Het_3", "A1B2"]
    assert [intake.group_code(n) for n in names] == list(_condition_from_animal_name(names))


def test_groups_are_never_chosen_for_the_user(tmp_path):
    _experiment(tmp_path, "Exp", ["WT1", "KO1"])
    read = intake.read_location(str(tmp_path))
    count, line = intake.readiness(read, chosen=["Exp"], groups=[{"code": "WT", "name": ""}, {"code": "KO", "name": ""}])
    assert count == 1 and line == "Name at least one group before processing."
    count, line = intake.readiness(read, chosen=["Exp"], groups=[{"code": "WT", "name": "Wild type"}])
    assert line == "Reads 1 experiment into one analysis with 1 group. Animals coded KO are not in any group."
    assert intake.readiness(read, chosen=[], groups=[{"code": "WT", "name": "Wild type"}])[0] == 0


def test_project_holds_ticked_experiments_and_named_groups(tmp_path):
    _experiment(tmp_path, "Exp A", ["WT1"])
    _experiment(tmp_path, "Exp B", ["KO1"])
    read = intake.read_location(str(tmp_path))
    project = intake.build_project(read, chosen=["Exp B"], name="", threshold=7, import_images=False,
                                   groups=[{"code": "KO", "name": "Knockout"}, {"code": "WT", "name": " "}])
    assert project.name == tmp_path.name and project.batch_path == str(tmp_path.resolve())
    assert project.experiments == {"Exp B": str((tmp_path / "Exp B").resolve())}
    assert project.threshold == 7 and project.import_images is False
    conditions = services.build_conditions(project.conditions)
    assert [(c.label, c.name) for c in conditions] == [("Knockout", "KO")]


def test_one_experiment_folder_is_processed_from_its_parent(tmp_path):
    one = _experiment(tmp_path, "Exp", ["WT1"])
    read = intake.read_location(str(one))
    project = intake.build_project(read, chosen=["Exp"], name="", threshold=0, import_images=False,
                                   groups=[{"code": "WT", "name": "Wild type"}])
    assert project.batch_path == str(tmp_path.resolve())
    assert project.experiments == {"Exp": str(one.resolve())}
