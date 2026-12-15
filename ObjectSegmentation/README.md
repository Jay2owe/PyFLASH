# ObjectSegmentation

Development package for measuring connected components and existing labels in grayscale images. It runs independently of PyFLASH and Fiji.

```python
import numpy as np
import ObjectSegmentation as seg

volume = np.zeros((5, 32, 32), dtype=np.uint16)
volume[1:4, 10:20, 12:22] = 100
objects = seg.objects_counter_3d_plus(volume, threshold=100, spacing_um=(2, .5, .5))
print(objects.count, objects.measurements["Volume (micron^3)"].tolist())
```

Expect one object of 150 cubic micrometres. For pre-labelled integer data call `measure_objects(labels, intensity)`. Input axes are ZYX or YX. Use `objects.labels`, `objects.centroids` and `objects.to_dataframe()` for measurements and `objects.save_labels("labels.tif")` for a new file. The counter currently covers connected components, size, XY edge filtering and basic measurements. Additional Counter+ filters require separate validation.
