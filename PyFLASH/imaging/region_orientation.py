"""Stage FLASH orientation decisions and keep every drawing in displayed coordinates."""
from copy import deepcopy

from qtpy import QtWidgets as W

from .editor import button, combo, note, row
from .measurement import orient


IDENTITY=(0,False,False)


def map_path(points,shape,old,new):
    """Undo the old display transform and apply the new one to pixel centres."""
    height,width=shape
    def rotate(x,y,h,w,turns):
        for _ in range(turns%4):
            x,y,h,w=h-1-y,x,w,h
        return x,y,h,w
    result=[]
    for x,y in points:
        h,w=(width,height) if old[0]%2 else (height,width)
        x,y,_,_=rotate(w-1-x if old[1] else x,h-1-y if old[2] else y,h,w,-old[0])
        x,y,h,w=rotate(x,y,height,width,new[0])
        result.append([w-1-x if new[1] else x,h-1-y if new[2] else y])
    return result


def side(field):
    return {"L":"LH","LEFT":"LH","LH":"LH","R":"RH","RIGHT":"RH","RH":"RH"}.get(
        field.hemisphere.strip().upper(),"")


def presets(history):
    while isinstance(history,dict):
        if "orientation_presets" in history:
            return {name:tuple(state) for name,state in history["orientation_presets"].items()}
        history=history.get("previous",history.get("before_review"))


class OrientationControls:
    def orientation_controls(self,box):
        self.presets=presets(self.w.provenance) or {}
        self.preset=combo(self.presets)
        self.preset.setAccessibleName("Orientation preset")
        self.preset.setMinimumContentsLength(10)
        self.repeat=button("Repeat last",lambda:self.set_orientation(self.last))
        self.apply_preset=button("Use preset",lambda:self.set_orientation(self.presets[self.preset.currentText()]))
        self.remove_preset=button("Delete preset",self.delete_preset)
        box.addWidget(row(button("Rotate left",lambda:self.rotate(-1)),
                          button("Rotate right",lambda:self.rotate(1)),
                          button("Flip horizontal",lambda:self.flip(1)),
                          button("Flip vertical",lambda:self.flip(2)),
                          button("Reset",lambda:self.set_orientation(IDENTITY))))
        box.addWidget(row(self.repeat,self.preset,self.apply_preset,
                          button("+ Save...",self.save_preset),self.remove_preset))
        self.same=button("All LH/RH images",lambda:self.broadcast("same"))
        self.mirror=button("All, mirror L↔R",lambda:self.broadcast("mirror"))
        self.only=button("This image",lambda:self.broadcast(None))
        box.addWidget(row(self.only,self.same,button("All images",lambda:self.broadcast("all")),self.mirror))
        self.orientation_status=note("")
        box.addWidget(self.orientation_status)
        self.reset_session()

    def reset_session(self):
        self.oriented=list(self.w.fields)
        self.states=[IDENTITY]*len(self.oriented)
        self.visited=set()
        self.rule=None
        self.last=None

    def rotate(self,delta):
        turns,x,y=self.states[self.i]
        self.set_orientation(((turns+delta)%4,x,y))

    def flip(self,axis):
        state=list(self.states[self.i])
        state[axis]=not state[axis]
        self.set_orientation(tuple(state))

    def set_orientation(self,state):
        i=self.i
        old=self.states[i]
        if state!=old:
            field=self.w.fields[i]
            shape=next(iter(field.channels.values())).shape[-2:]
            self.oriented[i]=(field if state==IDENTITY else
                              orient(field,turns=-state[0],flip_x=state[1],flip_y=state[2]))
            for polygons,lines in self.drafts:
                for path in [*polygons[i],lines[i]]:
                    path[:]=map_path(path,shape,old,state)
            self.states[i]=state
        self.last=state
        self.refresh_orientation()
        self.render()
        self.canvas.fit()

    def refresh_orientation(self):
        hemi=side(self.w.fields[self.i])
        self.same.setText(f"All {hemi or 'LH/RH'} images")
        self.same.setEnabled(bool(hemi))
        self.mirror.setEnabled(bool(hemi))
        self.only.setEnabled(self.rule is not None)
        self.repeat.setEnabled(self.last is not None)
        for control in (self.preset,self.apply_preset,self.remove_preset):
            control.setEnabled(bool(self.presets))
        turns,x,y=self.states[self.i]
        text=f"Rotation {90*turns}° clockwise    Horizontal flip {'on' if x else 'off'}    Vertical flip {'on' if y else 'off'}"
        if self.rule:
            scope,source,_=self.rule
            target={"same":source+" images","all":"all images","mirror":"all images, mirror opposite side"}[scope]
            text+="    Next unseen fields: "+target
        self.orientation_status.setText(text)

    def broadcast(self,scope):
        self.rule=(scope,side(self.w.fields[self.i]),self.states[self.i]) if scope else None
        self.refresh_orientation()

    def visit_orientation(self):
        i=self.i
        if i not in self.visited and self.rule:
            scope,source,state=self.rule
            target=side(self.w.fields[i])
            if scope!="same" or source==target:
                if scope=="mirror" and target and target!=source:
                    state=(state[0],not state[1],state[2])
                self.set_orientation(state)
        self.visited.add(i)
        self.refresh_orientation()

    def save_preset(self):
        name,ok=W.QInputDialog.getText(self,"Save orientation preset","Preset name")
        if not ok:
            return
        name=name.strip()
        if not name or name.casefold() in {n.casefold() for n in self.presets}:
            self.error.setText("Use a new, nonempty preset name.")
            return
        self.presets[name]=self.states[self.i]
        self.preset.addItem(name)
        self.preset.setCurrentText(name)
        self.refresh_orientation()

    def delete_preset(self):
        name=self.preset.currentText()
        if W.QMessageBox.question(self,"Delete preset",f"Delete {name}?",W.QMessageBox.Yes|W.QMessageBox.No,
                                  W.QMessageBox.No)==W.QMessageBox.Yes:
            del self.presets[name]
            self.preset.removeItem(self.preset.currentIndex())
            self.refresh_orientation()

    def oriented_history(self,active):
        w=self.w
        changed=any(self.states[i]!=IDENTITY for i in active)
        if not changed and self.presets==(presets(w.provenance) or {}):
            return False
        sets=deepcopy(w.region_sets)
        landmarks=deepcopy(w.landmarks)
        lines=deepcopy(w.lines)
        polygons=deepcopy(w.polygons)
        changes=[]
        for i,state in enumerate(self.states):
            if state==IDENTITY or i not in active:
                continue
            field=w.fields[i]
            shape=next(iter(field.channels.values())).shape[-2:]
            paths=[lines.get(i,[]),polygons.get(i,[])]
            for group in sets.values():
                paths.extend([*group["polygons"][i],group["lines"][i]])
            paths.extend(group[i] for group in landmarks.values())
            for path in paths:
                path[:]=map_path(path,shape,IDENTITY,state)
            changes.append(dict(index=i,field=list(field.key),clockwise_degrees=90*state[0],
                                flip_horizontal=state[1],flip_vertical=state[2]))
        if changes or self.presets!=(presets(w.provenance) or {}):
            w.provenance=dict(previous=w.provenance,operation="Orient regions",orientations=changes,
                              orientation_presets=self.presets.copy())
        w.region_sets,w.landmarks,w.lines,w.polygons=sets,landmarks,lines,polygons
        return changed
