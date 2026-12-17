"""Shared image, series and frame selection for the launcher and filter editor."""
from pathlib import Path

import numpy as np
import tifffile
from qtpy import QtWidgets as W

from .batch import read_image


CONTAINERS=".lif .czi .nd2 .oib .oif .lsm .zvi .ome .ims .vsi .lei .mvd2 .mrxs .svs .scn".split()
RASTER=(".png",".jpg",".jpeg",".gif",".bmp")
EXTENSIONS=(".tif",".tiff",*RASTER,*CONTAINERS,".ics",".ids")
FILTER="Images ("+" ".join("*"+ext for ext in EXTENSIONS)+")"


class ImageSelection:
    def select_image(self,path):
        self.source_spacing=None
        path=Path(path)
        suffix=path.suffix.lower()
        if suffix in RASTER:
            from .batch_jobs import Input,frames
            stack=next(frames(Input(path,Path(path.name))))
            return read_image(stack[0,0]),{},path.name
        if suffix in CONTAINERS or suffix in (".ics",".ids"):
            selected=self.read_series(path)
            if selected is None:
                return
            channels,name=selected
            return channels["C1"],channels,name
        return self.read_tiff(path)

    def read_series(self,path):
        from .containers import read_container,list_series
        shapes,names=list_series(path)
        ix=0
        if len(shapes)>1:
            choices=[f"{i+1}   {names[i]}   {x} × {y}   C {c}   Z {z}   T {t}" for i,(t,z,c,y,x) in enumerate(shapes)]
            choice,ok=W.QInputDialog.getItem(self,"Select image","Series",choices,0,False)
            if not ok:
                return
            ix=choices.index(choice)
        frame=1
        if shapes[ix][0]>1:
            frame,ok=W.QInputDialog.getInt(self,"Select time point","Frame",1,1,shapes[ix][0])
            if not ok:
                return
        stack,self.source_spacing=read_container(path,ix,frame-1,with_spacing=True)
        channels={f"C{i}":read_image(a[0] if len(a)==1 else a) for i,a in enumerate(stack,1)}
        title=names[ix] or path.name
        if title!=path.name and not title.startswith(path.name+" #"):
            title=f"{path.name}   {title}"
        return channels,f"{title}   Series {ix+1}   T {frame}"

    def read_tiff(self,path):
        name=path.name
        channels={}
        with tifffile.TiffFile(path) as tif:
            index=0
            series=tif.series[0]
            if len(tif.series)>1:
                items=[f"{i+1}   {s.name}   {s.shape}" for i,s in enumerate(tif.series)]
                choice,ok=W.QInputDialog.getItem(self,"Select image","Series",items,0,False)
                if not ok:
                    return
                index=items.index(choice)
                series=tif.series[index]
                name+=f" / {items.index(choice)+1}"
            axes=series.axes
            if "T" in axes:
                t=axes.index("T")
                frame,ok=W.QInputDialog.getInt(self,"Select time point","Frame",1,1,series.shape[t])
                if not ok:
                    return
                name+=f"   T {frame}"
                pixels=np.take(series.asarray(),frame-1,axis=t)
                axes=axes.replace("T","")
            else:
                pixels=series.asarray()
            if axes in ("CYX","CZYX","ZCYX"):
                data=np.moveaxis(pixels,axes.index("C"),0)
                channels={f"C{i}":read_image(a) for i,a in enumerate(data,1)}
                array=channels["C1"]
            elif axes in ("YX","ZYX","QYX","IYX"):
                array=read_image(pixels)
            else:
                raise ValueError(f"Choose a grayscale TIFF or channel stack. Found {axes}.")
        from .units import pixel_sizes
        self.source_spacing=pixel_sizes(path,index)
        return array,channels,name
