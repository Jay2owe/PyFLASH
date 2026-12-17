"""Open one series and time point with an optional, isolated Bio-Formats reader."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np


def _read(path,folder,series,frame):
    try:
        import jpype
    except ImportError:
        raise ValueError('Install the reader with python -m pip install "MacroBuilder-imaging[bioformats]"') from None
    jar=Path(os.environ.get("BIOFORMATS_JAR",""))
    if jar.is_file():
        classpath=[str(jar.resolve())]
    else:
        roots=[Path(os.environ.get("FIJI_HOME",Path.home()/"Fiji.app")),
               Path("/Applications/Fiji.app"),Path("/opt/Fiji.app")]
        jars=next((root/"jars" for root in roots if (root/"jars"/"bio-formats").is_dir()),None)
        if not jars:
            raise ValueError("Set FIJI_HOME to Fiji.app or BIOFORMATS_JAR to bioformats_package.jar.")
        classpath=[str(jars/"*"),str(jars/"bio-formats"/"*")]
    jpype.startJVM("-Djava.awt.headless=true","-Xmx768m",classpath=classpath)
    reader=jpype.JClass("loci.formats.ImageReader")()
    tools=jpype.JClass("loci.formats.FormatTools")
    try:
        metadata=jpype.JClass("loci.formats.MetadataTools").createOMEXMLMetadata()
        reader.setMetadataStore(metadata)
        reader.setId(str(path))
        if series<0:
            shapes=[]
            names=[]
            for i in range(reader.getSeriesCount()):
                reader.setSeries(i)
                names.append(str(metadata.getImageName(i) or "").strip())
                shapes.append([reader.getSizeT(),reader.getSizeZ(),reader.getSizeC(),
                               reader.getSizeY(),reader.getSizeX()])
            if names==[path.name+" #1"]:
                names[0]=path.name
            (folder/"series.json").write_text(json.dumps([shapes,names]),encoding="utf8")
            return
        reader.setSeries(series)
        unit=jpype.JClass("ome.units.UNITS").MICROMETER
        spacing=[]
        for axis in "ZYX":
            length=getattr(metadata,"getPixelsPhysicalSize"+axis)(series)
            number=length.value(unit) if length is not None else None
            size=float(number.doubleValue()) if number is not None else 0
            spacing.append(size if np.isfinite(size) and size>0 else None)
        (folder/"spacing.json").write_text(json.dumps(spacing),encoding="utf8")
        if reader.isRGB():
            raise ValueError("Select separate grayscale channels instead of packed RGB.")
        if not 0<=frame<reader.getSizeT():
            raise ValueError("Time point outside the selected series.")
        kind=str(tools.getPixelTypeString(reader.getPixelType()))
        if kind not in ("uint8","int8","uint16","int16","uint32","int32","float","double"):
            raise ValueError(f"Unsupported pixel type {kind}")
        dtype=np.dtype("float32" if kind=="float" else kind).newbyteorder("<" if reader.isLittleEndian() else ">")
        shape=(reader.getSizeC(),reader.getSizeZ(),reader.getSizeY(),reader.getSizeX())
        data=np.lib.format.open_memmap(folder/"stack.npy",mode="w+",dtype=dtype.newbyteorder("="),shape=shape)
        for c in range(shape[0]):
            for z in range(shape[1]):
                plane=reader.openBytes(reader.getIndex(z,c,frame))
                data[c,z]=np.frombuffer(bytes(plane),dtype).reshape(shape[-2:])
        del data
    finally:
        reader.close()


def list_series(path):
    """Return TZCYX shapes and image titles from the same Bio-Formats session."""
    return read_container(path,with_names=True)


def read_container(path,series=-1,frame=0,*,with_spacing=False,with_names=False):
    """List series shapes as TZCYX, or load a selected CZYX array. Indices start at zero.

    With with_names=True, listing returns (shapes, series names) in reader order.
    """
    with TemporaryDirectory(prefix="macro-reader-") as tmp:
        folder=Path(tmp)
        proc=subprocess.run([sys.executable,str(Path(__file__).resolve()),str(Path(path).resolve()),
                             tmp,str(series),str(frame)],capture_output=True,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if proc.returncode:
            error=folder/"error.txt"
            raise ValueError(error.read_text(encoding="utf8") if error.exists() else "Bio-Formats failed to open the image.")
        if series<0:
            shapes,names=json.loads((folder/"series.json").read_text(encoding="utf8"))
            return (shapes,names) if with_names else shapes
        stack=np.load(folder/"stack.npy",allow_pickle=False)
        if with_spacing:
            return stack,tuple(json.loads((folder/"spacing.json").read_text(encoding="utf8")))
        return stack


if __name__=="__main__":
    folder=Path(sys.argv[2])
    try:
        _read(Path(sys.argv[1]),folder,int(sys.argv[3]),int(sys.argv[4]))
    except Exception as exc:
        (folder/"error.txt").write_text(str(exc),encoding="utf8")
        sys.exit(1)
