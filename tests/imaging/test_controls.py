import importlib
import json

import pytest


@pytest.mark.parametrize("package", ["MacroBuilder","ObjectSegmentation","ObjectIntensityProfiling","ObjectColocalizationSuite"])
def test_controls(package, tmp_path, capsys):
    cli = importlib.import_module(package + ".agent_cli")
    assert cli.main(["describe"]) == 0
    assert "demo" in json.loads(capsys.readouterr().out)["result"]
    dest = tmp_path / "practice"
    assert cli.main(["inspect", "demo"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["access"] == "read-only"
    assert cli.main(["script", "demo", "--output", str(dest)]) == 0
    script = json.loads(capsys.readouterr().out)["equivalent_script"]
    assert not dest.exists()
    namespace = {}
    exec(script, namespace)
    assert namespace["result"]
    assert cli.main(["run", "demo", "--output", str(dest)]) == 0
    saved = dest / "run.json"
    before = saved.read_bytes()
    assert cli.main(["replay", str(saved), "--output", str(dest)]) == 1
    assert saved.read_bytes() == before
    second = tmp_path / "again"
    assert cli.main(["replay", str(saved), "--output", str(second)]) == 0
    assert before == (second / "run.json").read_bytes()
    assert cli.context.search("practice")
    assert cli.main(["run", "__import__"]) == 1
