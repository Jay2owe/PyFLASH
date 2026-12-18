"""Link measured labels to their original field, direction and profile bins."""
import numpy as np
from qtpy import QtCore as Q,QtGui as G,QtWidgets as W

from .editor import combo,note,row
from .result_table import ResultTable
from .workflow import IDENTITY


class Map(W.QGraphicsView):
    picked=Q.Signal(int,int)
    def __init__(self):
        super().__init__()
        self.setScene(W.QGraphicsScene(self))
        self.setMinimumSize(200,150)
        self.setBackgroundBrush(G.QColor("#101c26"))

    def display(self,a,b,source,target):
        rgb=np.full((*a.shape,3),[13,24,34],dtype=np.uint8)
        rgb[a!=0]=[26,121,142]
        if source:
            rgb[a==source]=[60,222,242]
        if b is not None:
            rgb[b!=0]=[156,76,61]
            if target:
                rgb[b==target]=[255,149,95]
            rgb[(a!=0)&(b!=0)]=[218,207,184]
            if source:
                rgb[(a==source)&(b!=0)]=[255,255,255]
        if b is not None:
            from scipy.ndimage import binary_erosion
            for plane,label,color in ((a,source,[50,222,242]),(b,target,[255,149,95])):
                if label:
                    mask=plane==label
                    rgb[mask & ~binary_erosion(mask)]=color
        h,w=a.shape
        image=G.QImage(rgb.data,w,h,w*3,G.QImage.Format_RGB888).copy()
        self.scene().clear()
        self.scene().addPixmap(G.QPixmap.fromImage(image))
        self.setSceneRect(0,0,w,h)
        self.fitInView(self.sceneRect(),Q.Qt.KeepAspectRatio)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect(),Q.Qt.KeepAspectRatio)

    def mousePressEvent(self,event):
        point=self.mapToScene(event.pos())
        if self.sceneRect().contains(point):
            self.picked.emit(int(point.x()),int(point.y()))


class Curves(W.QWidget):
    picked=Q.Signal(int)
    def __init__(self):
        super().__init__()
        self.setMinimumSize(220,160)
        self.lines={}
        self.current=None

    def set_profiles(self,frame,label,value):
        self.current=label
        values=frame[value].to_numpy(dtype=float)
        finite=values[np.isfinite(values)]
        self.lo,self.hi=(float(finite.min()),float(finite.max())) if len(finite) else (0,1)
        if value=="Normalized":
            self.lo,self.hi=0,1
        elif self.hi==self.lo:
            self.lo,self.hi=self.lo-1,self.hi+1
        self.lines={int(k):(g.sort_values("Bin")[value].to_numpy(dtype=float)-self.lo)/(self.hi-self.lo)
                    for k,g in frame.groupby("Label",sort=False)}
        self.update()

    def segments(self):
        for key,values in self.lines.items():
            pts=[Q.QPointF(36+i*(self.width()-52)/max(1,len(values)-1),
                           self.height()-32-y*(self.height()-53)) if np.isfinite(y) else None
                 for i,y in enumerate(values)]
            yield key,pts

    def paintEvent(self,event):
        p=G.QPainter(self)
        p.fillRect(self.rect(),G.QColor("white"))
        p.setRenderHint(G.QPainter.Antialiasing)
        p.setPen(G.QColor("#455862"))
        if not self.lines:
            p.end()
            return
        p.drawText(4,16,f"{self.hi:.3g}")
        p.drawText(4,self.height()-30,f"{self.lo:.3g}")
        p.drawText(35,self.height()-9,"First bin")
        p.drawText(self.width()-67,self.height()-9,"Last bin")
        p.drawLine(34,20,34,self.height()-32)
        p.drawLine(34,self.height()-32,self.width()-14,self.height()-32)
        for key,points in sorted(self.segments(),key=lambda pair:pair[0]==self.current):
            active=key==self.current
            p.setPen(G.QPen(G.QColor("#066d80" if active else "#b0c3cd"),3 if active else 1))
            last=None
            for point in points:
                if point is not None:
                    p.drawEllipse(point,2,2)
                    if last is not None:
                        p.drawLine(last,point)
                last=point
        p.end()

    def mousePressEvent(self,event):
        cursor=Q.QPointF(event.pos())
        hits=[]
        for key,points in self.segments():
            for i,b in enumerate(points):
                if b is None:
                    continue
                a=points[i-1] if i and points[i-1] is not None else b
                ab=b-a
                t=max(0.,min(1.,Q.QPointF.dotProduct(cursor-a,ab)/max(1.,Q.QPointF.dotProduct(ab,ab))))
                delta=cursor-(a+ab*t)
                if Q.QPointF.dotProduct(delta,delta)<=64:
                    hits.append((Q.QPointF.dotProduct(delta,delta),key))
        if hits:
            nearest=min(hits)[0]
            keys=list(dict.fromkeys(k for distance,k in sorted(hits) if distance<=nearest+1))
            self.picked.emit(keys[(keys.index(self.current)+1)%len(keys)] if self.current in keys else keys[0])


PARTNERS={"Partner":"Best overlap","CentroidPartner":"At centroid","Nearest":"Nearest",
          "BoxPartner":"Bounding boxes","TerritoryPartner":"Territory"}


