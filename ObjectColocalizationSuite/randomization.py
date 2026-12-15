"""Seeded spatial null comparisons. No plotting or file side effects."""
import numpy as np
import pandas as pd


def randomize(a,b,*,roi,iterations=99,seed=0,mode="objects",max_attempts=1000,**kwargs):
    """Test mean source overlap by rigidly relocating target objects within a region.

    Objects cannot overlap one another. In shift mode the whole target channel
    moves together, without wraparound. The upper tail includes ties.
    """
    from . import compare,_image
    if mode not in ("objects","shift") or type(iterations)!=int or iterations<1:
        raise ValueError("Use objects or shift with a positive iteration count")
    a,b=_image(a),_image(b)
    roi=np.asarray(roi)
    if roi.shape!=b.shape or roi.dtype.kind!="b" or not roi.any() or (b[~roi]!=0).any():
        raise ValueError("Provide a boolean region containing all target objects")
    if kwargs.keys()-{"spacing_um"}:
        raise ValueError("This comparison tests volume overlap only")
    rng=np.random.default_rng(seed)
    def score(target):
        obj=compare(a,target,roi=roi,territory=False,**kwargs).objects
        values=obj.loc[obj.Direction=="A to B","VolumeOverlap"]
        if not len(values):
            raise ValueError("At least one source object must be present")
        return float(values.mean())
    observed=score(b)
    labels=np.unique(b[b>0])
    if not len(labels):
        raise ValueError("Supply at least one target object")
    parts=[]
    for key in labels if mode=="objects" else [None]:
        coords=np.argwhere(b>0 if key is None else b==key)
        parts.append((coords-coords.min(axis=0),b[tuple(coords.T)]))
    samples=[]
    for _ in range(iterations):
        out=np.zeros_like(b)
        for idx in rng.permutation(len(parts)):
            coords,values=parts[idx]
            limit=np.array(b.shape)-coords.max(axis=0)
            for attempt in range(max_attempts):
                at=tuple((coords+rng.integers(0,limit)).T)
                if roi[at].all() and not out[at].any():
                    out[at]=values
                    break
            else:
                raise ValueError("Could not place all objects without collisions. No incomplete samples retained.")
        samples.append(score(out))
    return dict(observed=observed,expected=float(np.mean(samples)),
                p=(1+np.count_nonzero(np.asarray(samples)>=observed))/(1+iterations),
                samples=pd.DataFrame({"MeanOverlap":samples}),seed=seed,mode=mode)
