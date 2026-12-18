"""Headless execution on arrays and TIFFs."""
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import tifffile
from .macro import Macro, _array


def read_image(source):
    if isinstance(source,(str,Path)):
        with tifffile.TiffFile(source) as f:
            if len(f.series)!=1 or f.series[0].axes not in ("YX","ZYX","IYX","QYX"):
                raise ValueError("Select a single grayscale plane or depth stack")
            source=f.series[0].asarray()
    return _array(source)


def run_pipeline(source,recipe,*,channels=None,output=None,until=None,progress=None):
    """Return one processed array or a mapping. Export a new folder atomically."""
    if not isinstance(recipe,Macro):
        path=Path(recipe)
        recipe=Macro.from_imagej(path.read_text(encoding="utf-8-sig")) if path.suffix.lower()==".ijm" else Macro.load(path)
    if output is not None:
        output=Path(output)
        if output.exists():
            raise FileExistsError(output)
        if until is not None:
            raise ValueError("Only full recipes can be exported")
    batch=isinstance(source,dict)
    sources=source if batch else {"image":source}
    if not sources:
        raise ValueError("Supply an image")
    result={}
    from .progress import report
    for name,raw in sources.items():
        report("Processing "+name,len(result),len(sources))
        if not isinstance(name,str) or not name or Path(name).name!=name or "/" in name or "\\" in name or ":" in name:
            raise ValueError("Use simple image names")
        mapping=(channels or {}).get(name,{}) if batch else (channels or {})
        result[name]=recipe.run(read_image(raw),channels={k:read_image(v) for k,v in mapping.items()},until=until)
        if progress is not None:
            progress(len(result),len(sources))
    if output is not None:
        output.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as temp:
            folder=Path(temp)/"processed"
            folder.mkdir()
            for i,(name,data) in enumerate(result.items(),1):
                report("Writing "+name,i-1,len(result))
                tifffile.imwrite(folder/f"{i:04}-{name}.tif",data.astype(np.uint8) if data.dtype.kind=="b" else data,
                                 photometric="minisblack",metadata={"axes":"ZYX"[-data.ndim:]})
            recipe.save(folder/"recipe.json")
            (folder/"recipe.py").write_text(recipe.to_python(),encoding="utf8")
            report("Finishing export",len(result),len(result))
            folder.rename(output)
    return result if batch else result["image"]
