"""Two reproducible synthetic microscopy views. Run in a new output folder."""
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pandas as pd
from PIL import Image
from PyFLASH.plotting import plot_images, plot_representative_images

def build_images(folder):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    batch = SimpleNamespace(name="Practice", image_fig_path=str(folder / "Images"),
                            representative_path=str(folder / "Selected"),
                            representative_image_markers=["DAPI"])
    rng = np.random.default_rng(7401)
    y, x = np.mgrid[:180, :240]
    rows, chosen = [], []
    for number, group in enumerate(["Control", "Treatment"]):
        animal = f"A{number+1}"
        signal = rng.poisson(5, x.shape).astype(float)
        for _ in range(18 + 11 * number):
            cx, cy = rng.uniform([12, 12], [228, 168])
            signal += rng.uniform(110, 225) * np.exp(-((x-cx)**2/42 + (y-cy)**2/72))
        path = folder / f"{animal}.png"
        Image.fromarray(np.clip(signal, 0, 255).astype("uint8")).save(path)
        fields = dict(Experiment=batch.name, Condition=group, AnimalName=animal, ROI="R1")
        rows.append(dict(**fields, Marker="DAPI", ImageName=animal, ImagePath=str(path), Extension=".png"))
        chosen.append(dict(**fields, SelectionGroup=group, RepresentativeMarkers="DAPI",
                           RepresentativeMarkerKey="dapi", SelectedAt="2026-01-01T00:00:00"))
    batch.images = pd.DataFrame(rows)
    batch.representative_images = pd.DataFrame(chosen)
    return batch

if __name__ == "__main__":
    batch = build_images("practice")
    for plot in [plot_images, plot_representative_images]:
        plot(batch, markers=["DAPI"], image_backend="pil", show=False, save=True,
             fast_loading=True, preview_max_dim=240, progress=False, **({"block_by": "all"} if plot is plot_representative_images else {}))
