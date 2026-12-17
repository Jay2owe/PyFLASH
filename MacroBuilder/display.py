"""Linked source and filtered previews. Display limits never alter image values."""
import numpy as np
from qtpy import QtCore as C, QtGui as G, QtWidgets as W

from .editor import button, heading, row


def read_luts(path):
    """Read ImageJ lookup tables or a TIFF palette without loading image pixels."""
    if not path or str(path).lower().split(".")[-1] not in ("tif", "tiff"):
        return []
    import tifffile
    with tifffile.TiffFile(path) as tif:
        palettes = (tif.imagej_metadata or {}).get("LUTs", [])
        if not len(palettes) and tif.pages[0].colormap is not None:
            palettes = [tif.pages[0].colormap]
        if np.shape(palettes) == (3, 256):
            palettes = [palettes]
        tables = []
        for palette in palettes:
            palette = np.asarray(palette)
            if palette.shape[0] != 3 or palette.ndim != 2:
                continue
            values = palette[:, np.linspace(0, palette.shape[1]-1, 256).astype(int)]
            if values.max() > 255:
                values = values/257
            tables.append(np.asarray(values.T, dtype=np.uint8))
        return tables


def paint_image(view, image, index, limits, palette):
    if image is None:
        view.clear()
        return
    plane = np.asarray(image if image.ndim == 2 else image[index], dtype=float)
    frame = plane_pixmap(plane, limits, palette)
    view.setPixmap(frame.scaled(view.size(), C.Qt.KeepAspectRatio, C.Qt.SmoothTransformation))


def plane_pixmap(plane, limits, palette):
    lo, hi = limits or (plane.min(), plane.max())
    pixels = np.ascontiguousarray(np.clip((plane-lo)*255/(hi-lo or 1), 0, 255), dtype=np.uint8)
    if hi == lo and plane.flat[0] > 0:
        pixels.fill(255)
    fmt = G.QImage.Format_Grayscale8
    if palette is not None:
        pixels = np.ascontiguousarray(palette[pixels])
        fmt = G.QImage.Format_RGB888
    frame = G.QImage(pixels.data, pixels.shape[1], pixels.shape[0], pixels.strides[0], fmt).copy()
    return G.QPixmap.fromImage(frame)


