"""One-shot local transfer from a running Fiji. No server or persistent plugin."""
from base64 import b64encode,b64decode
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from qtpy import QtCore as Q,QtWidgets as W
from .editor import button,note,row

_SCRIPT=r"""
import ij.WindowManager
import ij.plugin.frame.RoiManager
import ij.io.FileSaver
import ij.io.RoiEncoder
import java.util.zip.*
import java.nio.file.Files
import java.nio.file.StandardCopyOption
def dir=new File(new String(Base64.decoder.decode('SESSION'),'UTF-8'))
def file={name -> new File(dir,name)}
if (!dir.isDirectory() || !file('connected').createNewFile()) return
def publish={name,text ->
    file('pending').setText(text,'UTF-8')
    Files.move(file('pending').toPath(),file(name).toPath(),StandardCopyOption.ATOMIC_MOVE)
}
Thread.startDaemon {
    try {
        def images=[:]
        WindowManager.getIDList()?.each { id ->
            def image=WindowManager.getImage(id)
            if (image!=null) images[id.toString()]=image
        }
        def selection=WindowManager.getCurrentImage()?.getRoi()?.clone()
        def manager=RoiManager.getInstance2()?.getRoisAsArray()?.collect {it.clone()} ?: []
        def titles=images.collect {id,img -> id+' '+Base64.encoder.encodeToString(img.title.getBytes('UTF-8'))}
        publish('catalog',manager.size()+' '+(selection!=null?'1':'0')+'\n'+titles.join('\n'))
        for (int i=0;i<6000 && dir.isDirectory() && !file('request').exists();i++) Thread.sleep(100)
        if (!dir.isDirectory()) return
        if (!file('request').exists()) throw new IOException('Connection expired. Reconnect to Fiji.')
        file('request').readLines('UTF-8').eachWithIndex {key,index ->
            if (!dir.isDirectory()) throw new IOException('Cancelled')
            if (key=='manager' || key=='selection') {
                def rois=key=='manager'?manager:[selection]
                file(index+'.zip').withOutputStream { stream ->
                    def zip=new ZipOutputStream(stream)
                    rois.eachWithIndex {roi,n ->
                        zip.putNextEntry(new ZipEntry(n+'.roi'))
                        zip.write(RoiEncoder.saveAsByteArray(roi))
                        zip.closeEntry()
                    }
                    zip.finish()
                }
            } else {
                def img=images[key]
                if (img==null || !img.is(WindowManager.getImage(img.ID)))
                    throw new IOException('An image closed. Reconnect to Fiji.')
                if (img.nChannels!=1 || img.nFrames!=1 || img.bitDepth==24)
                    throw new IOException('Choose single-channel images or Z stacks without time points.')
                if (!img.lockSilently()) throw new IOException('Image busy. Reconnect after processing.')
                try {
                    def data=new FileSaver(img).serialize()
                    if (!data) throw new IOException('Unable to copy '+img.title)
                    file(index+'.tif').bytes=data
                } finally {img.unlock()}
            }
        }
        publish('done','ready')
    } catch(Exception e) {
        if (dir.isDirectory()) publish('error',e.message ?: e.toString())
    }
}
"""


