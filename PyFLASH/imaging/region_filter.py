"""FLASH region membership for whole objects after detection."""
import numpy as np


def split_region(mask,centroid):
    """Keep slice limits before detection and apply planar regions afterwards."""
    if mask is None or not centroid:
        return mask,None
    if mask.ndim==2:
        return None,mask
    active=mask.any(axis=(1,2))
    area=mask[active][0]
    if not np.all(mask[active]==area):
        raise ValueError("Centroid filtering needs the same region on every included plane. "
                         "Turn it off to use a different mask per plane.")
    return (None if active.all() else active[:,None,None]),area


def retain_centers(result,area):
    """Filter a new detector result in place, preserving IDs and full voxel measurements."""
    if area is None:
        return
    table=result.measurements
    if not table.empty:
        y,x=np.floor(table[["Y","X"]].to_numpy()+.5).astype(int).T
        keep=area[y,x]
        if not keep.all():
            result.measurements=table.loc[keep].reset_index(drop=True)
            result.labels=np.where(np.isin(result.labels,result.measurements.Label),result.labels,0)
    result.settings=dict(result.settings,region_filter="rounded_xy_centroid")
