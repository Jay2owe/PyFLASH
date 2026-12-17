import ij.IJ
import ij.WindowManager
import ij.gui.Roi
import ij.plugin.frame.Recorder
import ij.plugin.frame.RoiManager
import javax.swing.SwingUtilities
import java.awt.image.BufferedImage
import javax.imageio.ImageIO
import org.scijava.Context
import org.scijava.ui.swing.script.TextEditor

// The test runner creates an isolated Windows desktop before starting this JVM.
def bridge = new File(args[0])
def folder = bridge.parentFile
def out = new File(args[1])
def record = bridge.name.contains('MacroBuilder')
def log = new File(out, record?'editor-recorder.txt':'editor-images.txt')
def note = { msg -> log << msg + '\n' }
try {
    note('Initialising Fiji')
    def context = new Context()
    def editor
    def images = []
    def recorder
    def manager
    SwingUtilities.invokeAndWait {
        if (record) {
            recorder=new Recorder()
            Recorder.recordString('run("Add...", "value=100");\n')
        } else {
            manager=new RoiManager()
            manager.addRoi(new Roi(4,4,8,8))
            manager.addRoi(new Roi(4,24,8,8))
            ['Cells-1','Cells-2','Signal-1','Signal-2'].each { title ->
                def image=IJ.openImage(new File(title+'.tif').absolutePath)
                image.show()
                images << image
            }
            images.last().setRoi(new Roi(6,3,13,30))
            WindowManager.setCurrentWindow(images.last().window)
        }
        note('Opening '+bridge.name)
        editor = new TextEditor(context)
        editor.open(bridge)
        editor.setSize(940,640)
        editor.setVisible(true)
    }
    Thread.sleep(500)
    SwingUtilities.invokeAndWait {
        note('Language '+editor.currentLanguage)
        assert editor.textArea.text.contains('SESSION')==false
        assert editor.textArea.text.contains('Base64')
        def button=editor.tab.class.getDeclaredField('runit')
        button.accessible=true
        def run=button.get(editor.tab)
        assert run.showing && run.enabled
        note('Click '+run.text)
        run.doClick()
    }
    def ready = new File(folder,record?'commands':'catalog')
    for(int i=0;i<150 && !ready.exists();i++) Thread.sleep(100)
    SwingUtilities.invokeAndWait {
        def image=new BufferedImage(editor.width,editor.height,BufferedImage.TYPE_INT_RGB)
        def g=image.createGraphics()
        editor.printAll(g)
        g.dispose()
        ImageIO.write(image,'png',new File(out,record?'editor-recorder.png':'editor-images.png'))
        if(!ready.exists()) note(editor.errorScreen.text)
        assert ready.exists()
        if(record) Recorder.recordString('run("Add...", "value=3 stack");\n')
    }
    Thread.sleep(800)
    if (record) {
        note('Recorder '+Recorder.record+' '+recorder.getText())
        note('Sent '+ready.text)
        def error=new File(folder,'error')
        if (error.exists()) note(error.text)
    }
    note('Connected')
    for(int i=0;i<500 && folder.exists();i++) Thread.sleep(100)
    assert !folder.exists()
    if(record) assert Recorder.record
    else {
        assert manager.count==2
        assert images.every {it.window!=null && !it.isLocked()}
        assert images.last().roi.bounds.width==13
    }
    SwingUtilities.invokeAndWait {
        images.each { it.close() }
        manager?.dispose()
        recorder?.dispose()
        editor.dispose()
    }
    note('Finished')
    // Fiji intercepts System.exit. This test owns the isolated JVM.
    Runtime.runtime.halt(0)
} catch(Throwable error) {
    log.withWriterAppend('UTF-8') { stream -> error.printStackTrace(new PrintWriter(stream,true)) }
    Runtime.runtime.halt(1)
}
