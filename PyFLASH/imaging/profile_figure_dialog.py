"""Inspect the same aggregate profile figures as the exported images."""
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W
from .editor import button,combo,note,row
from .profile_figures import panels,render


class ProfileFigures(W.QDialog):
    def __init__(self,parent,result):
        super().__init__(parent)
        self.setWindowTitle("Object Intensity Profiling - Aggregate figures")
        self.resize(900,615)
        layout=W.QVBoxLayout(self)
        self.result=result
        self.options={}
        for panel in panels(result):
            self.options.setdefault(panel[0],{})[panel[1]]=panel
        self.scope=combo(list(self.options))
        self.axis=combo([])
        controls=W.QHBoxLayout()
        controls.addWidget(W.QLabel("Image or classes"))
        controls.addWidget(self.scope,3)
        controls.addWidget(W.QLabel("Profile"))
        controls.addWidget(self.axis,2)
        layout.addLayout(controls)
        self.canvas=W.QLabel()
        self.canvas.setAlignment(Q.Qt.AlignCenter)
        self.canvas.setMinimumSize(200,120)
        self.canvas.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        layout.addWidget(self.canvas,1)
        self.detail=note("")
        layout.addWidget(self.detail)
        self.previous=button("Previous",lambda:self.move(-1))
        self.next=button("Next",lambda:self.move(1))
        self.individual=button("Explore individual objects",self.explore)
        self.individual.setEnabled("profiles" in result.tables and not result.tables["profiles"].empty)
        layout.addWidget(row(self.previous,self.next,self.individual,button("Close",self.accept)))
        self.scope.currentIndexChanged.connect(self.refresh)
        self.axis.currentIndexChanged.connect(self.draw)
        self.refresh()

    def explore(self):
        from .linked_objects import ObjectView
        from .workflow import IDENTITY
        frame=self.result.tables["profiles"]
        panel=self.options[self.scope.currentText()][self.axis.currentText()]
        target=panel[-1]
        start=0
        if len(target) and set(IDENTITY)<=set(target):
            mask=frame.Axis==panel[2]
            for col in IDENTITY:
                mask &= frame[col]==target[col].iloc[0]
            if mask.any():
                start=int(mask.to_numpy().argmax())
        self.linked=ObjectView(self,frame,result=self.result,start=start)
        self.linked.show()

    def refresh(self):
        self.scope.setToolTip(self.scope.currentText())
        old=self.axis.currentText()
        with Q.QSignalBlocker(self.axis):
            self.axis.clear()
            self.axis.addItems(list(self.options.get(self.scope.currentText(),{})))
            if self.axis.findText(old)>=0:
                self.axis.setCurrentText(old)
        self.draw()

    def move(self,step):
        self.axis.setCurrentIndex(self.axis.currentIndex()+step)

    def draw(self):
        self.previous.setEnabled(self.axis.currentIndex()>0)
        self.next.setEnabled(self.axis.currentIndex()+1<self.axis.count())
        if not self.axis.count():
            self.detail.setText("No measured profile curves. Select a profile and measure objects first.")
            return
        panel=self.options[self.scope.currentText()][self.axis.currentText()]
        self.pixmap=G.QPixmap()
        if not self.pixmap.loadFromData(render(panel),"PNG"):
            raise ValueError("Could not display the profile figure.")
        self.fit()
        counts=panel[-1].Count
        count=(f"{counts.min()} to {counts.max()} objects" if counts.min()!=counts.max() else
               "1 object" if counts.max()==1 else f"{counts.max()} objects")
        self.detail.setText(f"{count} per bin. Error bars show the standard error of the mean for "
                            "two or more objects. Empty bins leave gaps.")

    def fit(self):
        if hasattr(self,"pixmap"):
            self.canvas.setPixmap(self.pixmap.scaled(self.canvas.size(),Q.Qt.KeepAspectRatio,Q.Qt.SmoothTransformation))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit()
