"""Select measurement families and Java diagnostics for each field."""
from ObjectColocalizationSuite import METHODS


GROUPS={
    "Object overlap":("volume-overlap","bounding-box","containment"),
    "Object position":("cpc",),
    "Object shape agreement":("jaccard-dice",),
    "Object proximity":("distance-tolerance",),
    "Intensity correlation":("per-object-intensity",),
    "Whole-image intensity":("whole-image-intensity",),
    "Spatial statistics":("cross-g","cross-k","cross-l","cross-pair-correlation"),
    "Object territories":("territory-occupancy",),
}
PRESETS={
    "Quick look":("cpc","volume-overlap"),
    "Object colocalization":METHODS[:6],
    "Intensity colocalization":METHODS[7:9],
    "Spatial arrangement":(*METHODS[9:],"territory-occupancy"),
    "Discovery - everything":METHODS,
}
CHECKS={
    "Quick look":(False,False,False),
    "Object colocalization":(True,True,True),
    "Intensity colocalization":(True,True,True),
    "Spatial arrangement":(True,True,False),
    "Discovery - everything":(True,True,True),
}
COLUMNS={
    "cpc":"CentroidPartner Coincident",
    "distance-tolerance":"Nearest Distance Near",
    "volume-overlap":"Partner Shared VolumeOverlap OverlapPass",
    "jaccard-dice":"Partner Shared Jaccard JaccardPass Dice",
    "containment":"Partner Shared Containment",
    "bounding-box":"BoxPartner BoxOverlap",
    "territory-occupancy":"TerritorySize TerritoryPartner Targets Expected Occupancy",
    "per-object-intensity":"Pearson ThresholdA ThresholdB CostesFitted PearsonThresholded M1 M2",
}
CURVES=dict(zip(METHODS[9:],("CrossG","CrossK","CrossL","PairCorrelation")))


def outputs(comparison,selected):
    if selected is None:
        return dict(spatial=comparison.objects,pairs=comparison.pairs,curves=comparison.curves,whole=comparison.whole)
    outputs={}
    columns={"Direction","Label"}
    for method in selected:
        columns.update(COLUMNS.get(method,"").split())
    if len(columns)>2:
        outputs["spatial"]=comparison.objects[[c for c in comparison.objects if c in columns]]
    if set(selected)&{"volume-overlap","jaccard-dice","containment"}:
        outputs["pairs"]=comparison.pairs
    if set(selected)&CURVES.keys():
        names=["Direction","Radius"]+[name for key,name in CURVES.items() if key in selected]
        outputs["curves"]=comparison.curves[names]
    if "whole-image-intensity" in selected:
        outputs["whole"]=comparison.whole
    return outputs


