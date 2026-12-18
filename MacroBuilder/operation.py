"""Run a user-requested filter or export with cancellable progress."""
from concurrent.futures import CancelledError,ThreadPoolExecutor
from threading import Event
from qtpy import QtCore as C,QtWidgets as W
from .progress import watching


def perform(parent,title,work):
    stop=Event()
    progress=(title,0,0)

    def update(text,done,total):
        nonlocal progress
        if stop.is_set():
            raise CancelledError("Stopped before applying the next step.")
        progress=(text.replace("_"," "),done,total)

    def run():
        with watching(update):
            return work()

    dialog=W.QProgressDialog(title,"Stop",0,0,parent)
    dialog.setWindowTitle(title)
    dialog.setWindowModality(C.Qt.ApplicationModal)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.canceled.connect(stop.set)
    dialog.setMinimumDuration(400)
    dialog.setValue(0)
    loop=C.QEventLoop()
    timer=C.QTimer()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(run)
            def poll():
                if future.done():
                    loop.quit()
                    return
                if stop.is_set():
                    dialog.setCancelButton(None)
                    dialog.setLabelText("Stopping after the current step…")
                    dialog.show()
                    return
                text,done,total=progress
                dialog.setLabelText(text)
                dialog.setRange(0,total)
                dialog.setValue(done)
            timer.timeout.connect(poll)
            timer.start(40)
            loop.exec()
            return future.result()
    finally:
        timer.stop()
        dialog.reset()
        dialog.deleteLater()