class Histogram(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(48)
        self.setMaximumHeight(80)
        self.values = []
        self.window = (0., 1.)

    def paintEvent(self, event):
        painter = G.QPainter(self)
        try:
            painter.fillRect(self.rect(), G.QColor("#fdfdfd"))
            w, h = self.width()-1, self.height()-1
            painter.setPen(G.QPen(G.QColor("#738997"), max(1., w/256)))
            for i, value in enumerate(self.values):
                x = round(w*i/255)
                painter.drawLine(x, h, x, round(h*(1-value)))
            painter.setPen(G.QPen(G.QColor("#31729b"), 2))
            x1, x2 = [round(x*w) for x in self.window]
            painter.drawLine(0, h, x1, h)
            painter.drawLine(x1, h, x2, 0)
            painter.drawLine(x2, 0, w, 0)
        finally:
            painter.end()


class Limits(W.QGroupBox):
    def __init__(self, studio, source):
        super().__init__(("Source" if source else "Preview")+" brightness/contrast")
        self.studio = studio
        self.source = source
        layout = W.QVBoxLayout(self)
        self.histogram = Histogram()
        layout.addWidget(self.histogram, 1)
        grid = W.QGridLayout()
        layout.addLayout(grid)
        self.controls = []
        for i, name in enumerate(("Minimum", "Maximum", "Brightness", "Contrast")):
            slider = W.QSlider(C.Qt.Horizontal)
            slider.setRange(0, 10000)
            slider.setAccessibleName(self.title()+" "+name)
            spin = W.QDoubleSpinBox()
            spin.setDecimals(5)
            spin.setKeyboardTracking(False)
            spin.setAccessibleName(slider.accessibleName())
            grid.addWidget(W.QLabel(name), i, 0)
            grid.addWidget(slider, i, 1)
            grid.addWidget(spin, i, 2)
            grid.setColumnStretch(1, 1)
            slider.valueChanged.connect(lambda value, k=i: self.adjust(k, self.value(k, value)))
            spin.valueChanged.connect(lambda value, k=i: self.adjust(k, value))
            self.controls.append((slider, spin))
        layout.addWidget(row(button("Auto", self.auto), button("Reset", lambda: self.set_domain(self.plane_range))))

    def value(self, key, index):
        a, b = self.domain
        return (0 if key == 3 else a)+(b-a)*index/10000

    def refresh(self):
        data = self.studio.input if self.source else self.studio.output
        self.setEnabled(data is not None)
        if data is None:
            self.values = None
            self.histogram.values = []
            self.histogram.update()
            return
        plane = data if data.ndim == 2 else data[self.studio.slice.value()-1]
        self.values = plane if np.isfinite(plane).all() else plane[np.isfinite(plane)]
        if self.values.size:
            a, b = float(self.values.min()), float(self.values.max())
            self.plane_range = (a, b if b > a else a+1.)
        else:
            self.plane_range = (0., 255.)
        limits = self.studio.source_range if self.source else self.studio.display_range
        self.set_domain(limits or self.plane_range)

    def set_domain(self, limits):
        # Retain the chosen window when scrolling, even on a much darker slice.
        a, b = self.plane_range
        self.domain = min(a, limits[0]), max(b, limits[1])
        counts = self.bins(self.domain)
        self.histogram.values = counts/max(1, counts.max())
        self.update_limits(*limits)

    def bins(self, domain):
        a, b = domain
        values = np.asarray(self.values, dtype=float).ravel()
        indices = np.floor((values-a)/(b-a)*256).astype(np.intp)
        return np.bincount(indices.clip(0,255), minlength=256)

    def adjust(self, key, value):
        a, b = self.domain
        lo, hi = self.limits
        gap = max(1e-9, (b-a)/10000)
        if key == 0:
            lo = min(value, hi-gap)
        elif key == 1:
            hi = max(value, lo+gap)
        else:
            center = value if key == 2 else (lo+hi)/2
            width = hi-lo if key == 2 else max(gap, value)
            lo, hi = center-width/2, center+width/2
            if lo < a:
                lo, hi = a, a+width
            if hi > b:
                lo, hi = b-width, b
        self.update_limits(lo, hi)

    def update_limits(self, lo, hi):
        a, b = self.domain
        lo, hi = max(lo, a), min(hi, b)
        if lo >= hi:
            lo, hi = self.domain
        self.limits = lo, hi
        for i, (value, (slider, spin)) in enumerate(zip((lo, hi, (lo+hi)/2, hi-lo), self.controls)):
            start = 0 if i == 3 else a
            with C.QSignalBlocker(slider), C.QSignalBlocker(spin):
                spin.setRange(start, start+b-a)
                spin.setSingleStep((b-a)/100)
                spin.setValue(value)
                slider.setValue(round((value-start)*10000/(b-a)))
        self.histogram.window = ((lo-a)/(b-a), (hi-a)/(b-a))
        self.histogram.update()
        if self.source:
            self.studio.source_range = self.limits
        else:
            self.studio.display_range = self.limits
        self.studio.draw()

    def auto(self):
        # Fiji MinMaxControlPanel takes the outer edges of the retained bins.
        a, b = self.plane_range
        if not self.values.size:
            self.set_domain(self.plane_range)
            return
        self.domain = self.plane_range
        counts = self.bins(self.domain)
        self.histogram.values = counts/max(1, counts.max())
        drop = int(self.values.size*.0035)
        cumulative = counts.cumsum()
        low = cumulative.searchsorted(drop,side="right")
        high = cumulative.searchsorted(self.values.size-drop,side="left")+1
        self.update_limits(a+low/256*(b-a), a+high/256*(b-a))


class DisplayDialog(W.QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.setWindowTitle("Preview Brightness/Contrast")
        self.resize(440, 595)
        layout = W.QVBoxLayout(self)
        self.source = Limits(studio, True)
        self.result = Limits(studio, False)
        layout.addWidget(self.source)
        layout.addWidget(self.result)
        layout.addWidget(button("Close", self.hide))
        studio.slice.valueChanged.connect(self.slice_changed)

    def slice_changed(self):
        if self.isVisible():
            self.refresh()

    def refresh(self):
        self.setWindowTitle("Preview Brightness/Contrast - "+self.source.studio.depth.text())
        self.source.refresh()
        self.result.refresh()


class LargeView(W.QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.setWindowTitle("Large view")
        self.resize(1100, 640)
        layout = W.QVBoxLayout(self)
        grid = W.QGridLayout()
        grid.setRowStretch(1, 1)
        layout.addLayout(grid, 1)
        self.raw, self.result = W.QLabel(), W.QLabel()
        for i, (title, view) in enumerate((("Source", self.raw), ("Preview", self.result))):
            grid.addWidget(heading(title), 0, i)
            grid.addWidget(view, 1, i)
            grid.setColumnStretch(i, 1)
            view.setStyleSheet("background:black;")
            view.setAlignment(C.Qt.AlignCenter)
            view.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
        self.slice = W.QSlider(C.Qt.Horizontal)
        self.slice.valueChanged.connect(studio.slice.setValue)
        self.depth = W.QLabel()
        self.lut = button("Grey LUT", studio.toggle_lut)
        layout.addWidget(row(self.depth, self.slice, button("Brightness/Contrast", studio.contrast),
                             self.lut, button("Close", self.hide)))

    def sync(self):
        with C.QSignalBlocker(self.slice):
            self.slice.setRange(1, self.studio.slice.maximum())
            self.slice.setValue(self.studio.slice.value())
        self.depth.setText(self.studio.depth.text())
        self.lut.setText(self.studio.lut.text())
        self.lut.setEnabled(self.studio.lut.isEnabled())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.studio.draw()
