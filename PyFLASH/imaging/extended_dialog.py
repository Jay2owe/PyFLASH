"""Select optional object columns and inclusive ranges before measuring."""
import math
from qtpy import QtWidgets as W
from ObjectSegmentation.extended import GROUPS,STANDARD_LIMITS,select
from .editor import button,note,row

TITLES={"morphology":"Object shape, size and intensity",
        "fractal":"Fractal complexity (XY projection)",
        "composite":"Composite shape indices (RI, SRI, PB, MP, VSD)",
        "arborization":"Arborization and Sholl measurements (slow)"}
LABELS={"feret_diameter_max":"Max Feret diameter","volume_calibrated":"Volume / area",
        "surface_area":"Surface area / perimeter","mean_intensity":"Mean intensity",
        "max_intensity":"Max intensity","ri":"Ramification index","sri":"Surface roughness index","pb":"Process burden",
        "mp":"Morphological polarity","vsd":"Volume span discrepancy",
        "fractal_dim_xy":"Fractal dimension (XY)","fractal_r2_xy":"Fractal fit R² (XY)",
        "sholl_critical_radius_um":"Sholl critical radius (µm)",
        "sholl_schoenen_index":"Sholl Schoenen index"}


class ExtendedMeasurements(W.QDialog):
    def __init__(self,parent,settings):
        super().__init__(parent)
        self.setWindowTitle("Extended measurements")
        self.resize(610,550)
        layout=W.QVBoxLayout(self)
        layout.addWidget(note("Add columns to each object's results. Sholl measurements use 5 µm steps and require a calibrated stack."))
        self.groups={}
        self.bounds={}
        keys=select(settings.get("features",()))
        fields=getattr(parent,"fields",())
        calibrated={f.spacing_um is not None for f in fields}
        self.mixed_units=len(calibrated)>1
        self.mixed_dimensions=len({next(iter(f.channels.values())).ndim for f in fields})>1
        units="µm" if calibrated=={True} else "px" if calibrated=={False} else "mixed units"
        labels=dict(LABELS,feret_diameter_max=f"Max Feret diameter ({units})")
        if units!="mixed units":
            labels.update(volume_calibrated=f"Volume ({units}³) / area ({units}²)",
                          surface_area=f"Surface ({units}²) / perimeter ({units})")
        for group,title in TITLES.items():
            check=W.QCheckBox(title)
            check.setChecked(any(k in keys for k in GROUPS[group]))
            self.groups[group]=check
            layout.addWidget(check)
            check.toggled.connect(self.validate)
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        body=W.QWidget()
        grid=W.QGridLayout(body)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(0,2)
        grid.setColumnStretch(1,1)
        grid.setColumnStretch(2,1)
        header=W.QGridLayout()
        header.setContentsMargins(9,0,9+scroll.verticalScrollBar().sizeHint().width(),0)
        for col,title in enumerate(("Measurement","Minimum","Maximum")):
            header.setColumnStretch(col,2 if col==0 else 1)
            header.addWidget(W.QLabel(title),0,col)
        layout.addLayout(header)
        line=0
        for group,columns in GROUPS.items():
            title=W.QLabel("<b>"+TITLES[group].split(" (")[0]+"</b>")
            grid.addWidget(title,line,0,1,3)
            line+=1
            if group=="morphology":
                columns=(*columns,*STANDARD_LIMITS)
            for key in columns:
                label=W.QLabel(labels.get(key,key.replace("_"," ").capitalize().replace(" xy"," (XY)")))
                fields=[W.QLineEdit("" if v is None else str(v)) for v in settings.get("limits",{}).get(key,(None,None))]
                self.bounds[key]=(group,label,*fields)
                for col,widget in enumerate([label,*fields]):
                    grid.addWidget(widget,line,col)
                    widget.setToolTip(key)
                line+=1
                for field in fields:
                    field.setPlaceholderText("No limit")
                    field.textChanged.connect(self.validate)
        scroll.setWidget(body)
        layout.addWidget(scroll,1)
        self.message=note("")
        layout.addWidget(self.message)
        self.apply=button("Use Settings",self.accept,True)
        layout.addWidget(row(button("Cancel",self.reject),self.apply))
        self.validate()

    def validate(self,*_):
        limits={}
        error=""
        for key,(group,label,low,high) in self.bounds.items():
            enabled=self.groups[group].isChecked()
            for widget in (label,low,high):
                widget.setEnabled(enabled)
            if not enabled:
                continue
            try:
                a,b=[float(w.text()) if w.text().strip() else None for w in (low,high)]
                if any(x is not None and not math.isfinite(x) for x in (a,b)) or (a is not None and b is not None and a>b):
                    raise ValueError
                if a is not None or b is not None:
                    limits[key]=[a,b]
            except ValueError:
                error=error or f"Check the range for {label.text()}."
        if self.mixed_units and set(limits).intersection({"feret_diameter_max","volume_calibrated","surface_area"}):
            error="Calibrate all fields before using a shared distance, size or surface limit."
        if self.mixed_dimensions and set(limits).intersection({"volume_calibrated","surface_area"}):
            error="Apply size and surface limits to planes and stacks separately."
        self.message.setText(error or "Leave ranges blank to keep all objects. A missing value fails an active range.")
        self.apply.setEnabled(not error)
        self.settings=dict(features=[k for k,c in self.groups.items() if c.isChecked()],limits=limits)
