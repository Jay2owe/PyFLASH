"""Source selection and animal rosters for the FLASH project builder."""
import csv
from dataclasses import dataclass, replace
from pathlib import Path
import re

from .fields import Field, read_tiff
from .project import Project


HEADERS=("Use","File","Series","Frame","Animal","Hemisphere","Region","Condition")
IDS=set("animal animalid animalname animalno animalnumber sample samplename sampleid specimen "
        "mouse mouseid mousename mouseno subject subjectid subjectname id name".split())


def normal(name):
    return re.sub(r"[\s_-]","",name.casefold())


def similar_conditions(values):
    """FLASH groups later values within two edits of the first unused label."""
    def close(a,b):
        if abs(len(a)-len(b))>2:
            return False
        previous=list(range(len(b)+1))
        for i,x in enumerate(a,1):
            row=[i]
            for j,y in enumerate(b,1):
                row.append(min(row[-1]+1,previous[j]+1,previous[j-1]+(x!=y)))
            if min(row)>2:
                return False
            previous=row
        return previous[-1]<=2

    remaining=dict.fromkeys(v.strip() for v in values if v.strip())
    groups=[]
    while remaining:
        first=next(iter(remaining))
        del remaining[first]
        matches=[v for v in remaining if close(first.lower(),v.lower())]
        if matches:
            groups.append([first,*matches])
            for value in matches:
                del remaining[value]
    return groups


def validate_axis(name,axes):
    if not name or normal(name) in IDS or normal(name) in {normal(k) for k in (*HEADERS,"Notes",*axes)}:
        raise ValueError("Give the condition axis a unique name.")


def read_roster(path):
    path=Path(path)
    with path.open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.reader(stream,delimiter="\t" if path.suffix.lower()==".tsv" else ",")
        headers=[v.strip() for v in next(reader,[])]
        ids=[j for j,k in enumerate(headers) if normal(k) in IDS]
        if len(ids)!=1 or len(headers)<2:
            raise ValueError("Include one Animal or Subject column and at least one condition column.")
        axes={}
        for j,key in enumerate(headers):
            if j==ids[0]:
                continue
            if normal(key)=="condition" and "Condition" not in axes.values():
                key="Condition"
            else:
                validate_axis(key,axes.values())
            axes[j]=key
        records={}
        for line,row in enumerate(reader,2):
            if not any(v.strip() for v in row):
                continue
            if len(row)!=len(headers) or not row[ids[0]].strip():
                raise ValueError(f"Check roster row {line}. Include an animal and a cell for each column.")
            animal=row[ids[0]].strip()
            if animal in records:
                raise ValueError(f"Duplicate roster animal {animal}. Keep one row per animal.")
            records[animal]={key:row[j].strip() for j,key in axes.items() if row[j].strip()}
        return list(axes.values()),records


@dataclass(frozen=True)
class SavedSource:
    """An embedded frame, or a row that needs explicit reconnection before use."""
    original: Field | None
    reference: dict

    @property
    def path(self):
        # For display and grouping only. Never open paths supplied by a project.
        return Path(self.reference.get("image",self.reference["name"]))

    @property
    def count(self):
        return self.reference.get("count",1)

    @property
    def index(self):
        return self.reference.get("index",0)

    @property
    def series_name(self):
        return self.reference.get("series_name","")

    def field(self,frame,animal,condition,region):
        if self.original is None or frame!=self.original.frame:
            raise ValueError("Locate the original image file to select this frame.")
        return replace(self.original,subject=animal,condition=condition,region=region)


def source_reference(src,group):
    if isinstance(src,SavedSource):
        return dict(src.reference,group=group)
    return dict(group=group,name=src.path.name,index=src.index,count=src.count,
                series_name=src.series_name,shape=list(src.shape),axes=src.axes,
                frames=src.frames,size=src.path.stat().st_size)


def selection_rows(project,path):
    """Rebuild draft rows in file order. Active identities come from the current fields."""
    selection=project.selection
    if selection is None:
        # Older archives have no raw source list. The archive can supply an omitted frame.
        rows=[dict(field=i,source=dict(name=path.name,group=0,archive_index=i,
                                      image=f.image,frame=f.frame,subject=f.subject))
              for i,f in enumerate(project.fields)]
    else:
        rows=selection["rows"]
        active=[row["field"] for row in rows if row["field"] is not None]
        if active!=list(range(len(project.fields))):
            raise ValueError("The saved scene list does not match the project images.")
    for row in rows:
        index=row["field"]
        ref=row["source"]
        if not ref["name"] or Path(ref["name"]).name!=ref["name"] or ref["name"] in (".",".."):
            raise ValueError("Invalid filename in the saved scene list.")
        f=None if index is None else project.fields[index]
        if f is not None:
            values=dict(Frame=str(f.frame),Animal=f.subject,Hemisphere=f.hemisphere,
                        Region=f.region,Condition=f.condition,Notes=f.notes,**f.condition_axes)
        else:
            values=row["values"]
        yield SavedSource(f,ref),values


