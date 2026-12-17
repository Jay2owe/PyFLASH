"""Test Counts, the standalone threshold comparison for the current filter chain."""
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from threading import Event

import numpy as np
from scipy import ndimage as ndi
from scipy.special import entr
from qtpy import QtCore as C, QtGui as G, QtWidgets as W

from .editor import button, combo, note, row
from .macro import Macro

MODES = ("Auto grid (recommended)", "Auto threshold shootout",
         "Fixed numeric threshold", "Auto methods + fixed thresholds")
METHODS = ("Default", "Otsu", "Li", "Triangle", "Huang", "Moments", "Yen",
           "MaxEntropy", "IsoData", "Minimum")
COUNTERS = ("2D particles", "3D stack objects")
COLUMNS = ("Variant", "Count mode", "Threshold value", "Count", "Mean size", "Coverage %",
           "Range", "Status", "precision", "recall", "f1", "Separation", "Distinctness",
           "Fragility", "Agreement")
CSV_COLUMNS = COLUMNS[:11]+("separation","distinctness","fragility_score",
                             "fragility_range_min","fragility_range_max","agreement_score")
VALUE = "Threshold value"


def _auto(method, hist):
    """Histogram methods use the same global 256 bins for every slice."""
    from skimage import filters
    if method not in METHODS:
        raise ValueError("Unknown threshold method")
    nz = np.flatnonzero(hist)
    if len(nz) <= 2:
        return max(0, int(nz[-1])-1)
    h = hist.astype(float)
    x = np.arange(256)
    p = h/h.sum()
    total = np.cumsum(p)
    moment = np.cumsum(p*x)
    if method == "IsoData":
        # ImageJ omits the trial bin and truncates both class means.
        for cut in range(nz[nz>0][0]+1,255):
            if not h[:cut].any() or not h[cut+1:].any():
                continue
            lower = int(np.average(x[:cut],weights=h[:cut]))
            upper = int(np.average(x[cut+1:],weights=h[cut+1:]))
            if cut==(lower+upper+1)//2:
                return int(cut)
        raise ValueError("No IsoData threshold found.")
    if method == "Default":
        peak = h.argmax()
        second = np.partition(h, -2)[-2]
        if h[peak] > 2*second:
            h[peak] = int(1.5*second)
        h[0] = h[-1] = 0
        active = np.flatnonzero(h)
        if len(active) < 2:
            return 128
        for t in range(active[0],active[-1]):
            mean = (np.average(x[:t+1],weights=h[:t+1])+np.average(x[t+1:],weights=h[t+1:]))/2
            if t+2 > mean or t+1 >= active[-1]-1:
                return int(mean+.5)
    if method == "Moments":
        m1,m2,m3 = [p @ x.astype(float)**i for i in (1,2,3)]
        c0 = (m1*m3-m2*m2)/(m2-m1*m1)
        c1 = (m1*m2-m3)/(m2-m1*m1)
        z0,z1 = np.sort(np.roots([1,c1,c0]))
        return int(np.searchsorted(total,(z1-m1)/(z1-z0),side="right"))
    if method in ("Huang","MaxEntropy"):
        values = []
        for i in range(nz[0],nz[-1]):
            if method == "MaxEntropy":
                score = -entr(p[:i+1]/total[i]).sum()-entr(p[i+1:]/(1-total[i])).sum()
            else:
                means = np.where(x<=i,moment[i]/total[i],(moment[-1]-moment[i])/(1-total[i]))
                membership = 1/(1+np.abs(x-means)/(nz[-1]-nz[0]))
                score = h @ (entr(membership)+entr(1-membership))
            values.append(score)
        return int(nz[0]+np.argmin(values))
    if method == "Li":
        threshold = moment[-1]
        for _ in range(256):
            split = int(threshold+.5)
            if not 0<total[split]<1:
                break
            low = moment[split]/total[split]
            high = (moment[-1]-moment[split])/(1-total[split])
            value = 0 if low==0 else int(.5+(high-low)/(np.log(high)-np.log(low)))
            if abs(value-threshold)<=.5:
                break
            threshold = value
        return split
    if method == "Triangle":
        # The triangle algorithm uses the histogram extrema and its peak.
        peak = h.argmax()
        left, right = max(0,nz[0]-1), min(255,nz[-1]+1)
        flip = right-peak > peak-left
        if flip:
            h, left, peak = h[::-1], 255-right, 255-peak
        indices = np.arange(left,peak+1)
        best = left+np.argmax(h[peak]*(indices-left)-(peak-left)*h[indices])-1
        return int(255-best if flip else best)
    return int(getattr(filters,"threshold_"+method.lower())(hist=(hist,x)))


def _histogram(data):
    low, high = float(data.min()),float(data.max())
    scaled = (data.astype(float)-low)*255/(high-low if high>low else 1)
    return np.bincount(scaled.clip(0,255).astype(np.uint8).ravel(),minlength=256),low,high


def _quality(hist, split):
    lo,hi = hist[:split],hist[split:]
    if not lo.any() or not hi.any():
        return 0.,0.
    x = np.arange(256)
    mean = np.average(x,weights=hist)
    total = hist @ (x-mean)**2
    between = sum(w.sum()*(np.average(vals,weights=w)-mean)**2
                  for w,vals in ((lo,x[:split]),(hi,x[split:])))
    peak = min(lo.max(),hi.max())
    valley = max(0,1-hist[split-1:split+2].mean()/peak)
    entropy = sum(entr(h/h.sum()).sum() for h in (lo,hi))
    return float(between/total*valley),float(1-entropy/(2*np.log(256)))


def _label(mask, settings):
    structure = np.ones((3,)*mask.ndim,bool)
    if mask.ndim==3 and settings["counting"]==COUNTERS[0]:
        structure[0] = structure[-1] = False
    labels,n = ndi.label(mask,structure)
    sizes = np.bincount(labels.ravel(),minlength=n+1)
    keep = (sizes>=settings["min_size"]) & (sizes<=settings["max_size"])
    keep[0] = False
    return labels,keep,sizes[keep]


