"""FLASH stage selections. Recipes contain no executable code or image data."""
import json
import os
from pathlib import Path
import shutil

STAGES={
    "CreateBin":"Set Up Configuration", "DrawROIs":"Draw ROIs",
    "Deconvolution":"Deconvolution", "Spectral":"Spectral Decontamination",
    "SplitMerge":"Make Presentation Images",
    "ThreeDObject":"3D Object Analysis", "Intensity":"Fluorescence Intensity Analysis",
    "ObjectProfiles":"Object Intensity Profiling", "Spatial":"Spatial Analysis",
    "LineDistance":"Line Distance Analysis", "Aggregation":"Combine results per condition / animal",
    "Statistics":"Statistical Analysis", "Excel":"Excel Summary Export",
    "RepresentativeFigure":"FigurePanelBuilder",
}
ANALYSES=("ThreeDObject","Intensity","ObjectProfiles","Spatial","LineDistance")
BUILTINS={
    "Standard 3D + Intensity":("DrawROIs","SplitMerge","ThreeDObject","Intensity","Aggregation","Excel"),
    "Quick cell count":("DrawROIs","ThreeDObject","Aggregation"),
    "Full pipeline":("CreateBin","DrawROIs","SplitMerge","Intensity","ThreeDObject","Spatial","LineDistance","Aggregation","Statistics","Excel"),
    "Presentation":("SplitMerge","RepresentativeFigure"),
    "Fast Presentable Results":("SplitMerge","RepresentativeFigure","Intensity","Aggregation","Statistics","Excel")
}


def normalize(keys):
    if not isinstance(keys,(list,tuple,set)) or not keys or not all(isinstance(k,str) for k in keys):
        raise ValueError("Choose at least one stage.")
    unknown=set(keys)-STAGES.keys()
    if unknown:
        raise ValueError("Unsupported recipe stages: "+", ".join(sorted(unknown)))
    selected=set(keys)
    if selected.intersection(ANALYSES[2:]):
        selected.add("ThreeDObject")
    return tuple(k for k in STAGES if k in selected)


def load_recipe(path):
    doc=json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(doc,dict):
        raise ValueError("Open a FLASH recipe containing a list of analyses.")
    return normalize(doc.get("analyses"))


def save_recipe(path,keys):
    path=Path(path)
    stages=normalize(keys)
    doc={"name":path.stem,"description":"Analysis selection saved in PyFLASH",
         "analyses":stages,"modulePresets":{}}
    with path.open("x",encoding="utf8") as out:
        json.dump(doc,out,ensure_ascii=False,indent=2)



def check_destination(folder):
    """Check the selected export parent without touching existing files."""
    import tempfile
    root=Path(folder)
    if not root.is_dir() or not os.access(root,os.W_OK):
        raise OSError("Choose an existing writable output folder.")
    if not shutil.disk_usage(root).free:
        raise OSError("No free disk space. Choose another output folder.")
    with tempfile.TemporaryFile(dir=root) as probe:
        probe.write(b"1")
        probe.flush()


def check_data(w,keys):
    """Inspect loaded data without editing fields, running models or creating files."""
    rows=[]
    def add(level,topic,detail):
        rows.append((level,topic,detail))
    if not keys:
        add("Fix","Selection","Select a recipe or tick a stage.")
    if not w.fields:
        add("Fix","Images","Load images first.")
        return rows
    fields=w.fields
    if w.drawing:
        add("Fix","Drawing","Finish or cancel the current drawing.")
    channels=list(fields[0].channels)
    keys=set(keys)
    subjects={(f.condition,f.subject) for f in fields}
    if len({f.key for f in fields})!=len(fields):
        add("Fix","Images","Duplicate field identifiers. Check condition, subject, image and region.")
    else:
        add("OK","Images",f"{len(fields)} fields, {len(subjects)} condition and subject pairs.")
    if any(set(f.channels)!=set(channels) for f in fields):
        add("Fix","Channels","Use the same channel names in every field.")
    else:
        add("OK","Channels",", ".join(channels))
    if "Spatial" in keys and w.detection.currentText()==w.signal.currentText():
        add("Fix","Spatial","Choose different detection and measurement channels.")
    missing=sum(not f.spacing_um for f in fields)
    if missing:
        add("Fix" if "Deconvolution" in keys else "Review","Calibration",
            f"{missing} fields lack pixel spacing. Set spacing before restoring or measuring physical distances.")
    else:
        sizes={tuple(f.spacing_um) for f in fields}
        add("OK" if len(sizes)==1 else "Review","Calibration",
            "Spacing in µm, Z Y X or Y X: "+", ".join(" × ".join(f"{n:g}" for n in s) for s in sorted(sizes)[:4]))
    if keys.intersection(ANALYSES):
        whole=sum(f.roi is None for f in fields)
        add("Review" if whole else "OK","Regions",f"{whole} of {len(fields)} fields use the whole image.")
    if "LineDistance" in keys:
        missing=sum(len(w.lines.get(i,[]))<2 for i in range(len(fields)))
        if missing:
            add("Review","Lines",f"Draw or select a reference line for {missing} fields before measurement.")
    if keys.intersection({"Aggregation","Statistics","Excel"}) and not keys.intersection(ANALYSES) and w.run_result is None:
        add("Fix","Results","Select an analysis or open existing measurements first.")
    if "Statistics" in keys and len({f.condition for f in fields})<2:
        add("Review","Statistics","Only one condition is present. Check the group assignments.")
    if w.project_root:
        root=Path(w.project_root)
        if not root.is_dir() or not os.access(root,os.W_OK):
            add("Review","Output","The project folder is missing or read-only. Choose another destination for exports.")
        else:
            try:
                free=shutil.disk_usage(root).free
            except OSError:
                add("Review","Output","Could not check free space. Choose a destination when saving.")
                return rows
            raw=sum(a.nbytes for f in fields for a in f.channels.values())
            add("Review" if free<raw else "OK","Project folder",f"{free/2**30:.2f} GiB free. Loaded channels occupy {raw/2**20:.1f} MiB.")
            if len(str(root))>200 or not str(root).isascii():
                add("Review","Path","Long or non-ASCII paths may cause problems in external tools.")
    else:
        add("Review","Output","No project folder yet. Choose a destination when saving.")
    return rows
