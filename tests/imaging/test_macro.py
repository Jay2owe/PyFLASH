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
