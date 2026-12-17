"""Display-only projections for FLASH presentation images."""
from pathlib import Path
import json
import re
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

COLORS={"Green":"#00ff00","Red":"#ff0000","Blue":"#0000ff","Magenta":"#ff00ff",
        "Cyan":"#00ffff","Yellow":"#ffff00","White":"#ffffff","Orange":"#ff8000"}


def merges(text,count,all_channels):
    result={"Merge":list(range(count))} if all_channels else {}
    for group in text.split():
        if not re.fullmatch(r"[1-9]\d*(?:-[1-9]\d*)+",group):
            raise ValueError("Use numbered channel pairs or sets, e.g. 1-2 1-3-4.")
        indices=[int(i)-1 for i in group.split("-")]
        if max(indices)>=count or len(set(indices))!=len(indices):
            raise ValueError(f"Check the channel numbers in {group}.")
        result["Merge_"+group]=indices
    return result


def automatic_limits(plane,saturation):
    """ImageJ ContrastEnhancer uses full integer bins or 256 bins for float pixels."""
    low,high=float(plane.min()),float(plane.max())
    if low==high:
        return low,high
    if plane.dtype in (np.uint8,np.uint16):
        hist=np.bincount(plane.ravel())
        origin,step=0,1
    else:
        origin,step=low,(high-low)/256
        bins=np.minimum(255,((plane.astype(float)-low)/step).astype(int))
        hist=np.bincount(bins.ravel(),minlength=256)
    cutoff=int(plane.size*saturation/200)
    first=np.searchsorted(hist.cumsum(),cutoff,side="right")
    last=len(hist)-1-np.searchsorted(hist[::-1].cumsum(),cutoff,side="right")
    if last<=first:
        return low,high
    return origin+first*step,origin+last*step


def projections(field,cfg):
    names=list(cfg["channels"])
    def source(name):
        restored=cfg["restored"].get(name,name) if cfg["deconvolved"] else name
        return field.channels[restored]
    background=cfg["background"]
    planes=[]
    images={}
    spacing=field.spacing_um
    for key,spec in cfg["channels"].items():
        data=source(key)
        if background and key!=background and key in cfg["subtract"]:
            data=np.maximum(data.astype(float)-source(background),0)
        plane=data.max(axis=0) if data.ndim==3 else data
        for op in cfg["undo"]:
            plane=np.rot90(plane,-1) if op=="Rotate left" else np.fliplr(plane)
        planes.append(plane)
        low,high=spec["range"]
        if spec["automatic"]:
            low,high=automatic_limits(plane,spec["saturation"])
        elif high<=low:
            raise ValueError(f"Maximum must exceed minimum for {key}.")
        weights=np.array(bytes_to_rgb(spec["color"]))
        values=(plane.astype(float)-low)/(float(high)-low) if high>low else np.zeros_like(plane)
        images[key]=np.rint(np.clip(values,0,1)[...,None]*weights).astype(np.uint8)
    for name,indices in merges(cfg["extra"],len(names),cfg["merge"]).items():
        if name.casefold() in {x.casefold() for x in images}:
            raise ValueError(f"Rename the channel called {name} before merging.")
        images[name]=np.minimum(sum(images[names[i]].astype(float) for i in indices),255).astype(np.uint8)
    if spacing and cfg["undo"].count("Rotate left")%2:
        spacing=(*spacing[:-2],spacing[-1],spacing[-2])
    return images,planes,spacing


def bytes_to_rgb(color):
    return tuple(bytes.fromhex(COLORS[color][1:]))