def _scores(labels,keep,reference,*,overlay=False):
    if isinstance(reference,list):
        hits = {labels[point] for point in reference if keep[labels[point]]}
        matched,actual = len(hits),len(reference)
        if overlay:
            missed = np.zeros_like(labels,bool)
            for point in reference:
                if not keep[labels[point]]:
                    missed[point] = True
            return np.isin(labels,list(hits)),missed
    else:
        if reference.shape!=labels.shape:
            raise ValueError("The reference must match the macro output dimensions.")
        _,ref = np.unique(reference[reference>0],return_inverse=True)
        truth = np.zeros_like(labels)
        truth[reference>0] = ref.ravel()+1
        actual = int(truth.max())
        detected = keep[labels]
        both = detected & (truth>0)
        keys,shared = np.unique(labels[both].astype(np.int64)*(actual+1)+truth[both],return_counts=True)
        d,t = np.divmod(keys,actual+1)
        union = np.bincount(labels.ravel())[d]+np.bincount(truth.ravel())[t]-shared
        used_labels,used_truth = set(),set()
        for score,a,b in sorted(zip(shared/union,d,t),reverse=True):
            if score>=.5 and a not in used_labels and b not in used_truth:
                used_labels.add(a)
                used_truth.add(b)
        matched = len(used_labels)
        if overlay:
            return np.isin(labels,list(used_labels)),(truth>0)&~np.isin(truth,list(used_truth))
    p,r = matched/max(1,int(keep.sum())),matched/max(1,actual)
    return {"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0.}


def _plateau(counts):
    """Choose the lower midpoint of the longest stable run, then the least spread."""
    if not counts or max(counts)<=0:
        return None
    breaks = np.flatnonzero(np.abs(np.diff(counts))>max(.5,.03*max(counts)))+1
    runs = np.split(np.arange(len(counts)),breaks)
    best = max(runs,key=lambda run:(len(run),-np.ptp(np.asarray(counts)[run])))
    return int(best[(len(best)-1)//2]) if len(best)>=3 else None


def mask_for(data,result):
    return data<=result[VALUE] if result.get("dark") else data>=result[VALUE]


def shootout(data, settings, reference=None, cancel=None):
    hist,lo,hi = _histogram(data)
    span = hi-lo
    mode = settings["mode"]
    candidates = []
    if mode==MODES[0]:
        for v in np.linspace(lo,hi,settings["steps"] if span else 1):
            candidates.append((f"Grid {v:.6g}",float(v),False,""))
    if mode in (MODES[1],MODES[3]):
        for method in settings["auto"]:
            try:
                cut = np.clip(_auto(method,hist)+int(settings["bright"]),0,255)
                candidates.append((method,float(lo+span*cut/255),not settings["bright"],""))
            except (ValueError,RuntimeError,IndexError) as exc:
                candidates.append((method,None,False,str(exc)))
    if mode in (MODES[2],MODES[3]):
        candidates.extend((f"Fixed {v:g}",v,False,"") for v in settings["fixed"])
    rows = []
    votes = np.zeros(data.shape,dtype=np.uint16) if 3<=len(candidates)<=65535 else None
    for variant,threshold,dark,problem in candidates:
        if cancel and cancel.is_set():
            raise InterruptedError("Batch cancelled.")
        result = {"Variant":variant,"Count mode":settings["counting"],VALUE:threshold,
                  "Range":f"{lo:g} to {hi:g}","Status":problem or "OK","dark":dark}
        rows.append(result)
        if threshold is None:
            continue
        mask = mask_for(data,result)
        labels,keep,sizes = _label(mask,settings)
        if votes is not None:
            votes += mask
        if reference is not None:
            result.update(_scores(labels,keep,reference))
        split = int(np.clip((threshold-lo)*255/span,0,256)) if span else 0
        sep,distinct = _quality(hist,split)
        result.update({"Count":len(sizes),"Mean size":float(sizes.mean()) if sizes.size else 0.,
                       "Coverage %":float(100*sizes.sum()/data.size),
                       "Separation":sep,"Distinctness":distinct})
    good = [r for r in rows if "Count" in r]
    counts = [r["Count"] for r in good]
    consensus = votes>=((len(good)+1)//2) if votes is not None and len(good)>=3 else None
    for i,r in enumerate(good):
        if cancel and cancel.is_set():
            raise InterruptedError("Batch cancelled.")
        if consensus is not None:
            mask = mask_for(data,r)
            others = (votes-mask)>=len(good)//2
            r["Agreement"] = float(np.count_nonzero(mask & others)/max(1,np.count_nonzero(mask | others)))
        if settings["fragility"]:
            if mode==MODES[0]:
                samples = counts[max(0,i-2):i+3]
            else:
                samples = [r["Count"]]
                for offset in (-.1,-.05,.05,.1):
                    test = {**r,VALUE:float(np.clip(r[VALUE]+offset*span,lo,hi))}
                    samples.append(len(_label(mask_for(data,test),settings)[2]))
                shifted = np.zeros_like(data)
                shifted[...,1:] = data[...,:-1]
                for altered in (shifted,data*1.01):
                    samples.append(len(_label(mask_for(altered,r),settings)[2]))
            r.update(Fragility=min(1.,(max(samples)-min(samples))/max(1,r["Count"])),
                     fragility_range_min=min(samples),fragility_range_max=max(samples))
    if reference is not None and good:
        winner = max(good,key=lambda r:(r["f1"],r["recall"],r["precision"]))
        winner["Status"] = "Recommended by reference"
    elif mode==MODES[0]:
        best = _plateau(counts)
        if best is not None:
            good[best]["Status"] = "Recommended plateau"
    return rows,consensus


def _format(value):
    if value is None:
        return ""
    return f"{value:.6g}" if isinstance(value,float) else str(value)


def _csv_rows(rows):
    for r in rows:
        yield [r.get(key,r.get({"fragility_score":"Fragility","agreement_score":"Agreement"}.get(key,key.title()),""))
               for key in CSV_COLUMNS]


_JAVA_MODES = ("AUTO_GRID","AUTO_METHODS","FIXED_VALUES","AUTO_AND_FIXED")
_JAVA_COUNTERS = ("PARTICLES_2D","OBJECTS_3D")
_RESULT_FIELDS = {"thresholdValue":VALUE,"count":"Count","meanSize":"Mean size","precision":"precision",
                  "recall":"recall","f1":"f1","separation":"Separation","distinctness":"Distinctness",
                  "fragility":"Fragility","agreement":"Agreement","fragilityRangeMin":"fragility_range_min",
                  "fragilityRangeMax":"fragility_range_max"}


def _manifest(owner):
    """Java TestCountsManifest v1 plus the recipe needed by the native editor."""
    from . import __version__
    if owner.data is None:
        payload=owner.saved_payload.copy()
        if payload.get("schemaVersion")==1:
            selected=owner.selected()
            for index,row in enumerate(owner.results):
                if row is selected and "Count" in row:
                    payload["chosenVariant"]=payload["results"][index]
                    break
        return payload
    cfg = owner.settings
    counting = _JAVA_COUNTERS[COUNTERS.index(cfg["counting"])]
    settings = dict(countingMode=counting,thresholdMode=_JAVA_MODES[MODES.index(cfg["mode"])],
                    autoMethods=cfg["auto"],fixedThresholds=cfg["fixed"],gridSteps=cfg["steps"],
                    minSize=cfg["min_size"],maxSize="Infinity" if math.isinf(cfg["max_size"]) else cfg["max_size"],
                    darkBackground=cfg["bright"],channelsToSweep=[owner.run_channel],
                    runFragilityChecks=cfg["fragility"])
    recipe = owner.recipe.to_dict(resolved=True)
    digest = sha256(json.dumps(recipe,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    payload = dict(schemaVersion=1,pluginVersion=f"MacroBuilder Python {__version__}",fijiVersion="native",
                   timestamp=datetime.now(timezone.utc).isoformat(),imageSource="in-memory:"+owner.run_name,
                   macroSource={"sha256":digest},settings=settings,results=[],pythonRecipe=recipe)
    if owner.reference is not None:
        title=owner.ref_name.text()
        kind={"ROI Manager":"ROI_MANAGER"}.get(title)
        suffix=Path(title).suffix.lower()
        kind=kind or {".xml":"CELL_COUNTER_XML",".zip":"ROI_SET",".roi":"ROI_SET",
                      ".csv":"CSV_POINTS",".txt":"CSV_POINTS"}.get(suffix,"LABEL_IMAGE")
        ref=owner.reference
        count=len(ref) if isinstance(ref,list) else len(np.unique(ref[ref>0]))
        settings.update(groundTruthSourceFormat=kind,groundTruthSourceName=title,groundTruthObjectCount=count)
        payload["groundTruth"]=owner.reference_source or "in-memory:"+title
    selected = owner.selected()
    if not selected or "Count" not in selected:
        selected = owner.winner()
    _,lo,hi=owner.chart.hist
    for row in owner.results:
        name=row["Variant"]
        source=("CLICK_FIT" if "points" in row else "GRID" if name.startswith("Grid ") else
                "FIXED" if name.startswith(("Pinned ","Fixed ")) else "AUTO")
        raw=dict(variant=name,source=source,countingMode=counting,thresholdLabel=_format(row.get(VALUE)),
                 imageMinimum=lo,imageMaximum=hi,status="SUCCESS" if "Count" in row else "FAILED")
        raw.update({key:row[key2] for key,key2 in _RESULT_FIELDS.items() if row.get(key2) is not None})
        if "Count" in row:
            raw["coverage"]=row["Coverage %"]/100
        else:
            raw["error"]=row["Status"]
        if row["Status"].startswith("Recommended"):
            raw.update(recommended=True,recommendationReason=row["Status"].removeprefix("Recommended "))
        if source=="CLICK_FIT":
            settings["clickPoints"]=row["points"]
            payload["clickFit"]=dict(points=row["points"],thresholdValue=row[VALUE],variant=name)
        payload["results"].append(raw)
        if row is selected:
            payload["chosenVariant"]=raw
    return payload


def saved_results(payload,counting):
    """Restore table values without applying saved measurements to new pixels."""
    rows=payload.get("results",[])
    if not isinstance(rows,list) or any(not isinstance(row,dict) for row in rows):
        raise ValueError("Expected a list of saved comparison rows.")
    if payload.get("schemaVersion")!=1:
        if any(not isinstance(row.get("Status"),str) for row in rows):
            raise ValueError("Invalid comparison row.")
        return rows
    restored=[]
    for raw in rows:
        status=raw.get("error") or raw.get("status") or "OK"
        if raw.get("recommended"):
            status="Recommended "+(raw.get("recommendationReason") or "in saved comparison")
        dark=raw.get("source")=="AUTO" and not payload["settings"]["darkBackground"]
        result={"Variant":raw.get("variant") or raw.get("thresholdLabel",""),"dark":dark,
                "Count mode":counting,"Status":str(status)}
        for src,dst in _RESULT_FIELDS.items():
            if raw.get(src) is not None:
                result[dst]=int(raw[src]) if src=="count" else float(raw[src])
        if raw.get("coverage") is not None:
            result["Coverage %"]=100*float(raw["coverage"])
        if raw.get("imageMinimum") is not None and raw.get("imageMaximum") is not None:
            result["Range"]=f"{float(raw['imageMinimum']):g} to {float(raw['imageMaximum']):g}"
        restored.append(result)
    return restored


def live_manager():
    """Only query an already running, in-process ImageJ."""
    import sys
    bridge=sys.modules.get("jpype")
    if bridge is None or not bridge.isJVMStarted():
        return None
    try:
        if bridge.JClass("ij.IJ").getInstance() is not None:
            return bridge.JClass("ij.plugin.frame.RoiManager").getInstance2()
    except Exception:
        # A host may use Java without the ImageJ classes on its class path.
        return None


def manager_regions(manager,shape):
    import jpype
    from roifile import ImagejRoi
    encoder=jpype.JClass("ij.io.RoiEncoder")
    entries=[ImagejRoi.frombytes(bytes(encoder.saveAsByteArray(roi)))
             for roi in manager.getRoisAsArray()]
    return region_labels(entries,shape)


def region_labels(entries,shape):
    from roifile import ROI_TYPE
    from skimage.draw import polygon,ellipse
    points=[]
    labels = np.zeros(shape,np.int32)
    for number,region in enumerate(entries if isinstance(entries,list) else [entries],1):
        z = max(0,(region.z_position or region.position)-1)
        if z>=(shape[0] if len(shape)>2 else 1):
            raise ValueError("A reference region is outside the image stack.")
        plane = labels[z] if labels.ndim==3 else labels
        if region.roitype==ROI_TYPE.POINT:
            for x,y in region.coordinates():
                point = (round(y),round(x)) if labels.ndim==2 else (z,round(y),round(x))
                if any(i<0 or i>=n for i,n in zip(point,shape)):
                    raise ValueError("A reference point is outside the image.")
                points.append(point)
            continue
        if region.roitype==ROI_TYPE.RECT:
            area = (slice(max(0,region.top),region.bottom),slice(max(0,region.left),region.right))
        elif region.roitype==ROI_TYPE.OVAL:
            area = ellipse((region.top+region.bottom-1)/2,(region.left+region.right-1)/2,
                           (region.bottom-region.top)/2,(region.right-region.left)/2,shape=plane.shape)
        elif region.roitype in (ROI_TYPE.POLYGON,ROI_TYPE.TRACED,ROI_TYPE.FREEHAND):
            x,y = region.coordinates().T
            area = polygon(y-.5,x-.5,shape=plane.shape)
        else:
            raise ValueError("Use point, rectangle, oval or polygon references.")
        if np.any(plane[area]):
            raise ValueError("Use nonoverlapping reference objects.")
        plane[area] = number
    if points and labels.any():
        raise ValueError("Choose either point or area references.")
    if not points and not labels.any():
        raise ValueError("No reference objects overlap this image.")
    return points or labels


def _load_reference(path,shape):
    import tifffile
    if path.suffix.lower() in (".tif",".tiff"):
        labels = tifffile.imread(path)
        if labels.shape!=shape or not np.isfinite(labels).all() or np.any(labels<0) or np.any(labels%1):
            raise ValueError("Choose a matching TIFF with nonnegative integer object labels.")
        return labels
    points = []
    if path.suffix.lower()==".xml":
        from xml.etree import ElementTree as xml
        root = xml.parse(path)
        for entry in root.iter("Marker"):
            coords = {n.tag.removeprefix("Marker").lower():float(n.text) for n in entry
                      if n.tag.removeprefix("Marker").lower() in ("x","y","z")}
            x,y = (math.floor(coords[k]+.5) for k in ("x","y"))
            z = max(0,math.floor(coords.get("z",1)+.5)-1)
            if len(shape)==2 and z:
                raise ValueError("A marker refers to a missing slice.")
            point = (y,x) if len(shape)==2 else (z,y,x)
            if any(i<0 or i>=n for i,n in zip(point,shape)):
                raise ValueError("A marker is outside the image.")
            points.append(point)
        if not points:
            raise ValueError("The XML contains no Cell Counter markers.")
        return points
    if path.suffix.lower() in (".zip",".roi"):
        from roifile import roiread
        return region_labels(roiread(path),shape)
    with path.open(encoding="utf-8-sig") as stream:
        for line in csv.reader(stream):
            if not line:
                continue
            if line[0].strip().lower()=="x":
                continue
            x,y = (int(float(v)+.5) for v in line[:2])
            point = (y,x) if len(shape)==2 else (0,y,x)
            if any(i<0 or i>=n for i,n in zip(point,shape)):
                raise ValueError("A coordinate is outside the image.")
            points.append(point)
    if not points:
        raise ValueError("No x,y coordinates found.")
    return points


class _Scores(W.QStyledItemDelegate):
    def paint(self,painter,option,index):
        key = index.model().headerData(index.column(),C.Qt.Horizontal)
        value = index.data(C.Qt.DisplayRole)
        if key=="Fragility" and isinstance(value,(float,int)):
            painter.save()
            area = option.rect.adjusted(3,4,-3,-4)
            painter.fillRect(area,G.QColor("#e3e8eb"))
            area.setWidth(round(area.width()*value))
            painter.fillRect(area,G.QColor("#e9b47a" if value>.35 else "#95d3a5"))
            painter.setPen(G.QColor("#1c3040"))
            painter.drawText(option.rect,C.Qt.AlignCenter,f"{value:.2f}")
            painter.restore()
        else:
            super().paint(painter,option,index)


class _Chart(W.QWidget):
    """Global histogram with a marker for the selected count."""
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(60)
        self.setMaximumHeight(115)
        self.hist = None
        self.rows = []
        self.selected = None

    def paintEvent(self,event):
        painter = G.QPainter(self)
        painter.fillRect(self.rect(),G.QColor("white"))
        painter.setPen(G.QColor("#384953"))
        if self.hist is None:
            painter.drawText(self.rect(),C.Qt.AlignCenter,"Run to compare counts across thresholds.")
            return
        hist,low,high = self.hist
        chart = self.width()//2
        span = high-low or 1
        height = self.height()-26
        painter.drawText(8,15,"Macro output histogram")
        painter.drawText(chart+10,15,"Count by threshold")
        painter.setPen(G.QColor("#547e98"))
        for i,amount in enumerate(np.log1p(hist)/np.log1p(hist.max())):
            x = 8+int((chart-20)*i/255)
            painter.drawLine(x,height+20,x,height+20-int(height*amount))
        points = sorted((r[VALUE],r["Count"]) for r in self.rows if "Count" in r)
        peak = max([c for v,c in points]+[1])
        painter.setPen(G.QPen(G.QColor("#286589"),2))
        prev = None
        for value,count in points:
            x = chart+10+int((chart-25)*np.clip((value-low)/span,0,1))
            y = height+20-int(height*count/peak)
            if prev is not None:
                painter.drawLine(prev,C.QPoint(x,y))
            painter.drawEllipse(C.QPoint(x,y),2,2)
            prev = C.QPoint(x,y)
        if self.selected is not None:
            frac = np.clip((self.selected-low)/span,0,1)
            painter.setPen(G.QPen(G.QColor("#d17702"),2))
            for x in (8+int((chart-20)*frac),chart+10+int((chart-25)*frac)):
                painter.drawLine(x,18,x,height+21)


class _Plane(W.QLabel):
    clicked = C.Signal(int,int)

    def mousePressEvent(self,event):
        if self.pixmap() is None:
            return
        p = event.pos()
        x,y = self.pixmap().width(),self.pixmap().height()
        px,py = p.x()-(self.width()-x)//2,p.y()-(self.height()-y)//2
        if 0<=px<x and 0<=py<y:
            self.clicked.emit(px,py)


class _Mask(W.QDialog):
    def __init__(self,owner,kind,batch=None):
        super().__init__(owner)
        self.setWindowTitle(kind)
        self.resize(740,560)
        self.owner = owner
        self.kind = kind
        self.data = owner.data
        self.settings = owner.settings
        self.reference = owner.reference
        self.selected = owner.selected() or {}
        self.consensus = owner.consensus
        if batch is not None:
            self.data,self.settings,self.selected=batch
            self.reference=self.consensus=None
        self.clicks = []
        layout = W.QVBoxLayout(self)
        self.plane = _Plane()
        self.plane.setAlignment(C.Qt.AlignCenter)
        self.plane.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        self.plane.setStyleSheet("background:#14191c;")
        layout.addWidget(self.plane,1)
        self.slice = W.QSlider(C.Qt.Horizontal)
        depth = len(self.data) if self.data.ndim==3 else 1
        self.slice.setRange(1,depth)
        self.slice.setValue((depth+1)//2)
        self.position = W.QLabel()
        layout.addWidget(row(self.position,self.slice))
        self.status = note("")
        layout.addWidget(self.status)
        self.slice.valueChanged.connect(self.draw)
        if kind=="Scrub":
            self.low,self.high = float(self.data.min()),float(self.data.max())
            self.value = W.QDoubleSpinBox()
            self.value.setDecimals(6)
            self.value.setRange(self.low,self.high)
            self.value.setValue(self.selected.get(VALUE) or self.low)
            self.slider = W.QSlider(C.Qt.Horizontal)
            self.slider.setRange(0,1000)
            self.value.valueChanged.connect(self.sync)
            self.slider.valueChanged.connect(lambda n:self.value.setValue(self.low+(self.high-self.low)*n/1000))
            layout.addWidget(row(W.QLabel("Threshold"),self.slider,self.value,button("Pin threshold",self.pin,True)))
            self.sync()
        if kind=="Click good objects":
            self.plane.clicked.connect(self.add_point)
            layout.addWidget(row(button("Undo point",self.undo),button("Fit threshold",self.fit,True)))
        layout.addWidget(button("Close",self.close))
        self.draw()

    def sync(self,*_):
        with C.QSignalBlocker(self.slider):
            self.slider.setValue(round((self.value.value()-self.low)*1000/(self.high-self.low or 1)))
        self.draw()

    def pin(self):
        self.owner.pin(self.value.value(),"Pinned")
        self.accept()

    def add_point(self,x,y):
        h,w = self.data.shape[-2:]
        p = (y*h//self.plane.pixmap().height(),x*w//self.plane.pixmap().width())
        if self.data.ndim==3:
            p = (self.slice.value()-1,)+p
        if p not in self.clicks:
            self.clicks.append(p)
        self.draw()

    def undo(self):
        if self.clicks:
            self.clicks.pop()
            self.draw()

    def fit(self):
        if not self.clicks:
            self.status.setText("Click inside at least one good object first.")
            return
        candidates = []
        for threshold in np.linspace(self.data.min(),self.data.max(),30):
            mask = self.data>=threshold
            caught = sum(int(mask[point]) for point in self.clicks)
            candidates.append((caught,len(_label(mask,self.settings)[2]),float(threshold)))
        median = np.median([n for _,n,_ in candidates])
        stable = [p for p in candidates if abs(p[1]-median)<=.25*median]
        best = max(stable or candidates,key=lambda p:(p[0],-abs(p[1]-median)))
        self.owner.pin(best[2],"Click-fit")
        self.owner.results[-1]["points"]=[[p[-1],p[-2],p[0]+1 if len(p)==3 else 1] for p in self.clicks]
        self.accept()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.draw()

    def draw(self,*_):
        z = self.slice.value()-1
        self.position.setText(f"Z {z+1} / {self.slice.maximum()}")
        if self.kind=="Scrub":
            mask = self.data>=self.value.value()
        elif self.kind=="Test Counts Consensus":
            mask = self.consensus
        elif self.kind=="Click good objects":
            mask = None
        else:
            mask = mask_for(self.data,self.selected)
        image = self.data[z] if self.data.ndim==3 else self.data
        image = image.astype(float)
        gray = np.uint8((image-image.min())*215/(np.ptp(image) or 1))
        rgb = np.repeat(gray[:,:,None],3,axis=2)
        if mask is None:
            self.status.setText(f"{len(self.clicks)} points. Click inside objects on any slice.")
            for point in self.clicks:
                if len(point)==2 or point[0]==z:
                    y,x = point[-2:]
                    rgb[max(0,y-1):y+2,max(0,x-1):x+2] = (255,182,32)
        else:
            labels,keep,sizes = _label(mask,self.settings)
            valid = keep[labels]
            show = valid[z] if valid.ndim==3 else valid
            accessible = self.owner.accessible.isChecked()
            rgb[show] = (0,175,230) if accessible else (62,224,136)
            caption = f"{len(sizes)} objects across all slices after size filtering."
            if self.reference is not None:
                matches,missed = _scores(labels,keep,self.reference,overlay=True)
                if matches.ndim==3:
                    matches,missed = matches[z],missed[z]
                rgb[show & ~matches] = (230,159,0) if accessible else (255,82,68)
                rgb[missed] = (204,121,167) if accessible else (90,148,255)
                caption += (" Blue matched, orange extra, purple missed." if accessible
                            else " Green matched, red extra, blue missed.")
            self.status.setText(caption)
        h,w = image.shape
        q = G.QImage(rgb.data,w,h,w*3,G.QImage.Format_RGB888)
        self.plane.setPixmap(G.QPixmap.fromImage(q).scaled(self.plane.size(),C.Qt.KeepAspectRatio))


_BATCH_FIELDS = ("file title width height channels slices frames counting_mode variant "
                 "threshold_value count mean_size coverage range_min range_max status error "
                 "series_index channel_index precision recall f1 agreement_score fragility_score dark_objects").split()
_BITMAPS = (".png",".jpg",".jpeg",".bmp",".gif")


def _batch_record(name,r,settings):
    success="Count" in r
    record={key:r.get(key,"") for key in _BATCH_FIELDS}
    record.update(file=name,title=Path(name).name,counting_mode=_JAVA_COUNTERS[COUNTERS.index(settings["counting"])],
                  variant=r.get("Variant",""),threshold_value=r.get(VALUE),count=r.get("Count"),
                  mean_size=r.get("Mean size"),coverage=r["Coverage %"]/100 if success else "",
                  status="SUCCESS" if success else "FAILED",error="" if success else r["Status"],
                  agreement_score=r.get("Agreement"),fragility_score=r.get("Fragility"),dark_objects=r.get("dark"))
    return record


def _channels_in_file(path):
    import tifffile
    from .containers import read_container
    ext=Path(path).suffix.lower()
    if ext in _BITMAPS:
        return 1
    if ext in (".tif",".tiff"):
        with tifffile.TiffFile(path) as tif:
            return max(dict(zip(s.axes,s.shape)).get("C",1) for s in tif.series)
    return max(shape[2] for shape in read_container(path))


def batch_stacks(path):
    """Yield series, channel stacks and frame count in ImageJ stack order.

    The Java ObjectCounter operates on stack indices, with depth varying
    faster than time. Preserve both original dimensions in the batch CSV.
    """
    import tifffile
    from .containers import read_container
    if Path(path).suffix.lower() in _BITMAPS:
        from PIL import Image
        with Image.open(path) as image:
            if getattr(image,"n_frames",1)>1 or image.mode not in ("L","I","I;16","1","F"):
                raise ValueError("Select a single grayscale image.")
            yield "",np.asarray(image)[None,...],1
        return
    if Path(path).suffix.lower() not in (".tif",".tiff"):
        for index,shape in enumerate(read_container(path)):
            frames=shape[0]
            first=read_container(path,index)
            if frames==1:
                yield index,first,frames
                continue
            c,z,h,w=first.shape
            stack=np.empty((c,z*frames,h,w),dtype=first.dtype)
            stack[:,:z]=first
            for frame in range(1,frames):
                stack[:,frame*z:(frame+1)*z]=read_container(path,index,frame)
            yield index,stack,frames
        return
    with tifffile.TiffFile(path) as tif:
        for index,series in enumerate(tif.series):
            axes=series.axes
            if axes in ("QYX","IYX"):
                axes="ZYX"
            if not axes.endswith("YX") or not set(axes[:-2])<=set("TCZ") or len(set(axes))!=len(axes):
                raise ValueError(f"Expected grayscale channels, found {axes}.")
            shape=dict(zip(axes,series.shape))
            frames=shape.get("T",1)
            order=[axes.index(axis) for axis in "CTZYX" if axis in axes]
            pixels=series.asarray().transpose(order)
            size=(shape.get("C",1),frames*shape.get("Z",1),shape["Y"],shape["X"])
            pixels=pixels.reshape(size) if "Z" in axes or "T" in axes else pixels.reshape(size[0],*size[-2:])
            container=len(tif.series)>1 or str(path).lower().endswith((".ome.tiff",".ome.tif"))
            yield index if container else "",pixels,frames


class _Batch(C.QThread):
    progress = C.Signal(int,str)

    def __init__(self,parent,files,recipe,settings,channels):
        super().__init__(parent)
        self.files = files
        self.channels = channels
        self.recipe = recipe
        self.settings = settings
        self.cancel = Event()
        self.results = []

    def run(self):
        from . import read_image
        for i,path in enumerate(self.files):
            if self.cancel.is_set():
                return
            try:
                for series,pixels,frames in batch_stacks(path):
                    metadata=dict(series_index=series,width=pixels.shape[-1],height=pixels.shape[-2],
                                  channels=len(pixels),slices=pixels.shape[1]//frames if pixels.ndim==4 else 1,frames=frames)
                    missing=False
                    source={f"C{j}":read_image(a) for j,a in enumerate(pixels,1)}
                    for channel in self.channels:
                        if self.cancel.is_set():
                            return
                        try:
                            key=f"C{channel}"
                            if key not in source:
                                if missing:
                                    continue
                                missing=True
                                raise ValueError(f"Missing channel {key}. Image contains {len(source)} channel(s).")
                            data=self.recipe.run(source[key],channels=source)
                            rows,_=shootout(data,self.settings,cancel=self.cancel)
                            for result in rows:
                                result.update(range_min=float(data.min()),range_max=float(data.max()))
                        except InterruptedError:
                            return
                        except Exception as exc:
                            rows=[{"Variant":"Failed","Status":str(exc)}]
                        for result in rows:
                            result.update(metadata,channel_index=channel)
                            self.results.append((str(path),result))
            except InterruptedError:
                return
            except Exception as exc:
                self.results.append((str(path),{"Variant":"Failed","Status":str(exc),"channel_index":self.channels[0]}))
            self.progress.emit(round((i+1)*100/len(self.files)),Path(path).name)


class Counts(W.QDialog):
    """Compare the complete current recipe on the studio's primary channel."""
    def __init__(self,studio):
        super().__init__(studio)
        self.studio = studio
        self.setWindowTitle("Test Counts")
        self.setStyleSheet("""
            Counts {font:12px 'Segoe UI';color:#243339;background:#f5f5f5;}
            Counts QWidget {font:12px 'Segoe UI';}
            Counts QTableWidget {background:white;alternate-background-color:#f4f7f8;gridline-color:#dae0e4;}
            Counts QLineEdit, Counts QSpinBox, Counts QComboBox {background:white;border:1px solid #bac6cf;padding:3px;}
            Counts QLineEdit:disabled, Counts QSpinBox:disabled, Counts QComboBox:disabled {
                background:#edeff1;color:#687883;}
            Counts QPushButton {padding:3px 5px;min-height:16px;}
            Counts QPushButton:disabled {color:#7a8389;background:#eceff2;}
            Counts QPushButton[primary=true] {background:#e8f7ed;color:#13582f;border:1px solid #5aab77;}
            Counts QProgressBar {max-height:17px;border:1px solid #c5cdd2;background:white;text-align:center;}
            Counts QProgressBar::chunk {background:#b8e2c4;}
        """)
        self.resize(1050,790)
        self.results = []
        self.reference = self.consensus = self.data = self.job = self.viewer = None
        self.recipe = None
        self.settings = {}
        self.batch_results = []
        self.saved_channels = []
        self.saved_payload = {}
        self.reference_source = None
        root = W.QVBoxLayout(self)
        root.setSpacing(5)
        self.ref_name = note("no reference")
        self.accessible = W.QCheckBox("Colour-blind-safe preview colours")
        self.load_button = button("Load reference...",self.load_reference)
        self.clear_button = button("Clear",lambda:self.set_reference(None))
        root.addWidget(row(self.load_button,self.clear_button,self.ref_name,self.accessible))
        self.form = settings = W.QGroupBox("Settings")
        form = W.QGridLayout(settings)
        form.setVerticalSpacing(3)
        root.addWidget(settings)
        self.counting = combo(COUNTERS)
        self.mode = combo(MODES)
        self.steps = W.QSpinBox()
        self.steps.setRange(4,40)
        self.steps.setValue(10)
        self.auto = W.QLineEdit(", ".join(METHODS))
        self.fixed = W.QLineEdit()
        self.fixed.setPlaceholderText("e.g. 100, 150, 200")
        self.minimum = W.QLineEdit("0")
        self.maximum = W.QLineEdit("Infinity")
        self.bright = W.QCheckBox("Bright objects on dark background")
        self.bright.setChecked(True)
        self.quality = W.QCheckBox("Show quality columns")
        self.fragility = W.QCheckBox("Run fragility checks")
        self.fragility.setChecked(True)
        form.addWidget(W.QLabel("Counting mode:"),0,0)
        form.addWidget(self.counting,0,1)
        form.addWidget(W.QLabel("Threshold mode:"),0,2)
        form.addWidget(self.mode,0,3)
        form.addWidget(row(W.QLabel("Grid steps:"),self.steps),0,4)
        form.addWidget(W.QLabel("Auto methods:"),1,0)
        form.addWidget(self.auto,1,1,1,4)
        form.addWidget(W.QLabel("Fixed thresholds:"),2,0)
        form.addWidget(self.fixed,2,1)
        form.addWidget(note("Fixed thresholds use the macro output's native intensity values."),2,2,1,3)
        form.addWidget(W.QLabel("Size filter:"),3,0)
        form.addWidget(row(W.QLabel("Min:"),self.minimum,W.QLabel("Max:"),self.maximum),3,1,1,2)
        form.addWidget(self.bright,3,3,1,2)
        form.addWidget(self.quality,4,1)
        form.addWidget(self.fragility,4,2,1,2)
        self.range = note("Macro output range: not run yet.")
        form.addWidget(self.range,5,0,1,5)
        form.setColumnStretch(1,2)
        form.setColumnStretch(3,3)
        self.chart = _Chart()
        root.addWidget(self.chart,1)
        self.table = W.QTableWidget()
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setMinimumSectionSize(21)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setMinimumHeight(86)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.table.cellDoubleClicked.connect(lambda *_:self.preview())
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.table.setItemDelegate(_Scores(self.table))
        root.addWidget(self.table,3)
        self.status = note("Choose settings, then run the comparison.")
        root.addWidget(self.status)
        self.progress = W.QProgressBar()
        self.progress.setRange(0,100)
        self.progress.setFormat("Idle")
        self.progress.setValue(0)
        root.addWidget(self.progress)
        self.preview_button = button("Open mask preview",self.preview)
        self.fit_button = button("Click good objects...",lambda:self.view("Click good objects"))
        self.scrub_button = button("Scrub...",lambda:self.view("Scrub"))
        self.apply_button = button("Apply to macro",self.apply)
        self.sidecar_button = button("Load sidecar...",self.load_settings)
        self.methods_button = button("Copy methods paragraph",self.copy_methods)
        self.consensus_button = button("Show consensus mask",lambda:self.view("Test Counts Consensus"))
        self.export_button = button("Export CSV...",self.export)
        self.recommend_button = button("Copy recommended value",self.copy_recommended)
        self.batch_button = button("Run batch...",self.batch)
        self.folder_button = button("Run folder...",lambda:self.batch(folder=True))
        self.heatmap_button = button("Open batch heatmap...",self.heatmap)
        self.cancel_button = button("Cancel batch",self.cancel_batch)
        self.run_button = button("Run",self.run,True)
        close = button("Close",self.close)
        close.setAutoDefault(False)
        self.run_button.setDefault(True)
        root.addWidget(row(self.preview_button,self.fit_button,self.scrub_button,
                           self.apply_button,self.sidecar_button))
        root.addWidget(row(self.methods_button,self.consensus_button,self.export_button,self.recommend_button))
        root.addWidget(row(self.batch_button,self.folder_button,self.heatmap_button,self.cancel_button,self.run_button,close))
        self.mode.currentIndexChanged.connect(self.update_controls)
        self.steps.valueChanged.connect(self.update_controls)
        self.quality.toggled.connect(self.populate)
        self.update_controls()
        self.populate()
        manager=live_manager()
        if manager is not None and manager.getCount()>0:
            answer=W.QMessageBox.question(self,"Reference detected",
                                          f"Use the {manager.getCount()} ROIs in the ROI Manager?")
            if answer==W.QMessageBox.Yes:
                try:
                    shape=studio.editor.recipe.run(studio.input,channels=studio.channels).shape
                    self.set_reference(manager_regions(manager,shape),"ROI Manager")
                    self.status.setText("Reference loaded from ROI Manager.")
                except Exception as exc:
                    self.status.setText(str(exc))

    def update_controls(self,*_):
        i = self.mode.currentIndex()
        self.auto.setEnabled(i in (1,3))
        self.fixed.setEnabled(i in (2,3))
        self.bright.setEnabled(i in (1,3))
        self.steps.setEnabled(i==0)
        self.status.setText("Below 6 grid steps, recommendations are less reliable."
                            if i==0 and self.steps.value()<6 else "Choose settings, then run the comparison.")
        self.form.setEnabled(self.job is None)
        self.load_button.setEnabled(self.job is None)
        self.sidecar_button.setEnabled(self.job is None)
        self.heatmap_button.setEnabled(self.job is None)
        self.clear_button.setEnabled(self.job is None and self.reference is not None)
        self.accessible.setEnabled(self.job is None and self.reference is not None)
        self.run_button.setEnabled(self.job is None)
        self.batch_button.setEnabled(self.job is None)
        self.folder_button.setEnabled(self.job is None)
        self.cancel_button.setEnabled(self.job is not None)
        self.selection_changed()

    def current_settings(self):
        low = float(self.minimum.text())
        high = float(self.maximum.text())
        if not math.isfinite(low) or low<0 or not high>=low:
            raise ValueError("Check the minimum and maximum object sizes.")
        index = self.mode.currentIndex()
        fixed = []
        if index in (2,3):
            try:
                fixed = [float(v) for v in self.fixed.text().split(",")]
            except ValueError:
                raise ValueError("Enter comma-separated numeric thresholds.") from None
            if not np.isfinite(fixed).all():
                raise ValueError("Thresholds must be finite.")
        methods = [v.strip() for v in self.auto.text().split(",") if v.strip()]
        if index in (1,3) and not methods:
            raise ValueError("Enter at least one automatic method.")
        return dict(counting=self.counting.currentText(),mode=self.mode.currentText(),steps=self.steps.value(),
                    bright=self.bright.isChecked(),min_size=low,max_size=high,auto=methods,
                    fixed=fixed,fragility=self.fragility.isChecked())

    def selected(self):
        i = self.table.currentRow()
        if i<0 or not self.table.item(i,0):
            return None
        source = self.table.item(i,0).data(C.Qt.UserRole)
        return self.results[source] if source is not None and source<len(self.results) else None

    def winner(self):
        return next((r for r in self.results if r["Status"].startswith("Recommended")),None)

    def selection_changed(self):
        selected = self.selected()
        good = selected is not None and "Count" in selected
        enabled = self.data is not None and self.job is None
        usable = self.job is None and good and selected.get(VALUE) is not None
        self.preview_button.setEnabled(enabled and good)
        self.apply_button.setEnabled(usable)
        self.methods_button.setEnabled(usable and "Coverage %" in selected)
        self.export_button.setEnabled(self.job is None and bool(self.results))
        for control in (self.fit_button,self.scrub_button):
            control.setEnabled(enabled)
        self.consensus_button.setEnabled(enabled and self.consensus is not None)
        self.recommend_button.setEnabled(self.job is None and (self.winner() or {}).get(VALUE) is not None)
        self.chart.selected = selected.get(VALUE) if good else None
        self.chart.update()

    def populate(self,*_):
        selected = self.selected() if self.table.rowCount()==len(self.results) else None
        columns = list(COLUMNS[:8])
        if self.reference is not None or any("precision" in r for r in self.results):
            columns.extend(COLUMNS[8:11])
        if self.quality.isChecked():
            columns.extend(COLUMNS[11:13])
        columns.append("Fragility")
        if self.consensus is not None or any("Agreement" in r for r in self.results):
            columns.append("Agreement")
        with C.QSignalBlocker(self.table):
            self.table.setSortingEnabled(False)
            self.table.clear()
            self.table.setColumnCount(len(columns))
            self.table.setRowCount(len(self.results))
            self.table.setHorizontalHeaderLabels(columns)
            active = selected or self.winner()
            index = 0
            for i,result in enumerate(self.results):
                if result is active:
                    index = i
                for j,key in enumerate(columns):
                    item = W.QTableWidgetItem()
                    value = result.get(key)
                    if isinstance(value,(float,int)):
                        item.setData(C.Qt.DisplayRole,round(float(value),6) if not isinstance(value,int) else value)
                    else:
                        item.setText(_format(value))
                    item.setData(C.Qt.UserRole,i)
                    if result["Status"].startswith("Recommended"):
                        item.setBackground(G.QColor("#daf0e5"))
                        item.setToolTip(result["Status"])
                    if key=="Status":
                        item.setToolTip(result[key])
                    self.table.setItem(i,j,item)
            self.table.resizeColumnsToContents()
            self.table.setColumnWidth(columns.index("Fragility"),82)
            for key in ("Status","Range"):
                j = columns.index(key)
                self.table.setColumnWidth(j,min(190,self.table.columnWidth(j)))
            self.table.horizontalHeader().setSortIndicator(-1,C.Qt.AscendingOrder)
            self.table.setSortingEnabled(True)
            if self.results:
                self.table.selectRow(index)
                self.table.scrollToItem(self.table.item(index,0),W.QAbstractItemView.PositionAtCenter)
        self.chart.setVisible(self.data is not None or not self.results)
        self.chart.rows = self.results if self.data is not None else []
        self.selection_changed()
        self.reveal_selected()

    def reveal_selected(self):
        item = self.table.currentItem()
        if item:
            self.table.scrollToItem(item,W.QAbstractItemView.PositionAtCenter)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"table"):
            # The horizontal scrollbar can reduce the viewport after the window resize.
            C.QTimer.singleShot(0,self.reveal_selected)

    def run(self):
        try:
            settings = self.current_settings()
            recipe = self.studio.editor.recipe
            self.progress.setFormat("Processing")
            self.progress.setValue(0)
            data = recipe.run(self.studio.input,channels=self.studio.channels)
            results,consensus = shootout(data,settings,self.reference)
            self.close_preview()
            self.data,self.settings,self.recipe = data,settings,recipe
            self.results,self.consensus = results,consensus
            primary=self.studio.primary.currentText()
            self.run_name=self.studio.name.text() if hasattr(self.studio,"name") else "Macro Builder"
            self.saved_payload={}
            self.run_channel=int(primary[1:]) if primary.startswith("C") and primary[1:].isdigit() else 1
            self.chart.hist = _histogram(data)
            self.range.setText(f"Macro output range: {data.min():g} to {data.max():g}")
            self.table.clearSelection()
            self.table.setCurrentCell(-1,-1)
            self.populate()
            self.progress.setFormat("Complete")
            self.progress.setValue(100)
            best = self.winner()
            self.status.setText(f"{len(results)} variants. "+(f"{best['Status']}: {best['Variant']}"
                               if best else "Select a successful row to preview its mask."))
        except Exception as exc:
            self.close_preview()
            self.data = self.consensus = self.chart.hist = None
            self.results = []
            self.populate()
            self.progress.setFormat("Stopped")
            self.status.setText(str(exc))

    def close_preview(self):
        if self.viewer is not None:
            self.viewer.close()
            self.viewer.deleteLater()
            self.viewer = None

    def preview(self):
        if self.preview_button.isEnabled() and self.selected() and "Count" in self.selected():
            self.view("Test Counts mask preview")

    def view(self,title):
        self.close_preview()
        self.viewer = _Mask(self,title)
        self.viewer.show()

    def pin(self,value,name):
        cfg = dict(self.settings,mode=MODES[2],fixed=[value])
        result = shootout(self.data,cfg,self.reference)[0][0]
        result["Variant"] = f"{name} {value:g}" if name=="Pinned" else name
        result["Status"] = name
        self.results.append(result)
        self.populate()
        self.table.selectRow(len(self.results)-1)
        self.status.setText(f"{name} at {value:g}. Select Apply to macro to keep it.")

    def apply(self):
        result = self.selected()
        if self.studio.editor.recipe.to_dict()!=self.recipe.to_dict():
            self.status.setText("The filter chain changed. Run again before applying.")
            return
        if result.get("dark"):
            recipe = self.recipe.threshold_range(low=-float(np.finfo(float).max),high=result[VALUE])
        else:
            recipe = self.recipe.threshold_range(low=result[VALUE],high=float(np.finfo(float).max))
        self.studio.editor.set_recipe(recipe)
        self.status.setText("Threshold added to the filter chain. Undo in the editor to remove it.")

    def copy_recommended(self):
        W.QApplication.clipboard().setText(str(self.winner()[VALUE]))
        self.status.setText("Recommended value copied.")

    def copy_methods(self):
        r = self.selected()
        cfg = self.settings
        bound = "at or below" if r.get("dark") else "at or above"
        units = "pixels" if cfg["counting"]==COUNTERS[0] else "voxels"
        chain = ", ".join(s.name for s in self.recipe.steps) or "unfiltered input"
        source=(f"Macro Builder applied {chain}." if self.data is not None or "pythonRecipe" in self.saved_payload
                else "Counts were loaded from a saved Macro Builder comparison.")
        text = (f"{source} {cfg['counting']} were identified at intensities "
                f"{bound} {r[VALUE]:g} using {r['Variant']}. The accepted size range was "
                f"{cfg['min_size']:g} to {cfg['max_size']:g} {units}. "
                f"The analysis retained {r['Count']} objects with {r['Coverage %']:.3g}% coverage.")
        W.QApplication.clipboard().setText(text)
        self.status.setText("Methods paragraph copied.")

    def set_reference(self,reference,title="no reference"):
        self.reference = reference
        self.reference_source = None
        self.ref_name.setText(title)
        self.update_controls()
        self.close_preview()
        self.results = []
        self.consensus = self.data = self.chart.hist = None
        self.populate()
        self.status.setText("Run again to update the comparison.")
        self.range.setText("Macro output range: not run yet.")
        self.progress.setFormat("Idle")
        self.progress.setValue(0)

    def load_reference(self):
        name = W.QFileDialog.getOpenFileName(self,"Load reference","","Object references (*.tif *.tiff *.csv *.txt *.xml *.zip *.roi)")[0]
        if name:
            try:
                path = Path(name)
                shape = self.studio.editor.recipe.run(self.studio.input,channels=self.studio.channels).shape
                self.set_reference(_load_reference(path,shape),path.name)
                self.reference_source={"path":str(path.resolve())}
            except Exception as exc:
                self.status.setText(str(exc))

    def export(self):
        name = W.QFileDialog.getSaveFileName(self,"Export Count Shootout CSV","Macro_Builder_Count_Shootout.csv",
                                              "CSV files (*.csv)")[0]
        if not name:
            return
        try:
            path = Path(name).with_suffix(".csv")
            sidecar = path.with_suffix(".testcounts.json")
            if sidecar.exists() or path.exists():
                raise ValueError("Choose a new filename for the CSV and its settings.")
            payload = _manifest(self)
            text = json.dumps(payload,allow_nan=False,indent=2,default=lambda scalar:scalar.item())
            with path.open("x",encoding="utf8",newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(CSV_COLUMNS)
                writer.writerows(_csv_rows(self.results))
            with sidecar.open("x",encoding="utf8") as stream:
                stream.write(text)
            self.status.setText(f"Saved {path.name} and {sidecar.name}.")
        except Exception as exc:
            self.status.setText(str(exc))

    def load_settings(self):
        name = W.QFileDialog.getOpenFileName(self,"Load sidecar","","Count settings (*.json)")[0]
        if name:
            try:
                payload = json.loads(Path(name).read_text(encoding="utf-8-sig"))
                if payload.get("schema")=="macro-builder-counts/1":
                    cfg = payload["settings"]
                    recipe = Macro.from_dict(payload["recipe"])
                elif payload.get("schemaVersion")==1:
                    raw = payload["settings"]
                    mode = _JAVA_MODES.index(raw["thresholdMode"])
                    counter = _JAVA_COUNTERS.index(raw["countingMode"])
                    cfg = dict(counting=COUNTERS[counter],mode=MODES[mode],steps=raw.get("gridSteps",10),
                               auto=raw.get("autoMethods",METHODS),fixed=raw.get("fixedThresholds",[]),
                               min_size=raw["minSize"],max_size=raw["maxSize"],bright=raw["darkBackground"],
                               fragility=raw.get("runFragilityChecks",True))
                    recipe = (Macro.from_dict(payload["pythonRecipe"]) if "pythonRecipe" in payload
                              else self.studio.editor.recipe)
                else:
                    raise ValueError("Choose a Macro Builder Test Counts settings file.")
                recipe.validate_graph()
                rows=saved_results(payload,cfg["counting"])
                if cfg["counting"] not in COUNTERS or cfg["mode"] not in MODES:
                    raise ValueError("Unknown counting or threshold mode.")
                self.counting.setCurrentText(cfg["counting"])
                self.mode.setCurrentText(cfg["mode"])
                self.steps.setValue(int(cfg["steps"]))
                self.auto.setText(", ".join(cfg["auto"]))
                self.fixed.setText(", ".join(map(str,cfg["fixed"])))
                self.minimum.setText(str(cfg["min_size"]))
                self.maximum.setText(str(cfg["max_size"]))
                self.bright.setChecked(bool(cfg["bright"]))
                self.fragility.setChecked(bool(cfg["fragility"]))
                settings=self.current_settings()
                if recipe is not self.studio.editor.recipe:
                    self.studio.editor.set_recipe(recipe)
                ground=payload.get("groundTruth")
                # Retain a reference the user already opened, never follow an arbitrary file from JSON.
                if self.reference_source and self.reference_source==ground:
                    old_source=self.reference_source
                    self.set_reference(self.reference,self.ref_name.text())
                    self.reference_source=old_source
                else:
                    self.set_reference(None)
                self.settings,self.recipe=settings,recipe
                self.saved_payload=payload
                self.saved_channels=payload["settings"].get("channelsToSweep",[])
                action = ("Java settings loaded for the current macro."
                          if "schemaVersion" in payload and "pythonRecipe" not in payload else "Settings and macro loaded.")
                if rows:
                    self.results=rows
                    self.populate()
                    chosen=payload.get("chosenVariant") or {}
                    for i,raw in enumerate(payload["results"]):
                        if chosen and raw.get("variant")==chosen.get("variant") and (
                                "thresholdValue" not in chosen or chosen["thresholdValue"]==raw.get("thresholdValue")):
                            self.table.selectRow(i)
                            self.reveal_selected()
                            break
                    source=payload.get("imageSource")
                    label=Path(source["path"]).name if isinstance(source,dict) and source.get("path") else ""
                    self.range.setText(f"Saved results{(' for '+label) if label else ''}. Run to measure the current image.")
                    self.progress.setFormat("Sidecar loaded")
                    self.progress.setValue(100)
                reference=payload.get("reference") or payload.get("settings",{}).get("groundTruthSourceName")
                prompt=(f" Reload reference {Path(reference).name} before running."
                        if reference and self.reference is None else " Select Run to update.")
                self.status.setText(action+prompt)
            except Exception as exc:
                self.status.setText(str(exc))

    def choose_channels(self,files):
        keys=[int(k[1:]) for k in self.studio.channels if k.startswith("C") and k[1:].isdigit()]
        maximum=max([1,*keys])
        for path in files:
            try:
                maximum=max(maximum,_channels_in_file(path))
            except Exception:
                # Keep unreadable inputs in the batch so the CSV records the failure.
                pass
        if maximum==1:
            return [1]
        keys=range(1,maximum+1)
        primary=self.studio.primary.currentText()
        if primary=="@input":
            primary="C1"
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Channels to sweep")
        layout=W.QVBoxLayout(dialog)
        layout.addWidget(note(f"Primary channel: {primary}"))
        choices={i:W.QCheckBox(f"C{i}") for i in sorted(keys)}
        preferred=set(self.saved_channels).intersection(keys)
        grid=W.QGridLayout()
        for i,box in choices.items():
            box.setChecked(i in preferred if preferred else box.text()==primary)
            grid.addWidget(box,(i-1)//8,(i-1)%8)
        layout.addLayout(grid)
        ok=button("OK",dialog.accept,True)
        layout.addWidget(row(button("Cancel",dialog.reject),ok))
        def refresh():
            ok.setEnabled(any(box.isChecked() for box in choices.values()))
        for box in choices.values():
            box.toggled.connect(refresh)
        refresh()
        if dialog.exec():
            return [i for i,box in choices.items() if box.isChecked()]
        return []

    def batch(self,folder=False):
        from .session import CONTAINERS
        try:
            settings = self.current_settings()
            extensions=(".tif",".tiff",".ics",".ids",*_BITMAPS,*CONTAINERS)
            patterns=" ".join("*"+ext for ext in extensions)
            if folder:
                parent=W.QFileDialog.getExistingDirectory(self,"Choose batch folder")
                if not parent:
                    return
                files=sorted((str(p) for p in Path(parent).iterdir()
                              if p.is_file() and p.suffix.lower() in extensions),key=str.casefold)
                if not files:
                    raise ValueError("No supported images in that folder.")
            else:
                files = W.QFileDialog.getOpenFileNames(self,"Choose batch images","",f"Images ({patterns})")[0]
            if not files:
                return
            files=list(dict.fromkeys(str(Path(f).resolve()) for f in files))
            channels=self.choose_channels(files)
            if not channels:
                return
            name = W.QFileDialog.getSaveFileName(self,"Save Batch Count Shootout CSV","Macro_Builder_Batch_Count_Shootout.csv","CSV files (*.csv)")[0]
            if not name:
                return
            self.batch_path = Path(name).with_suffix(".csv")
            if self.batch_path.exists():
                raise ValueError("Choose a new batch CSV filename.")
            self.job = _Batch(self,files,self.studio.editor.recipe,settings,channels)
            self.job.progress.connect(self.batch_progress)
            self.job.finished.connect(self.batch_finished)
            self.update_controls()
            self.status.setText("Running the current filter chain on each selected series and channel.")
            self.progress.setFormat("%p%")
            self.progress.setValue(0)
            self.job.start()
        except Exception as exc:
            self.status.setText(str(exc))

    def batch_progress(self,percent,name):
        self.status.setText(name)
        self.progress.setValue(percent)

    def batch_finished(self):
        job,self.job = self.job,None
        self.update_controls()
        if job.cancel.is_set():
            self.status.setText("Batch cancelled. No output written.")
            self.progress.setFormat("Cancelled")
        else:
            try:
                with self.batch_path.open("x",encoding="utf8",newline="") as stream:
                    writer = csv.DictWriter(stream,fieldnames=_BATCH_FIELDS)
                    writer.writeheader()
                    writer.writerows(_batch_record(name,r,job.settings) for name,r in job.results)
                self.batch_results = job.results
                self.batch_context=(self.batch_path,job.recipe,job.settings,set(job.files))
                failed=sum("Count" not in r for _,r in job.results)
                self.status.setText(f"Saved {len(job.results)} rows in {self.batch_path.name}. {failed} failed.")
                if len(job.results)>failed:
                    self.heatmap(str(self.batch_path))
            except Exception as exc:
                self.status.setText(str(exc))
        job.deleteLater()

    def cancel_batch(self):
        if self.job:
            self.job.cancel.set()
            self.status.setText("Cancelling after the current filter step.")

    def heatmap(self,name=None):
        try:
            name = name or W.QFileDialog.getOpenFileName(self,"Open batch heatmap",
                                                 str(getattr(self,"batch_path","")),"CSV files (*.csv)")[0]
            if not name:
                return
            with Path(name).open(encoding="utf-8-sig",newline="") as stream:
                records = list(csv.DictReader(stream))
            records = [{key.lower():value for key,value in r.items() if key} for r in records]
            def identity(r):
                file = r.get("file") or r.get("image")
                if not file:
                    raise ValueError("Batch CSV needs a file column.")
                return file,r.get("series_index",""),r.get("channel_index","")
            images = list(dict.fromkeys(identity(r) for r in records))
            # Automatic grids span each image's own range. Align equal-length sweeps
            # by position and retain each measured threshold in the tooltip.
            grids={}
            for r in records:
                if r["variant"].startswith("Grid "):
                    grids.setdefault(identity(r),[]).append(r)
            align=bool(grids) and len({len(group) for group in grids.values()})==1
            if align:
                for group in grids.values():
                    for i,record in enumerate(group,1):
                        record["column"]=f"Step {i}"
            for record in records:
                record.setdefault("column",record["variant"])
            variants = list(dict.fromkeys(r["column"] for r in records))
            options = {"Count":"count","F1":"f1","Agreement":"agreement_score","Fragility":"fragility_score"}
            available = [title for title,key in options.items() if any(r.get(key) for r in records)]
            if not available:
                raise ValueError("The batch has no successful counts.")
            self.close_preview()
            self.viewer = W.QDialog(self)
            self.viewer.setWindowTitle("Batch counts")
            layout = W.QVBoxLayout(self.viewer)
            metric = combo(available)
            normalise=W.QCheckBox("Normalise per row")
            controls=row(W.QLabel("Colour by"),metric,normalise)
            controls.layout().addStretch()
            layout.addWidget(controls)
            multi=any(int(r.get("frames") or 1)>1 for r in records)
            status=note(("Frames are stacked in time order for counting. " if multi else "")+
                        "Click a cell to open its mask. Yellow indicates higher values.")
            context=getattr(self,"batch_context",None)
            if context and context[0]==Path(name):
                _,recipe,cfg,paths=context
            else:
                recipe,cfg,paths=self.studio.editor.recipe,self.current_settings(),set()
            if align:
                layout.addWidget(note("Each row spans its own intensity range. Hover over a step to see its threshold."))
            table = W.QTableWidget(len(images),len(variants))
            table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
            table.setHorizontalHeaderLabels(variants)
            table.horizontalHeader().setMinimumSectionSize(60)
            table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
            table.verticalHeader().setDefaultSectionSize(40)
            table.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
            table.setVerticalHeaderLabels([Path(n).name+(" / Series "+str(int(series)+1) if series.isdigit() else "")+
                                           (" / C"+channel if channel else "") for n,series,channel in images])
            def redraw(title):
                field = options[title]
                cells = []
                for r in records:
                    try:
                        value = float(r.get(field,""))
                    except (TypeError,ValueError):
                        value = math.nan
                    cells.append((r,value))
                ranges={}
                for r,v in cells:
                    if math.isfinite(v):
                        group=identity(r) if normalise.isChecked() else None
                        lo,hi=ranges.get(group,(v,v))
                        ranges[group]=(min(lo,v),max(hi,v))
                for r,value in cells:
                    valid = math.isfinite(value)
                    item = W.QTableWidgetItem(_format(value) if valid else "-")
                    item.setTextAlignment(C.Qt.AlignCenter)
                    item.setData(C.Qt.UserRole,r)
                    item.setToolTip(identity(r)[0]+"\n"+r["variant"]+"   "+(r.get("error") or r.get("status","")))
                    if valid:
                        lo,hi=ranges[identity(r) if normalise.isChecked() else None]
                        strength=(value-lo)/(hi-lo) if hi>lo else .5
                        palette=((68,1,84),(59,82,139),(33,145,140),(94,201,98),(253,231,37))
                        rgb=[round(np.interp(4*strength,range(5),c)) for c in zip(*palette)]
                        item.setBackground(G.QColor(*rgb))
                        item.setForeground(G.QColor("white" if strength<.52 else "black"))
                    table.setItem(images.index(identity(r)),variants.index(r["column"]),item)
            def drill(item):
                record=item.data(C.Qt.UserRole)
                if not record:
                    return
                try:
                    path,series,channel=identity(record)
                    value=record.get("threshold_value") or record.get("threshold value")
                    if not value:
                        raise ValueError(record.get("error") or "No threshold in this cell.")
                    if path not in paths:
                        # Never open a path from an imported CSV without an explicit selection.
                        source=W.QFileDialog.getOpenFileName(self.viewer,"Locate "+Path(path).name)[0]
                        if not source:
                            return
                    else:
                        source=path
                    for index,pixels,_ in batch_stacks(source):
                        if int(index or 0)==int(series or 0):
                            break
                    else:
                        raise ValueError("Series unavailable.")
                    channels={f"C{j}":a for j,a in enumerate(pixels,1)}
                    data=recipe.run(channels[f"C{channel or 1}"],channels=channels)
                    dark=record.get("dark_objects")
                    selected={VALUE:float(value),"dark":dark=="True" if dark else (
                        not cfg["bright"] and record["variant"] in cfg["auto"])}
                    settings=cfg.copy()
                    if record.get("counting_mode") in _JAVA_COUNTERS:
                        settings["counting"]=COUNTERS[_JAVA_COUNTERS.index(record["counting_mode"])]
                    mask=_Mask(self,"Batch heatmap mask - "+record["variant"],batch=(data,settings,selected))
                    mask.setParent(self.viewer,C.Qt.Dialog)
                    mask.setAttribute(C.Qt.WA_DeleteOnClose)
                    self.viewer.mask=mask
                    mask.show()
                    status.setText(f"Opened {Path(source).name} / C{channel or 1} / {record['variant']}.")
                except Exception as exc:
                    status.setText(str(exc))
            table.itemClicked.connect(drill)
            metric.currentTextChanged.connect(redraw)
            normalise.toggled.connect(lambda *_:redraw(metric.currentText()))
            redraw(metric.currentText())
            layout.addWidget(table)
            layout.addWidget(status)
            self.viewer.resize(920,450)
            self.viewer.show()
        except Exception as exc:
            self.status.setText(str(exc))

    def reject(self):
        if self.job is not None:
            self.cancel_batch()
            return
        self.close_preview()
        super().reject()

    def closeEvent(self,event):
        if self.job is not None:
            self.cancel_batch()
            event.ignore()
        else:
            self.close_preview()
            super().closeEvent(event)
