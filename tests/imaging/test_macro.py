import json
import numpy as np
import pytest
from PyFLASH.imaging import Macro


@pytest.mark.parametrize("name",list(Macro.discover()))
def test_all_commands_are_recordable(name,tmp_path):
    stack = np.zeros((3,18,18), dtype=np.uint16)
    stack[1,6:12,7:13]=250
    original = stack.copy()
    macro = Macro().then(name)
    out = macro.run(stack)
    np.testing.assert_array_equal(stack,original)
    assert out.shape == stack.shape
    f=tmp_path/"recipe.json"
    macro.save(f)
    with pytest.raises(FileExistsError):
        macro.save(f)
    np.testing.assert_array_equal(Macro.load(f).run(stack),out)
    scope = {}
    exec(macro.to_python(), scope)
    np.testing.assert_array_equal(scope["recipe"].run(stack),out)


def test_branch_and_partial_replay():
    a=np.array([[1,0],[3,4]], dtype=np.uint16)
    b=np.array([[1,0],[0,1]], dtype=np.uint16)
    first=Macro().subtract(value=2)
    channel="Mask' data"
    both=first.combine(channel,operation="mask",branch=Macro().threshold(value=1))
    np.testing.assert_array_equal(both.run(a,channels={channel:b}),[[-1,0],[0,2]])
    np.testing.assert_array_equal(both.run(a,until=1),first.run(a))
    assert both.without(-1).to_dict()==first.to_dict()
    assert Macro.from_dict(both.to_dict()).to_dict()==both.to_dict()
    compile(both.to_python(),"<replay>","exec")
    with pytest.raises(ValueError,match="Missing branch"):
        both.run(a)
    with pytest.raises(ValueError,match="unaligned"):
        both.run(a,channels={channel:np.ones((1,2))})


def test_java_merge_operations():
    a=np.array([[5.0]])
    channels={"b":np.array([[8.0]]),"c":np.array([[2.0]])}
    for name,expected in (("and",2),("or",8),("avg",5),("difference",1)):
        recipe=Macro().combine("b",operation=name).combine("c",operation=name)
        assert Macro.from_dict(recipe.to_dict()).run(a,channels=channels).item()==expected


def test_invalid_steps():
    with pytest.raises(ValueError):
        Macro().divide(value=0)
    with pytest.raises(TypeError):
        Macro().median(wrong_key=0)
    with pytest.raises(ValueError):
        Macro().threshold(value=float("nan"))
    with pytest.raises(ValueError):
        Macro.from_dict({"schema":"pyflash-macro/1","steps":[{"command":"print('unexpected')","parameters":{}}]})
    with pytest.raises(ValueError):
        Macro().erode().run([[1,2],[3,4]])


def test_imagej_import():
    import inspect
    assert "sigma" in inspect.signature(Macro().gaussian).parameters
    m=Macro.from_imagej('// test\nrun("Gaussian Blur...", "sigma=2 stack");\nrun("Subtract Background...", "rolling=20 stack");\nrun("Median...", "radius=2 stack");')
    assert m.to_dict()==Macro.preset("Default").to_dict()
    for line in ['run("Invalid");','run("Median...", "radius=2 invalid");','exit();']:
        with pytest.raises(ValueError,match="line 2"):
            Macro.from_imagej("// demo\n"+line)


@pytest.mark.parametrize("name",Macro.presets())
def test_preset(name):
    data=np.arange(3*12*12).reshape((3,12,12))
    recipe=Macro.preset(name)
    out=recipe.run(data)
    assert np.isfinite(out).all() and out.shape==data.shape
    np.testing.assert_array_equal(out,Macro.from_dict(recipe.to_dict()).run(data))


def test_batch_tiff_replay(tmp_path):
    from PyFLASH import imaging
    fields=imaging.demo_data()
    recipe=Macro().gaussian(sigma=1)
    out=tmp_path/"processed"
    table=recipe.run_batch(fields,out)
    assert len(table)==6 and table.AnimalName.nunique()==4
    field=imaging.read_tiff(out/table.iloc[0].Processed,subject="01",condition="A",channels=["Filtered"])
    assert field.spacing_um==fields[0].spacing_um
    np.testing.assert_allclose(field.channels["Filtered"],recipe.run(fields[0].channels["Nuclei"]))
    with pytest.raises(FileExistsError):
        recipe.run_batch(fields,out)
    with pytest.raises(ValueError):
        recipe.run_batch([fields[0]]*2,tmp_path/"duplicate")
    assert not (tmp_path/"duplicate").exists()


def test_shared_graph_outputs(tmp_path):
    a=np.arange(16).reshape(4,4)
    shared=Macro().then("threshold",value=8).share(2)
    m=Macro().combine("b",operation="add",branch=shared)
    m=m.combine("@node:2",operation="multiply").combine("@node:2",operation="add")
    m.save(tmp_path/"graph.json")
    replay={}
    exec(m.to_python(),replay)
    for recipe in (m,Macro.load(tmp_path/"graph.json"),replay["recipe"]):
        b=shared.run(a)
        np.testing.assert_array_equal(recipe.run(a,channels={"b":a}),(a+b)*b+b)
    with pytest.raises(ValueError,match="earlier shared output"):
        m.without(0).run(a)
    with pytest.raises(ValueError,match="Duplicate"):
        m.share(2).run(a,channels={"b":a})
