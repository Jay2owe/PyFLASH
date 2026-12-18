"""Transfer whole fields to the PySide6 editor without mixing Qt libraries."""
import json
import os
import subprocess
import sys
from threading import Thread

import numpy as np


class ArrayPipe:
    """Expose only sequential operations so NumPy never seeks on the pipe."""
    def __init__(self,stream):
        self.read=stream.read
        self.write=stream.write


def metadata_cells(table,identities):
    """Older editors have only the image, condition and subject columns."""
    columns=table.columnCount()
    for row,values in enumerate(identities):
        for column,text in enumerate(values[:min(columns-1,3)],1):
            yield table.item(row,column),text


def open_editor(images,channels,identities,pitch,ready=None,*,choice=None):
    from PySide6.QtCore import QTimer
    import FigurePanelBuilder as panels
    if choice and (choice["column"] or choice["manual"] or choice["name"]):
        from FigurePanelBuilder.channel_page import ChannelPage
        if not hasattr(ChannelPage,"set_measurement"):
            raise ValueError("Update FigurePanelBuilder to open named figures with measurement guidance.")
    window=panels.launch(images)
    timer=QTimer(window)

    def initialise():
        if window.base is None and window.job is not None:
            return
        timer.stop()
        if window.base is None or window.source is not images:
            if ready:
                ready(None)
            return
        window.flash_export=True
        # FLASH ranks individual fields. Restoring a project uses its own saved rule.
        window.ranking.setCurrentText("Rank fields")
        for i,name in enumerate(channels):
            window.channels.item(i,0).setText(name)
        for cell,text in metadata_cells(window.meta,identities):
            cell.setText(text)
        if pitch is not None:
            window.pixel.setText(str(pitch))
        if choice:
            window.figure_name=choice["name"]
            if choice["column"]:
                window.set_measurement(choice["column"],dict(zip(images,choice["values"],strict=True)))
            if choice["manual"]:
                from PySide6.QtCore import Qt
                window.unguided=True
                window.mode.setCurrentIndex(2)
                for i in range(window.picks.rowCount()):
                    window.picks.item(i,0).setCheckState(Qt.Unchecked)
            window.changed()
        window.source_label.setToolTip("PyFLASH whole fields")
        if ready:
            ready(window)

    timer.timeout.connect(initialise)
    timer.start(50)
    return window


def separate_editor(images,channels,identities,pitch,*,check=False,choice=None):
    # An anonymous pipe keeps the raw image data and identifiers out of the
    # command line, temporary files, and user clipboard.
    command=[sys.executable,"-m","PyFLASH.imaging.panel_handoff"]
    env=dict(os.environ,QT_API="pyside6")
    env.pop("QT_PLUGIN_PATH",None)
    env.pop("QT_QPA_PLATFORM_PLUGIN_PATH",None)
    if check:
        env["QT_QPA_PLATFORM"]="offscreen"
        command.append("--check")
    child=subprocess.Popen(command,stdin=subprocess.PIPE,
                           stdout=subprocess.DEVNULL,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),env=env)

    def send():
        try:
            with child.stdin as stream:
                stream.write((json.dumps([list(images),channels,identities,pitch,choice])+"\n").encode())
                for image in images.values():
                    np.lib.format.write_array(ArrayPipe(stream),image,allow_pickle=False)
        except BrokenPipeError:
            pass
    Thread(target=send,daemon=True).start()
    return child


def main():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    app=QApplication([])
    stream=sys.stdin.buffer
    names,channels,identities,pitch,choice=json.loads(stream.readline())
    images={name:np.lib.format.read_array(ArrayPipe(stream),allow_pickle=False) for name in names}
    check="--check" in sys.argv
    def verify(window):
        if window is None:
            app.exit(1)
            return
        def inspect():
            if window.job is not None:
                QTimer.singleShot(50,inspect)
                return
            ok=(window.ranking.currentText()=="Rank fields" and window.status.text()=="Ready" and bool(window.preview.scene().items())
                and window.meta.rowCount()==len(identities)
                and all(window.channels.item(i,0).text()==name for i,name in enumerate(channels))
                and window.meta.columnCount()>=3
                and all(cell.text()==text for cell,text in metadata_cells(window.meta,identities))
                and (pitch is None or float(window.pixel.text())==pitch))
            if choice and choice["column"]:
                ok=ok and window.result.settings["guiding_statistic"]==choice["column"] and window.figure_name==choice["name"]
                ok=ok and window.result.measurements.groupby("image").guiding_value.first().to_dict()==dict(zip(images,choice["values"]))
            window.close()
            app.exit(0 if ok else 1)
        QTimer.singleShot(100,inspect)
    window=open_editor(images,channels,identities,pitch,verify if check else None,choice=choice)
    if check:
        QTimer.singleShot(45000,lambda:app.exit(2))
    return app.exec()


if __name__=="__main__":
    sys.exit(main())
