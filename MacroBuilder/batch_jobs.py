"""Discovery and per-image execution for the standalone Run as Batch dialog."""
import csv
from dataclasses import dataclass
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
import tifffile

from .containers import read_container


DEFAULT_PATTERN = r"(?i).*\.(tif|tiff|png|jpg|jpeg|gif|bmp|ics|ids)"
REPORT = "Macro_Builder_Batch_Run.csv"
TIFF = (".tif", ".tiff")


@dataclass(frozen=True)
class Input:
    path: Path
    relative: Path
    index: int | None = None
    name: str = ""
    shape: tuple = ()

    @property
    def label(self):
        if self.index is None:
            return self.path.name
        return f"Series {self.index + 1}" + (f": {self.name}" if self.name else "")


def layout(series, *, preview=False):
    axes = "ZYX" if series.axes in ("QYX", "IYX") else series.axes
    if not preview and (not axes.endswith("YX") or set(axes) - set("TZCYX") or len(set(axes)) != len(axes)):
        raise ValueError(f"Expected grayscale channels, found {axes}.")
    sizes = dict(zip(axes, series.shape))
    return axes, tuple(sizes.get(axis, 1) for axis in "TZCYX")


def discover(path, container=False, pattern=DEFAULT_PATTERN, recursive=True, cancelled=lambda: False):
    path = Path(path).absolute()
    if container:
        if not path.is_file():
            raise ValueError("Choose a container file.")
        if path.suffix.lower() in TIFF:
            with tifffile.TiffFile(path) as tif:
                items = []
                for i, series in enumerate(tif.series):
                    if cancelled():
                        return []
                    _, shape = layout(series, preview=True)
                    items.append(Input(path, Path(path.name), i, series.name or "", shape))
                return items
        return [Input(path, Path(path.name), i, "", tuple(shape))
                for i, shape in enumerate(read_container(path))]
    if not path.is_dir():
        raise ValueError("Choose an input folder.")
    regex = re.compile(pattern)
    files = []
    for file in path.glob("**/*" if recursive else "*"):
        if cancelled():
            return []
        if regex.fullmatch(file.name) and file.is_file():
            files.append(Input(file, file.relative_to(path)))
    return sorted(files, key=lambda item: str(item.relative).casefold())


def frames(item):
    """Yield one CZYX frame at a time, reading only the requested series."""
    suffix = item.path.suffix.lower()
    index = item.index or 0
    if suffix in TIFF:
        with tifffile.TiffFile(item.path) as tif:
            if item.index is None and len(tif.series) != 1:
                raise ValueError("Use Container file to choose series.")
            series = tif.series[index]
            axes, shape = layout(series)
            order = [axes.index(axis) for axis in "TCZYX" if axis in axes]
            t, z, c, h, w = shape
            yield from series.asarray().transpose(order).reshape(t, c, z, h, w)
    elif suffix in (".png", ".bmp", ".gif", ".jpeg", ".jpg"):
        from PIL import Image
        with Image.open(item.path) as image:
            if image.mode not in ("L", "I", "I;16", "1", "F") or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Select a single grayscale image.")
            yield np.asarray(image)[None, None]
    else:
        if item.index is None:
            shapes = read_container(item.path)
            if len(shapes) != 1:
                raise ValueError("Use Container file to choose series.")
            shape = shapes[0]
        else:
            shape = item.shape
        for frame in range(shape[0]):
            yield read_container(item.path, index, frame)


def target(item, root):
    base = item.relative.stem
    if item.index is not None:
        base += f"_s{item.index + 1:03}"
        if item.name:
            base += "_" + re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", item.name)[:80]
    folder = root / item.relative.parent
    folder.mkdir(parents=True, exist_ok=True)
    base += "_MacroBuilder"
    path = folder / (base + ".tif")
    n = 2
    while path.exists():
        path = folder / f"{base}_{n}.tif"
        n += 1
    return path


def execute(items, recipe, output, primary, cancelled, progress):
    """Keep completed images and flush the Java-compatible report after each item."""
    root = Path(output).absolute()
    root.mkdir(parents=True, exist_ok=False)
    recipe.save(root / "recipe.json")
    (root / "recipe.py").write_text(recipe.to_python(), encoding="utf8")
    saved = failed = 0
    with (root / REPORT).open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow("source kind series_index series_name width height channels slices frames output status error".split())
        for i, item in enumerate(items):
            if cancelled():
                break
            progress(i, item.label)
            dimensions = [""] * 5
            path = error = ""
            status = "CANCELLED"
            try:
                results = []
                for stack in frames(item):
                    if cancelled():
                        break
                    channels = {f"C{n}": a[0] if len(a) == 1 else a
                                for n, a in enumerate(stack, 1)}
                    key = "C1" if primary == "@input" else primary
                    if key not in channels:
                        raise ValueError(f"Missing channel {key}")
                    results.append(recipe.run(channels[key], channels=channels))
                if not cancelled():
                    data = results[0] if len(results) == 1 else np.stack(results)
                    axes = ("T" if len(results) > 1 else "") + "ZYX"[-results[0].ndim:]
                    destination = target(item, root)
                    with TemporaryDirectory(dir=root) as tmp:
                        stage = Path(tmp) / "image.tif"
                        tifffile.imwrite(stage, data.astype(np.uint8) if data.dtype.kind == "b" else data,
                                         photometric="minisblack", metadata={"axes": axes})
                        if not cancelled():
                            stage.rename(destination)
                            path = destination
                            dimensions = [data.shape[-1], data.shape[-2], 1,
                                          dict(zip(axes, data.shape)).get("Z", 1), len(results)]
                            status = "SUCCESS"
                            saved += 1
            except Exception as exc:
                status, error = "FAILED", str(exc)
                failed += 1
            writer.writerow([item.path, "FILE" if item.index is None else "CONTAINER_SERIES",
                             "" if item.index is None else item.index, item.name,
                             *dimensions, path, status, error])
            stream.flush()
            if status != "CANCELLED":
                progress(i + 1, item.label)
    return saved, failed