def reconnect_source(src,filename,cache):
    """Use only a file explicitly picked by the user, once per group per save."""
    ref=src.reference
    group=ref["group"]
    if group not in cache:
        path=Path(filename)
        if path.name!=ref["name"]:
            raise ValueError(f"Choose {ref['name']} to restore this row.")
        if "archive_index" in ref:
            if path.suffix.lower()==".csv":
                from .fields import read_manifest
                cache[group]=read_manifest(path,channels=None)
            else:
                cache[group]=Project.load(path).fields
        else:
            if path.stat().st_size!=ref["size"]:
                raise ValueError(f"{path.name} has changed size. Check the original source.")
            cache[group]=inspect_file(path)
    items=cache[group]
    if "archive_index" in ref:
        i=ref["archive_index"]
        if 0<=i<len(items):
            f=items[i]
            if (f.image,f.frame,f.subject)==(ref["image"],ref["frame"],ref["subject"]):
                return SavedSource(f,ref)
        raise ValueError("The original project does not contain the expected image.")
    if len(items)==src.count and 0<=src.index<len(items):
        linked=items[src.index]
        if source_reference(linked,group)==ref:
            return linked
    raise ValueError(f"Series {src.index+1} in {src.path.name} does not match the saved scene.")


@dataclass(frozen=True)
class Source:
    path: Path
    index: int
    count: int
    frames: int
    axes: str
    shape: tuple
    series_name: str = ""

    def field(self,frame,animal,condition,region):
        name=self.path.name
        if self.count>1:
            name+=f" series {self.index+1}"
        if self.frames>1:
            name+=f" frame {frame}"
        if self.axes:
            axes="ZYX" if self.axes in ("QYX","IYX") else self.axes
            return read_tiff(self.path,subject=animal,condition=condition,region=region,image=name,
                             frame=frame,series_index=self.index,axes=axes)
        from MacroBuilder.containers import read_container
        stack,spacing=read_container(self.path,self.index,frame-1,with_spacing=True)
        if stack.shape[1]==1:
            spacing=spacing[1:]
        channels={f"Channel {i}":a[0] if len(a)==1 else a for i,a in enumerate(stack,1)}
        return Field(name,animal,condition,channels,region,spacing if all(spacing) else None,frame=frame)


def inspect_file(path):
    if path.suffix.lower() in (".tif",".tiff"):
        import tifffile
        with tifffile.TiffFile(path) as tif:
            return [Source(path,i,len(tif.series),dict(zip(s.axes,s.shape)).get("T",1),s.axes,s.shape,
                           (s.name or "") if len(tif.series)>1 else "")
                    for i,s in enumerate(tif.series)]
    from MacroBuilder import containers
    if hasattr(containers,"list_series"):
        shapes,names=containers.list_series(path)
    else:  # Earlier MacroBuilder installations expose only sizes.
        shapes=containers.read_container(path)
        names=[""]*len(shapes)
    return [Source(path,i,len(shapes),shape[0],"",tuple(shape),names[i]) for i,shape in enumerate(shapes)]


def condition_folder(label):
    skip=set("images image raw rawdata export exports lif lifs czi nd2 tif tiff ome ometiff data output "
             "outputs result results flash project projects temp tmp new old backup archive scans scan "
             "microscopy imaging".split())
    if normal(label) in skip or label.isdigit() or re.fullmatch(r"\d{1,4}[-_.]\d{1,2}[-_.]\d{1,4}",label):
        return ""
    return label.strip()


def infer(path,root):
    """Only propose labels. The table shows every guess before a project is written."""
    parents=path.relative_to(root).parts[:-1]
    stem=path.stem.removesuffix(".ome")
    tokens=re.split(r"[_ .-]+",stem)
    side=next((t.upper() for t in tokens if t.upper() in ("LH","RH")),"")
    if len(parents)>=2:
        return parents[-1],side,condition_folder(parents[-2])
    match=re.match(r"(.+?)[_ .-]+(?:field|section|image|slice|fov|f|s|lh|rh)\d*(?:[_ .-]|$)",stem,re.I)
    return match[1] if match else stem,side,condition_folder(parents[0]) if parents else ""


def make_project(rows,axes):
    fields=[]
    seen=set()
    for src,values in rows:
        animal=values["Animal"]
        condition=values["Condition"]
        if not animal or not condition:
            raise ValueError(f"Enter animal and condition for {src.path.name}.")
        frame=int(values["Frame"])
        if not isinstance(src,SavedSource) and not 1<=frame<=src.frames:
            raise ValueError(f"Choose a frame from 1 to {src.frames} for {src.path.name}.")
        side=values["Hemisphere"].upper()
        if side not in ("","LH","RH"):
            raise ValueError("Use LH, RH or leave Hemisphere empty.")
        f=src.field(frame,animal,condition,values["Region"] or "Whole image")
        if f.key in seen:
            raise ValueError(f"Duplicate image for {animal}: {f.image}. Check the animal and file names.")
        if fields and list(f.channels)!=list(fields[0].channels):
            raise ValueError(f"{f.image} has different channels. Select images with matching channels.")
        seen.add(f.key)
        fields.append(replace(f,condition_axes={k:values[k] for k in axes if values[k]},
                              hemisphere=side,notes=values["Notes"]))
    if not fields:
        raise ValueError("Tick at least one image.")
    return Project(fields,{"method":"otsu","centroid_roi":True})
