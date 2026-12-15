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


def block_test(a,b,*,roi=None,permutations=99,block=5,seed=0):
    """Shuffle equal XY tiles in channel B across a rectangular image, preserving Z."""
    from .metrics import _r
    if type(permutations)!=int or permutations<=0 or type(block)!=int or block<=0:
        raise ValueError("Use positive integer permutations and block side length")
    if roi is not None and not np.all(roi):
        raise ValueError("Block shuffling needs the whole rectangular image")
    h,w=a.shape[-2:]
    if h%block or w%block or (h//block)*(w//block)<2:
        raise ValueError("Choose a block side dividing both image axes with at least two blocks")
    rng=np.random.default_rng(seed)
    def tiles(data):
        return data.astype(float).reshape(-1,h//block,block,w//block,block).transpose(
            1,3,0,2,4).reshape((h//block)*(w//block),-1)
    x,y=tiles(a),tiles(b)
    score=_r(x.ravel(),y.ravel())
    p=np.nan
    if np.isfinite(score):
        hits=sum(_r(x.ravel(),rng.permutation(y).ravel())>=score for _ in range(permutations))
        p=(1+hits)/(1+permutations)
    return dict(BlockP=p,Permutations=permutations,BlockSize=block)