def choose_methods(parent,*,standalone=False):
    from qtpy import QtWidgets as W
    from .editor import button,combo,note,row
    dialog=W.QDialog(parent)
    dialog.setWindowTitle("Object Colocalization Suite - methods")
    layout=W.QVBoxLayout(dialog)
    preset=combo(["Custom",*PRESETS])
    layout.addWidget(row(W.QLabel("Preset"),preset))
    scroll=W.QScrollArea()
    scroll.setWidgetResizable(True)
    content=W.QWidget()
    scroll.setWidget(content)
    layout.addWidget(scroll,1)
    grid=W.QGridLayout(content)
    boxes={}
    active=set(parent.methods if parent.methods is not None else METHODS)
    if not standalone and not parent.territory.isChecked():
        active.discard("territory-occupancy")
    if not standalone and not parent.radii.text().strip():
        active.difference_update(CURVES)
    for i,(name,methods) in enumerate(GROUPS.items()):
        group=W.QGroupBox(name)
        section=W.QVBoxLayout(group)
        for key in methods:
            label="Centroid coincidence (CPC)" if key=="cpc" else key.replace("-"," ").title()
            box=W.QCheckBox(label)
            box.setChecked(key in active)
            box.clicked.connect(lambda *_:preset.setCurrentIndex(0))
            def illustrate(checked=False,method=key):
                from .spatial_example import MethodExample
                MethodExample(dialog,method).exec()
            example=button("Try",illustrate)
            example.setAccessibleName("Try "+label)
            example.setToolTip("Move a target and see the measured value change.")
            section.addWidget(row(box,example))
            boxes[key]=box
        grid.addWidget(group,i//2,i%2)
    saved=parent.checks or {}
    chance=W.QCheckBox("Test each method against chance")
    agreement=W.QCheckBox("Compare the methods with each other")
    sweep=W.QCheckBox("Check how much each setting matters")
    controls=(chance,agreement,sweep)
    has_roi=(bool(parent.region.text().strip()) if standalone else
             bool(parent.source.fields) and all(f.roi is not None for f in parent.source.fields))
    native=standalone and not parent.engine.currentIndex()
    chance.setEnabled(has_roi and not native)
    agreement.setEnabled(not native)
    sweep.setEnabled(not native)
    shuffles=W.QSpinBox()
    shuffles.setRange(1,2147483647)
    shuffles.setValue(saved.get("shuffles",1000))
    seed=W.QLineEdit(str(saved.get("seed",20260812)))
    seed.setMaximumWidth(135)
    minimum=note("")
    def update(*_):
        for control in (shuffles,seed):
            control.setEnabled(chance.isChecked())
        minimum.setText("Use the Fiji engine for checks." if native else
                        ("Smallest reportable p = %.5g"%min(1,2/(shuffles.value()+1))) if chance.isChecked()
                        else "" if has_roi else "Draw a region in each field to enable the chance test.")
    for key,control in zip(("chance","agreement","sweep"),controls):
        control.setChecked(bool(saved.get(key)) and control.isEnabled())
        control.clicked.connect(lambda *_:preset.setCurrentIndex(0))
        layout.addWidget(control)
    layout.addWidget(row(W.QLabel("Shuffles"),shuffles,W.QLabel("Seed"),seed))
    layout.addWidget(minimum)
    shuffles.valueChanged.connect(update)
    chance.toggled.connect(update)
    update()
    def select(name):
        if name in PRESETS:
            for key,box in boxes.items():
                box.setChecked(key in PRESETS[name])
            for control,on in zip(controls,CHECKS[name]):
                control.setChecked(on and control.isEnabled())
    preset.currentTextChanged.connect(select)
    message=note("Intensity methods require one raw image per channel." if standalone else
                 "The three checks use the Object Colocalization Suite plugin. XY curves need radii.")
    layout.addWidget(message)
    def apply():
        selected=[key for key in METHODS if boxes[key].isChecked()]
        if not selected:
            message.setText("Choose at least one method.")
            return
        try:
            value=int(seed.text())
            if abs(value)>2**53:
                raise ValueError
        except ValueError:
            message.setText("Use an integer seed between -9007199254740992 and 9007199254740992.")
            return
        if any(box.isChecked() for box in controls):
            from .ocs_bridge import installation
            try:
                installation()
            except RuntimeError as exc:
                message.setText(str(exc))
                return
        parent.checks=dict(chance=chance.isChecked(),agreement=agreement.isChecked(),sweep=sweep.isChecked(),
                           discovery=set(selected)==set(METHODS) and all(box.isChecked() for box in controls),
                           shuffles=shuffles.value(),seed=value)
        parent.methods=selected
        if not standalone:
            parent.territory.setChecked("territory-occupancy" in selected)
        parent.method_button.setText(f"Methods... ({len(selected)})")
        dialog.accept()
    def locate():
        import os
        from .ocs_bridge import installation
        path=W.QFileDialog.getOpenFileName(dialog,"Choose a trusted Object Colocalization Suite plugin",
                                            "","Java plugin (*.jar)")[0]
        if path:
            os.environ["PYFLASH_OCS_JAR"]=path
            try:
                installation()
                message.setText("Using this plugin for the current session.")
            except RuntimeError as exc:
                message.setText(str(exc))
    layout.addWidget(row(button("Locate plugin...",locate),button("Cancel",dialog.reject),button("OK",apply,True)))
    dialog.resize(760,700)
    dialog.exec()
