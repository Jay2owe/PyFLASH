"""Interactive two-channel examples using the same native spatial measurements."""
from qtpy import QtCore as Q,QtWidgets as W
import numpy as np

from .editor import note,combo,row
from .linked_objects import Map
from .method_catalog import CURVES


EXPLAIN={
    "cpc":("Coincident","Does the orange target cover the centre of the large cyan object?"),
    "distance-tolerance":("Distance","Centre-to-centre distance in pixels. The example tolerance is 15 pixels."),
    "volume-overlap":("VolumeOverlap","Percentage of the large source covered by any target."),
    "jaccard-dice":("Jaccard","Jaccard divides shared pixels by the union. Dice divides twice the shared pixels by the sum of both areas."),
    "containment":("Containment","Does either object lie at least 98% inside the other?"),
    "bounding-box":("BoxOverlap","Percentage of the source bounding rectangle covered by the best target rectangle."),
    "territory-occupancy":("Occupancy","Target centres in the source territory divided by the count expected from its area."),
    "whole-image-intensity":("Pearson","Correlation of the two simulated signals across all pixels, including background."),
    "per-object-intensity":("Pearson","Correlation of the two simulated signals inside the large source object."),
    "cross-g":("CrossG","Fraction of source centres with a target centre within 20 pixels in XY."),
    "cross-k":("CrossK","Edge-corrected target count within 20 pixels in XY, divided by target density."),
    "cross-l":("CrossL","Equivalent radius in pixels from the square root of cross-K divided by pi."),
    "cross-pair-correlation":("PairCorrelation","Change in cross-K from 10 to 20 pixels divided by the area of that ring."),
}


class MethodExample(W.QDialog):
    def __init__(self,parent,method):
        super().__init__(parent)
        self.resize(590,470)
        self.setWindowTitle("Try a spatial measurement")
        self.method=combo(["Centroid coincidence" if key=="cpc" else key.replace("-"," ").title() for key in EXPLAIN])
        self.method.setCurrentIndex(list(EXPLAIN).index(method))
        self.map=Map()
        self.distance=W.QSlider(Q.Qt.Horizontal)
        self.distance.setRange(0,65)
        self.distance.setValue(11)
        self.explanation=note("")
        self.value=W.QLabel()
        layout=W.QVBoxLayout(self)
        layout.addWidget(self.method)
        layout.addWidget(self.explanation)
        layout.addWidget(self.map,1)
        layout.addWidget(note("Cyan marks the source, orange the target and white their overlap. The smaller source also contributes to spatial statistics."))
        layout.addWidget(row(W.QLabel("Move target"),self.distance))
        layout.addWidget(self.value)
        self.method.currentIndexChanged.connect(self.draw)
        self.distance.valueChanged.connect(self.draw)
        self.draw()

    def draw(self,*_):
        from ObjectColocalizationSuite import compare
        key=list(EXPLAIN)[self.method.currentIndex()]
        column,description=EXPLAIN[key]
        self.explanation.setText(description)
        y,x=np.ogrid[:72,:124]
        d=self.distance.value()
        ra=(x-35)**2+(y-30)**2
        rb=(x-35-d)**2+(y-30)**2
        a=(ra<18**2).astype("uint16")
        a[(x-93)**2+(y-47)**2<10**2]=2
        b=(rb<13**2).astype("uint16")
        self.map.display(a,b,1,1)
        result=compare(a,b,signals=(np.exp(-ra/220),np.exp(-rb/170)),
                       thresholds=(.15,.15),radii=[10,20],tolerance=15)
        if key in CURVES:
            record=result.curves.iloc[1]
        elif key=="whole-image-intensity":
            record=result.whole.iloc[0]
        else:
            record=result.objects.iloc[0]
        value=record[column]
        shown=f"{value:.4g}" if isinstance(value,float) else str(value).replace("_"," ")
        if key=="jaccard-dice":
            shown+=f"   ·   Dice {record.Dice:.4g}"
        if key=="distance-tolerance":
            shown+="   ·   "+("within tolerance" if record.Near else "outside tolerance")
        self.value.setText(f"Offset {d} px   ·   {column}   {shown}")