class FijiInputs(W.QDialog):
    def __init__(self,parent,fields):
        super().__init__(parent)
        self.setWindowTitle("Open images in Fiji")
        self.resize(640,480)
        self.fields=fields
        self.temp=TemporaryDirectory(prefix="PyFLASH-Fiji-")
        self.folder=Path(self.temp.name)
        self.script=self.folder/"Connect_PyFLASH.groovy"
        self.script.write_text(_SCRIPT.replace("SESSION",b64encode(str(self.folder).encode()).decode()),"utf8")
        layout=W.QVBoxLayout(self)
        self.message=note("In Fiji choose File > Open, paste this path and run the script in the Script Editor. "
                          "Keep the source images open until the copy finishes.")
        layout.addWidget(self.message)
        path=W.QLineEdit(str(self.script))
        path.setReadOnly(True)
        self.link=row(path,button("Copy path",lambda:W.QApplication.clipboard().setText(path.text())))
        layout.addWidget(self.link)
        self.grid=W.QFormLayout()
        layout.addLayout(self.grid)
        self.boxes={}
        self.use=button("Use selected",self.request,True)
        self.use.setEnabled(False)
        layout.addStretch()
        layout.addWidget(row(button("Cancel",self.reject),self.use))
        self.timer=Q.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(150)
        self.finished.connect(self.finish)

    def finish(self,result):
        self.timer.stop()
        if not result:
            self.temp.cleanup()

    def choices(self):
        header,*entries=(self.folder/"catalog").read_text("utf8").splitlines()
        count,active=map(int,header.split())
        images=[]
        for line in entries:
            key,encoded=line.split(" ",1)
            images.append((b64decode(encoded).decode(),key))
        self.link.hide()
        self.message.setText("Choose the images to copy. The active selection and ROI Manager reflect "
                             "the moment you ran the script. Unchanged rows keep their existing files.")
        for label,field,kind in self.fields:
            box=W.QComboBox()
            box.addItem("Keep current" if field.text() else "None","")
            if kind=="image":
                for title,key in images:
                    box.addItem(title,key)
            else:
                if count:
                    box.addItem(f"ROI Manager ({count})","manager")
                if active and kind=="region":
                    box.addItem("Active selection","selection")
            box.setEnabled(box.count()>1)
            self.grid.addRow(label,box)
            self.boxes[label]=box
        labels=[key for key in self.boxes if key.startswith("Labels ")]
        if labels:
            from .colocalization_dialog import preferences
            store=preferences()
            previous=[key for key in labels if store.value("fiji/"+key,"")]
            if len(previous)>=2 and all(self.boxes[key].findText(store.value("fiji/"+key))>0 for key in previous):
                for key in previous:
                    self.boxes[key].setCurrentText(store.value("fiji/"+key))
            elif not any(field.text() and not field.text().startswith("From Fiji: ") for key,field,_ in self.fields if key in labels):
                for i,key in enumerate(labels[:len(images)][:2]):
                    self.boxes[key].setCurrentIndex(i+1)
            for key,box in self.boxes.items():
                if not key.startswith("Labels "):
                    title=store.value("fiji/"+key,"")
                    if title and box.findText(title)>0:
                        box.setCurrentText(title)
        self.use.setEnabled(True)

    def request(self):
        self.selected=[]
        for label,field,kind in self.fields:
            box=self.boxes[label]
            key=box.currentData()
            if key:
                name=re.sub(r'[^\w .()-]','_',box.currentText()).strip(" .")[:90]
                name=re.sub(r'(?i)\.tiff?$','',name) or "Image"
                self.selected.append((field,key,name,kind))
        if not self.selected:
            self.message.setText("Select at least one input.")
            return
        self.use.setEnabled(False)
        for box in self.boxes.values():
            box.setEnabled(False)
        self.message.setText("Copying selected inputs from Fiji...")
        pending=self.folder/"choices"
        pending.write_text("\n".join(item[1] for item in self.selected),"utf8")
        pending.rename(self.folder/"request")

    def poll(self):
        try:
            if (self.folder/"error").exists():
                raise ValueError((self.folder/"error").read_text("utf8"))
            if not self.boxes and (self.folder/"catalog").exists():
                self.choices()
            if (self.folder/"done").exists():
                updates=[]
                for i,(field,key,name,kind) in enumerate(self.selected):
                    suffix=".tif" if kind=="image" else ".zip"
                    path=self.folder/str(i)/(name+suffix)
                    path.parent.mkdir()
                    (self.folder/(str(i)+suffix)).rename(path)
                    updates.append((field,path))
                parent=self.parent()
                parent.fiji_copies.append(self.temp)
                for field,path in updates:
                    label=next(label for label,item,_ in self.fields if item is field)
                    parent.fiji_titles[str(path)]=(label,self.boxes[label].currentText())
                    field.setText(str(path))
                    field.setCursorPosition(len(str(path)))
                self.accept()
        except (OSError,ValueError) as exc:
            self.timer.stop()
            self.use.setEnabled(False)
            self.message.setText(str(exc)+" Cancel and reconnect to try again.")


def connect_button(parent,fields):
    parent.fiji_copies=[]
    parent.fiji_titles={}
    def release(*args):
        for temp in parent.fiji_copies:
            temp.cleanup()
        parent.fiji_copies.clear()
    parent.finished.connect(release)
    def show():
        parent.fiji_picker=FijiInputs(parent,fields())
        parent.fiji_picker.open()
    return button("From Fiji...",show)
