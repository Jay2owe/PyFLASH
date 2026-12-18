"""Bounded, desktop-only reuse of pure intermediate stages."""
from collections import OrderedDict
from contextvars import ContextVar
from copy import deepcopy
from hashlib import blake2b
from concurrent.futures import CancelledError
import numpy as np

active = ContextVar("imaging_execution", default=None)


def signature(value):
    if isinstance(value,np.ndarray):
        a=np.ascontiguousarray(value)
        return (a.shape,a.dtype.str,blake2b(a.view(np.uint8),digest_size=20).digest())
    if isinstance(value,dict):
        return tuple((key,signature(v)) for key,v in sorted(value.items()))
    if isinstance(value,(list,tuple)):
        return tuple(map(signature,value))
    if hasattr(value,"to_dict"):
        return signature(value.to_dict())
    return (type(value).__name__,repr(value))


class StageCache:
    def __init__(self,limit=128*1024**2):
        self.limit=limit
        self.used=0
        self.entries=OrderedDict()
        self.hits={"filter":0,"labels":0}

    def get(self,stage,key):
        pair=(stage,key)
        if pair in self.entries:
            self.entries.move_to_end(pair)
            self.hits[stage]+=1
            return self.entries[pair][0]

    def put(self,stage,key,value):
        size=value.nbytes if stage=="filter" else value[0].nbytes
        if size>self.limit:
            return
        pair=(stage,key)
        if pair in self.entries:
            self.used-=self.entries.pop(pair)[1]
        while self.used+size>self.limit:
            self.used-=self.entries.popitem(last=False)[1][1]
        self.entries[pair]=(value,size)
        self.used+=size

    def filtered(self,macro,channels,detection):
        if not macro.steps:
            return macro.run(channels[detection],channels=channels)
        recipe=macro.to_dict(resolved=True)
        inputs={detection:channels[detection]}
        def include(steps):
            for step in steps:
                if "branch" in step:
                    name=step["channel"]
                    if name in channels:
                        inputs[name]=channels[name]
                    include(step["branch"]["steps"])
        include(recipe["steps"])
        key=signature((detection,recipe,inputs))
        image=self.get("filter",key)
        if image is None:
            image=macro.run(channels[detection],channels=channels)
            self.put("filter",key,image.copy())
        return image.copy()

    def segment(self,engine,image,method,spacing,raw,filters):
        # Local model files may change without their path changing.
        if filters.get("model_folder"):
            return engine.segment(image,method=method,spacing_um=spacing,intensity=raw,**filters)
        key=signature((image,method,spacing,filters))
        cached=self.get("labels",key)
        if cached is None:
            result=engine.segment(image,method=method,spacing_um=spacing,intensity=raw,**filters)
            self.put("labels",key,(result.labels.copy(),deepcopy(result.settings)))
            return result
        labels,settings=cached
        result=engine.measure_objects(labels,raw,spacing_um=spacing)
        result.settings.update(deepcopy(settings))
        return result


class Execution:
    def __init__(self,cache,stop):
        self.cache=cache
        self.stop=stop
        self.progress=("Preparing images",0,0)

    def update(self,message,done=0,total=0):
        if self.stop.is_set():
            raise CancelledError("Measurement stopped. No partial results were applied.")
        self.progress=(message,done,total)

    def run(self,project):
        token=active.set(self)
        try:
            from ObjectSegmentation.models import model_progress
            from MacroBuilder.progress import watching
            with watching(self.update), model_progress(lambda text:self.update(text,*self.progress[1:])):
                result=project.run()
            self.update("Finishing")
            return result
        finally:
            active.reset(token)


def report(message,done=0,total=0):
    session=active.get()
    if session:
        session.update(message,done,total)
