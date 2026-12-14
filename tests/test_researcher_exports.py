"""Examples of the public tabular export contract."""
import pandas as pd


def test_result_export(tmp_path):
    from PyFLASH.batch import Batch
    result = Batch.__new__(Batch)
    result.summaries = {"A": pd.DataFrame({"AnimalName": ["mouse1"], "count": [3]}),
                        "B": pd.DataFrame({"AnimalName": ["mouse1"], "count": [5]})}
    assert result.to_dataframe("A").iloc[0]["count"] == 3
    assert result.to_dataframe().region.tolist() == ["A", "B"]
    path = tmp_path / "results.csv"
    result.to_csv(path)
    frame = result.to_dataframe()
    saved = pd.read_csv(path, dtype=str, keep_default_na=False)
    assert list(saved.columns) == list(frame.columns)
    assert saved.values.tolist() == frame.fillna("").astype(str).values.tolist()
    assert result.to_dataframe() is not frame


def test_offline_tutorial(tmp_path, monkeypatch):
    from pathlib import Path
    guide = Path(__file__).resolve().parents[1] / "docs/wiki/api-reference.md"
    text = guide.read_text(encoding="utf8").split("## Practice with synthetic data", 1)[1]
    example = text.split("```python", 1)[1].split("```", 1)[0]
    monkeypatch.chdir(tmp_path)
    namespace = {}
    exec(example, namespace)
    assert not list(tmp_path.iterdir())
    df = namespace["df"]
    means = namespace["means"]
    assert len(df) == 12 and abs(means["B"] - means["A"] - 11) < 0.1


def test_automated_workflow(tmp_path, monkeypatch):
    from pathlib import Path
    import pytest

    guide = Path(__file__).resolve().parents[1] / 'docs/wiki/api-reference.md'
    section = guide.read_text(encoding="utf8").split('## Summarise a measurement by group', 1)[1]
    code = section.split("```python", 1)[1].split("```", 1)[0]
    monkeypatch.chdir(tmp_path)
    ns = {}
    exec(code, ns)
    csv, = tmp_path.glob("*.csv")
    expected = ns["df"]
    pd.testing.assert_frame_equal(pd.read_csv(csv), expected, check_dtype=False)
    with pytest.raises(FileExistsError):
        exec(code, ns)

    assert expected["n"].tolist() == [6, 6]
    flash = ns["flash"]
    data = flash.demo_data()
    repeated = pd.concat([data, data.iloc[:1]])
    result = flash.run_group_summary_pipeline(repeated, measurement="Signal_MeanIntensity")
    pd.testing.assert_frame_equal(result.to_dataframe(), expected)
