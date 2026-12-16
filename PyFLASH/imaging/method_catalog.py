"""Select colocalization output families independently of their numeric settings."""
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


def choose_methods(parent):
    from qtpy import QtWidgets as W
    from .editor import button,combo,note,row
    dialog=W.QDialog(parent)
    dialog.setWindowTitle("Object Colocalization Suite - methods")
    layout=W.QVBoxLayout(dialog)
    preset=combo(["Custom",*PRESETS])
    layout.addWidget(row(W.QLabel("Preset"),preset))
    grid=W.QGridLayout()
    layout.addLayout(grid)
    boxes={}
    active=set(parent.methods if parent.methods is not None else METHODS)
    if not parent.territory.isChecked():
        active.discard("territory-occupancy")
    if not parent.radii.text().strip():
        active.difference_update(CURVES)
    for i,(name,methods) in enumerate(GROUPS.items()):
        group=W.QGroupBox(name)
        section=W.QVBoxLayout(group)
        for key in methods:
            label="Centroid coincidence (CPC)" if key=="cpc" else key.replace("-"," ").title()
            box=W.QCheckBox(label)
            box.setChecked(key in active)
            box.clicked.connect(lambda *_:preset.setCurrentIndex(0))
            section.addWidget(box)
            boxes[key]=box
        grid.addWidget(group,i//2,i%2)
    def select(name):
        if name in PRESETS:
            for key,box in boxes.items():
                box.setChecked(key in PRESETS[name])
    preset.currentTextChanged.connect(select)
    message=note("Presets select result columns. Supply XY radii for spatial curves. Set permutations separately for the block test.")
    layout.addWidget(message)
    def apply():
        selected=[key for key in METHODS if boxes[key].isChecked()]
        if not selected:
            message.setText("Choose at least one method.")
            return
        parent.methods=selected
        parent.territory.setChecked("territory-occupancy" in selected)
        parent.method_button.setText(f"Methods... ({len(selected)})")
        dialog.accept()
    layout.addWidget(row(button("Cancel",dialog.reject),button("OK",apply,True)))
    dialog.resize(640,555)
    dialog.exec()