def annotate(image,field,key,spacing,scale,cfg):
    draw=ImageDraw.Draw(image)
    w,h=image.size
    ink=cfg["ink"]
    def position(anchor,width,height):
        return (w-width-5 if "right" in anchor else 5,h-height-5 if "Bottom" in anchor else 5)
    if cfg["bar"]:
        if not spacing:
            raise ValueError("Set pixel spacing before adding a scale bar.")
        width=round(cfg["length"]*scale/spacing[-1])
        height=cfg["thickness"]
        if width<1 or width>w-10 or height>h-10:
            raise ValueError("Scale bar does not fit. Change its length or thickness.")
        x,y=position(cfg["bar_position"],width,height)
        draw.rectangle((x,y,x+width-1,y+height-1),fill=ink)
    if cfg["label"]:
        text=cfg["label"]
        for token,value in zip(("condition","animal","image","region","stain"),(*field.key,key)):
            text=text.replace("{"+token+"}",str(value))
        try:
            font=ImageFont.truetype("arial.ttf",cfg["size"])
        except OSError:
            font=ImageFont.load_default(size=cfg["size"])
        left,top,right,bottom=draw.textbbox((0,0),text,font=font)
        if right-left>w-10 or bottom-top>h-10:
            raise ValueError(f"Label '{text}' does not fit. Choose smaller text or a larger tile.")
        x,y=position(cfg["label_position"],right-left,bottom-top)
        draw.text((x-left,y-top),text,font=font,fill=ink)
    return image


def write_ome(path,planes,spacing,cfg):
    import tifffile
    def rgba(spec):
        return int.from_bytes(bytes((*bytes_to_rgb(spec["color"]),255)),"big",signed=True)
    meta=dict(axes="CYX",Channel=dict(Name=list(cfg["channels"]),
                                     Color=[rgba(s) for s in cfg["channels"].values()]))
    if spacing:
        meta.update(PhysicalSizeX=spacing[-1],PhysicalSizeY=spacing[-2],
                    PhysicalSizeXUnit="µm",PhysicalSizeYUnit="µm")
    data=np.stack(planes)
    if data.dtype==np.float64:
        data=data.astype(np.float32)
    tifffile.imwrite(path,data,ome=True,photometric="minisblack",metadata=meta)


def export(fields,cfg,target):
    """Publish a complete, new presentation folder. Never merge into existing data."""
    target=Path(target)
    if target.exists():
        raise FileExistsError("Choose a new folder name.")
    size=cfg["cell"]
    order=cfg["order"]
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        stage=Path(scratch)/"images"
        stage.mkdir()
        rows=[]
        group=cfg["group"]
        for i,field in enumerate(fields):
            images,planes,spacing=projections(field,cfg)
            folder=stage/f"Field-{i+1:03d}"
            folder.mkdir()
            if cfg["ome"]:
                write_ome(folder/"Composite.ome.tif",planes,spacing,cfg)
            tiles=[]
            for key in sorted(images,key=lambda k:order.index(k) if k in order else len(order)):
                name=re.sub(r'[^\w .+-]',"_",key).strip(". ")
                if not name or name.split(".")[0].upper() in {"CON","PRN","AUX","NUL"}:
                    name=f"Channel-{list(images).index(key)+1}"
                img=Image.fromarray(images[key])
                with (folder/(name+".png")).open("xb") as f:
                    img.save(f,format="PNG")
                if cfg["individual"]:
                    with (folder/(name+"_annotated.png")).open("xb") as f:
                        annotate(img.copy(),field,key,spacing,1,cfg).save(f,format="PNG")
                if cfg["tile"]:
                    ratio=size/max(img.size)
                    cell=img.resize(tuple(max(1,round(n*ratio)) for n in img.size),Image.Resampling.LANCZOS)
                    if cfg["annotate"]:
                        annotate(cell,field,key,spacing,cell.width/img.width,cfg)
                    tiles.append(cell)
            if tiles:
                rows.append((field.key,tiles))
        if rows:
            rows.sort(key=lambda r:r[0][:2] if group=="Condition" else (r[0][1],r[0][0]))
            width=size*len(rows[0][1])
            sheet=Image.new("RGB",(width,len(rows)*(size+26)))
            draw=ImageDraw.Draw(sheet)
            for i,(key,tiles) in enumerate(rows):
                y=i*(size+26)
                draw.text((4,y+4),"  /  ".join(map(str,key)),fill="white")
                for j,cell in enumerate(tiles):
                    sheet.paste(cell,(j*size+(size-cell.width)//2,y+26+(size-cell.height)//2))
            sheet.save(stage/f"Presentation_Overview_{group}.png")
        (stage/"settings.json").write_text(json.dumps(dict(settings=cfg,fields=[f.key for f in fields]),
                                                       indent=2,default=str),encoding="utf8")
        if target.exists():
            raise FileExistsError("Choose a new folder name.")
        stage.rename(target)
    return target
