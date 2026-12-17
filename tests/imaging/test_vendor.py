"""Optional comparison with the actual Fiji importer on public Zeiss test files."""
import hashlib
import os
from pathlib import Path

import numpy as np
import pytest
from test_macro_session import session,click,capture,W,QTest
from PyFLASH.imaging.home import Home
from PyFLASH.imaging.project_builder import Builder


@pytest.mark.skipif(not os.getenv("CZI_TEST_ROOT"),reason="Needs public aicspylibczi test images and Fiji")
@pytest.mark.parametrize("file,digest,index,frame",[
    ("s_3_t_1_c_3_z_5.czi","9f6a1a154385de9c5655f14df997d2d2460a7655714cc7248d11160331429c27",1,1),
    ("CD_s_1_t_3_c_2_z_5.czi","293a1e7287f680be29428ca7818a746887cb818a8247aae477f100ba44de4127",0,2)])
def test_zeiss(session,monkeypatch,file,digest,index,frame):
    import jpype
    path=Path(os.environ["CZI_TEST_ROOT"])/file
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    fiji=Path(os.environ["FIJI_HOME"])
    jars=fiji/"jars"
    if not jpype.isJVMStarted():
        jpype.startJVM("-Djava.awt.headless=true","-Xmx512m","-XX:ActiveProcessorCount=2",
                        classpath=[str(jars/"*"),str(jars/"bio-formats"/"*"),
                                   str(next((fiji/"plugins").glob("bio-formats_plugins-*.jar")))])
    J=jpype.JClass
    J("loci.common.DebugTools").setRootLevel("WARN")
    opts=J("loci.plugins.in.ImporterOptions")()
    opts.setId(str(path))
    opts.setQuiet(True)
    opts.setOpenAllSeries(True)
    reference=J("loci.plugins.BF").openImagePlus(opts)
    home=Home()
    builder=Builder(home)
    builder.show()
    try:
        builder.add([path])
        rows=list(builder.rows())
        assert len(rows)==len(reference),builder.status.text()
        for i,(_,src,_) in enumerate(rows):
            ref=reference[i]
            title=str(ref.getTitle())
            print(title,src.series_name,src.shape)
            assert src.series_name and src.series_name in title
            assert src.series_name in builder.table.item(rows[i][0],2).text()
            assert src.shape==(ref.getNFrames(),ref.getNSlices(),ref.getNChannels(),ref.getHeight(),ref.getWidth())
        capture(builder,f"vendor-project-{index}")
        source=rows[index][1]
        field=source.field(frame,"01","A","Whole image")
        def series(*args):
            assert source.series_name in args[3][index]
            return args[3][index],True
        monkeypatch.setattr(W.QInputDialog,"getItem",series)
        monkeypatch.setattr(W.QInputDialog,"getInt",lambda *_:(frame,True))
        session.select(path)
        assert source.series_name in session.name.text()
        capture(session,f"vendor-launcher-{index}")
        assert session.name.text().count(path.name)==1
        assert session.tiles[0].geometry().bottom()<session.tiles[2].geometry().top()
        assert session.tiles[3].geometry().bottom()<session.status.geometry().top()
        imp=reference[index]
        cal=imp.getCalibration()
        spacing=(cal.pixelDepth,cal.pixelHeight,cal.pixelWidth)
        print("Spacing",cal.getUnit(),spacing,session.spacing,field.spacing_um)
        assert session.spacing==pytest.approx(spacing)
        assert field.spacing_um==pytest.approx(spacing)
        for c in range(1,imp.getNChannels()+1):
            planes=[]
            for z in range(1,imp.getNSlices()+1):
                pixels=imp.getStack().getPixels(imp.getStackIndex(c,z,frame))
                planes.append(np.asarray(pixels).view(f"u{imp.getBitDepth()//8}").reshape(imp.getHeight(),imp.getWidth()))
            np.testing.assert_array_equal(session.channels[f"C{c}"],planes)
            np.testing.assert_array_equal(field.channels[f"Channel {c}"],planes)
        click(session,session.tiles[0])
        session.child.primary.setCurrentText("C2")
        W.QApplication.processEvents()
        np.testing.assert_array_equal(session.child.input,field.channels["Channel 2"])
        editor=session.child.editor
        editor.search.setText("Gaussian Blur")
        editor.inputs["sigma"].setValue(2)
        assert editor.pixel_values()["sigma"]==pytest.approx(2/cal.pixelWidth)
        click(session.child,"Add step")
        assert editor.recipe.steps[-1].params["sigma"]==pytest.approx(2/cal.pixelWidth)
        for _ in range(100):
            if not session.child.timer.isActive():
                break
            QTest.qWait(20)
        assert not session.child.timer.isActive()
        assert session.child.output is not None,session.child.status.text()
        assert not np.array_equal(session.child.output,session.child.input)
        np.testing.assert_array_equal(session.child.output,editor.recipe.run(field.channels["Channel 2"]))
        capture(session.child,f"vendor-width-{index}")
    finally:
        for image in reference:
            image.close()
        builder.close()
        home.close()