class ObjectView(W.QDialog):
    def __init__(self,parent,frame,*,result=None,maps=None,start=0):
        super().__init__(parent)
        self.resize(930,680)
        self.frame=frame.reset_index(drop=True)
        self.result,self.maps=result,maps
        self.profiles="Normalized" in frame and "Bin" in frame
        self.setWindowTitle("Explore object profiles" if self.profiles else "Explore measured objects")
        layout=W.QVBoxLayout(self)
        self.scope=combo([])
        self.series=combo([])
        self.slice=W.QSpinBox()
        self.slice.setRange(1,1)
        self.slice.setMaximumWidth(76)
        self.value=combo(["Mean","Normalized"])
        self.value.setVisible(self.profiles)
        self.value.currentTextChanged.connect(lambda *_:self.select_row(self.table.currentIndex()))
        controls=W.QHBoxLayout()
        for widget,weight in ((W.QLabel("Image"),0),(self.scope,3),(self.series,2),(self.value,1),(W.QLabel("Slice"),0),(self.slice,0)):
            controls.addWidget(widget,weight)
        layout.addLayout(controls)
        self.image=Map()
        self.curves=Curves()
        self.curves.setVisible(self.profiles)
        view=W.QSplitter()
        view.addWidget(self.image)
        view.addWidget(self.curves)
        layout.addWidget(view,3)
        self.detail=note("")
        layout.addWidget(self.detail)
        self.table=ResultTable()
        layout.addWidget(self.table,2)
        self.groups=[]
        cols=["Source Channel","Target Channel"] if maps is not None else list(IDENTITY)
        if "Direction" in frame:
            cols.append("Direction")
        initial=0
        for i,(key,data) in enumerate(self.frame.groupby(cols,sort=False)):
            if start in data.index:
                initial=i
            self.groups.append((key,data))
            self.scope.addItem(" / ".join(map(str,key)))
        self.scope.setCurrentIndex(initial)
        self.scope.currentIndexChanged.connect(self.change_field)
        self.series.currentIndexChanged.connect(self.change_series)
        self.slice.valueChanged.connect(self.draw)
        self.image.picked.connect(self.pick_pixel)
        self.curves.picked.connect(self.pick_label)
        self.table.selectionModel().currentRowChanged.connect(self.select_row)
        self.change_field(start=start)

    def change_field(self,*_,start=None):
        key,data=self.groups[self.scope.currentIndex()]
        if self.maps is not None:
            self.a,self.b=self.maps[key[0]],self.maps[key[1]]
        else:
            field=key[:4]
            self.a=self.result.segmentation[field].labels
            other=self.result.partners.get(field)
            self.b=None if self.profiles or other is None else other.labels
            if len(key)>4 and key[-1]=="B to A":
                self.a,self.b=self.b,self.a
        with Q.QSignalBlocker(self.slice):
            self.slice.setRange(1,len(self.a) if self.a.ndim==3 else 1)
        with Q.QSignalBlocker(self.series):
            self.series.clear()
            if self.profiles:
                for name,part in data.groupby(["Channel","Axis"],sort=False):
                    self.series.addItem(" / ".join(map(str,name)),name)
                    if start in part.index:
                        self.series.setCurrentIndex(self.series.count()-1)
            else:
                for col,title in PARTNERS.items():
                    if col in data:
                        self.series.addItem(title,col)
                if not self.series.count():
                    self.series.addItem("Source labels")
        self.change_series(start=start)

    def change_series(self,*_,start=None):
        _,data=self.groups[self.scope.currentIndex()]
        if self.profiles:
            channel,axis=self.series.currentData()
            data=data[(data.Channel==channel)&(data.Axis==axis)]
        self.data=data
        self.table.show_frame(data)
        self.table.setCurrentIndex(self.table.model().index(data.index.get_loc(start) if start in data.index else 0,0))

    def select_row(self,index,*_):
        if not index.isValid():
            return
        rec=self.data.iloc[index.row()]
        self.label=int(rec.Label)
        target=rec.get(self.series.currentData(),0) if not self.profiles else 0
        self.partner=int(target) if np.isfinite(target) else 0
        if self.a.ndim==3:
            counts=np.count_nonzero(self.a==self.label,axis=(1,2))
            if not counts[self.slice.value()-1] and counts.any():
                self.slice.setValue(int(counts.argmax()+1))
        if self.profiles:
            self.curves.set_profiles(self.data,self.label,self.value.currentText())
        self.draw()

    def pick_label(self,label):
        hits=np.flatnonzero(self.data.Label.to_numpy()==label)
        if len(hits):
            self.table.selectRow(int(hits[0]))
            self.table.scrollTo(self.table.model().index(int(hits[0]),0))

    def planes(self):
        def plane(a):
            return a[self.slice.value()-1] if a is not None and a.ndim==3 else a
        return plane(self.a),plane(self.b)

    def pick_pixel(self,x,y):
        a,b=self.planes()
        if a[y,x]:
            self.pick_label(int(a[y,x]))
        elif b is not None and b[y,x] and self.series.currentData() in self.data:
            hits=np.flatnonzero(self.data[self.series.currentData()].to_numpy()==b[y,x])
            if len(hits):
                self.table.selectRow(int(hits[0]))

    def draw(self,*_):
        if not hasattr(self,"label"):
            return
        a,b=self.planes()
        self.image.display(a,b,self.label,self.partner)
        detail=f"Label {self.label} in cyan. "
        if self.profiles:
            detail+=self.value.currentText()+" intensity by bin. Click a curve or object to select it. Click coincident curves again to cycle."
        elif b is not None:
            detail+=f"Target {self.partner or 'unmatched'} in orange. White shows overlap." if self.partner else "Orange shows the target channel. White shows overlap."
        self.detail.setText(detail)
