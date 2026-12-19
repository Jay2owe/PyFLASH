"""Execute the user-facing Python examples sequentially for each page."""
from pathlib import Path
import re
import shutil
import pytest


@pytest.mark.parametrize("page",["native-imaging","image-recipes","image-results","image-measurements"])
def test_guide(page,tmp_path,monkeypatch):
    if page=="native-imaging":
        pytest.importorskip("FigurePanelBuilder")
    root=Path(__file__).parents[2]
    text=(root/"docs/wiki"/(page+".md")).read_text(encoding="utf8")
    shutil.copy(root/"tests/imaging/reference/flash-5.4.0/Simulated-A01_LH_Demo.tif",tmp_path/"field.tif")
    (tmp_path/"samples.csv").write_text("path,subject,condition\nfield.tif,01,A\n")
    monkeypatch.chdir(tmp_path)
    scope={}
    blocks=re.findall(r"```python\n(.*?)\n```",text,re.S)
    assert blocks
    for code in blocks:
        exec(compile(code,page,"exec"),scope)
    if page=="image-measurements":
        assert scope["comparison"].objects.VolumeOverlap.iloc[0]==87.5
    if page=="image-results":
        assert scope["updated"].fields.Count.sum()==16
    if page=="image-recipes":
        assert scope["run"].fields.Count.item()==1
    if page=="native-imaging":
        assert len(scope["measured"].objects)==9


def test_imaging_install_versions():
    """A copy of each install command must select this release."""
    from packaging.requirements import Requirement

    root=Path(__file__).parents[2]
    guide=(root/"docs/wiki/install-imaging.md").read_text(encoding="utf8")
    commands=[Requirement(s) for s in re.findall(r'-m pip install "([^"]+)"',guide)]
    for folder,expected in [
        (".",{"desktop","imaging","napari","desktop,models"}),
        ("MacroBuilder",{"desktop"}),
        ("ObjectSegmentation",{"sam"}),
    ]:
        metadata=(root/folder/"pyproject.toml").read_text(encoding="utf8")
        name=re.search(r'^name\s*=\s*"([^"]+)"',metadata,re.M).group(1)
        version=re.search(r'^version\s*=\s*"([^"]+)"',metadata,re.M).group(1)
        for extra in expected:
            pins=[str(c.specifier) for c in commands
                  if c.name==name and c.extras==set(extra.split(","))]
            assert pins==["=="+version], (name,extra,pins)
