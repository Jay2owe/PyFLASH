"""Short-lived, opt-in exchange with Fiji's existing ImageJ Recorder."""
from pathlib import Path
from tempfile import TemporaryDirectory
from base64 import b64encode

from .macro import Macro

# Run in Fiji's Groovy editor. The timer owns no window and never changes the
# user's Recorder flags. Only the suffix added during this connection leaves Fiji.
_SCRIPT = r"""
import ij.plugin.frame.Recorder
import javax.swing.Timer
import java.nio.file.Files
import java.nio.file.StandardCopyOption

def dir = new File(new String(Base64.decoder.decode('SESSION'), 'UTF-8'))
def active = new File(dir, 'active')
if (!active.isFile() || !new File(dir,'connected').createNewFile()) return
def recorder = Recorder.getInstance()
if (recorder == null || !Recorder.record) {
    new File(dir,'error').setText('Open the Fiji Recorder in Macro mode, then reconnect.', 'UTF-8')
    return
}
def before = recorder.getText()
def previous = null
def timer = new Timer(200, null)
timer.addActionListener {
    try {
        if (!active.isFile() || System.currentTimeMillis() - active.lastModified() > 60000) {
            timer.stop()
            return
        }
        if (Recorder.getInstance() != recorder || !Recorder.record)
            throw new IllegalStateException('The Fiji Recorder closed or stopped recording.')
        def current = recorder.getText()
        if (!current.startsWith(before))
            throw new IllegalStateException('The earlier Fiji recording changed. Reconnect to continue.')
        def text = current.substring(before.length())
        if (text != previous) {
            def tmp = new File(dir, 'pending')
            tmp.setText(text, 'UTF-8')
            Files.move(tmp.toPath(), new File(dir,'commands').toPath(),
                StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
            previous = text
        }
        if (new File(dir,'stop').exists()) {
            timer.stop()
            new File(dir,'done').createNewFile()
        }
    } catch (Exception e) {
        timer.stop()
        if (active.isFile()) new File(dir,'error').setText(e.message ?: e.toString(), 'UTF-8')
    }
}
timer.start()
"""


class FijiCapture:
    def __init__(self,base):
        self.base=base
        self.temp=TemporaryDirectory(prefix="MacroBuilder-")
        self.folder=Path(self.temp.name)
        self.script=self.folder/"Connect_MacroBuilder.groovy"
        location=b64encode(str(self.folder).encode()).decode()
        self.script.write_text(_SCRIPT.replace("SESSION",location),encoding="utf8")
        (self.folder/"active").touch()
        self.last=None
        self.received=None
        self.invalid=False

    def poll(self):
        folder=self.folder
        (folder/"active").touch()
        if (folder/"error").exists():
            raise RuntimeError((folder/"error").read_text("utf8"))
        path=folder/"commands"
        if not path.exists():
            return None
        # The Script Editor can record its own Run command after the
        # connection starts. Ignore only this session's exact script path.
        launch={f'run("script:{name}");' for name in (str(self.script),self.script.as_posix())}
        text="".join(line for line in path.read_text("utf8").splitlines(keepends=True)
                     if line.strip() not in launch)
        self.received=text
        if text==self.last and not self.invalid:
            return None
        self.invalid=True
        combined=self.base
        if text.strip():
            if "@ihf-dag" in text:
                raise ValueError("Load branching graphs as a saved macro.")
            for step in Macro.from_imagej(text).steps:
                combined=combined.then(step.name,**step.params)
        self.invalid=False
        self.last=text
        return combined

    def close(self):
        (self.folder/"active").unlink(missing_ok=True)
        self.temp.cleanup()
