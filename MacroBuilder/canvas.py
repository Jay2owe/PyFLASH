"""Interactive parallel filter lines and merge previews for the standalone builder."""
from qtpy import QtCore as C, QtGui as G, QtWidgets as W

from .commands import COMMANDS
from .editor import button, combo, note, row, source_label
from .macro import Macro, MERGES


def _chain(document, location):
    for i in location:
        document = document["steps"][i]["branch"]
    return document["steps"]


class _Card(W.QFrame):
    def __init__(self, diagram, key, title, detail, merge):
        super().__init__(diagram)
        self.canvas = diagram.canvas
        self.key = key
        self.merge = merge
        self.grouped = False
        self.start = None
        self.setObjectName("stepCard")
        self.setFocusPolicy(C.Qt.ClickFocus)
        self.setCursor(C.Qt.PointingHandCursor)
        hint = "Double-click to rename." if key[-1] == -1 else "Double-click to edit."
        self.setToolTip(title + "\n" + detail + "\n" + (hint if key != (-1,) else "") + " Right-click for actions.")
        self.setAccessibleName(title)
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(7, 4, 5, 4)
        layout.setSpacing(1)
        first = W.QHBoxLayout()
        first.setSpacing(2)
        label = W.QLabel(title)
        label.setTextFormat(C.Qt.PlainText)
        label.setStyleSheet("font-weight:600;color:#37474f;background:transparent;")
        label.setAttribute(C.Qt.WA_TransparentForMouseEvents)
        first.addWidget(label, 1)
        if key != (-1,):
            delete = button("\u00d7", lambda: self.canvas.remove(key))
            delete.setAccessibleName("Delete " + title)
            delete.setToolTip("Delete branch and merge" if merge or key[-1] == -1 else "Delete step")
            delete.setFixedSize(19, 19)
            delete.setStyleSheet("QPushButton{border:none;background:transparent;padding:0;color:#77504c;}"
                                "QPushButton:hover{background:#f6dad5;}")
            first.addWidget(delete)
        layout.addLayout(first)
        detail_label = W.QLabel(detail)
        detail_label.setTextFormat(C.Qt.PlainText)
        detail_label.setStyleSheet("color:#56646a;background:transparent;")
        detail_label.setAttribute(C.Qt.WA_TransparentForMouseEvents)
        layout.addWidget(detail_label)
        self.lines = ((label, title, 40), (detail_label, detail, 17))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for widget, text, padding in self.lines:
            widget.setText(widget.fontMetrics().elidedText(text, C.Qt.ElideRight, self.width()-padding))

    def highlight(self, active):
        color, border = ("#e8f2ff", "#4678c8") if active else (
            ("#e5f3ef", "#8db8a7") if self.merge else
            ("#edf2f6", "#a6b7c4") if self.key[-1] == -1 else ("white", "#c7cdcf"))
        self.setStyleSheet(f"QFrame#stepCard{{background:{color};border:2px solid {border};border-radius:5px;}}")

    def mousePressEvent(self, event):
        self.canvas.select(self.key)
        if event.button()==C.Qt.LeftButton and self.key[-1]>=0 and not self.grouped:
            self.setFocus(C.Qt.MouseFocusReason)
            self.start = self.local_point(event)

    def mouseDoubleClickEvent(self, event):
        if event.button()==C.Qt.LeftButton:
            self.cancel_drag()
            self.canvas.edit(self.key)

    @staticmethod
    def local_point(event):
        return event.position().toPoint() if hasattr(event,"position") else event.pos()

    def drag_target(self,event):
        point = self.local_point(event)
        if self.start is None or (point-self.start).manhattanLength()<W.QApplication.startDragDistance():
            return None
        diagram = self.parentWidget()
        pos = self.mapToParent(point)
        if not self.canvas.viewport().rect().contains(diagram.mapToParent(pos)):
            return None
        return diagram.destination(self.key,pos)

    def mouseMoveEvent(self,event):
        if self.start is None or not event.buttons() & C.Qt.LeftButton:
            return
        marker = self.parentWidget().marker
        target = self.drag_target(event)
        if target is None:
            marker.hide()
            return
        marker.setGeometry(target[1])
        marker.show()

    def cancel_drag(self):
        self.start = None
        self.parentWidget().marker.hide()

    def keyPressEvent(self,event):
        if event.key()==C.Qt.Key_Escape and self.start is not None:
            self.cancel_drag()
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self,event):
        if self.start is not None:
            self.cancel_drag()
        super().focusOutEvent(event)

    def mouseReleaseEvent(self,event):
        if event.button()==C.Qt.LeftButton and self.start is not None:
            target = self.drag_target(event)
            self.cancel_drag()
            if target is not None:
                self.canvas.drop(self.key,target[0])

    def contextMenuEvent(self, event):
        self.canvas.select(self.key)
        menu = W.QMenu(self)
        source = self.key[-1] == -1
        if self.key != (-1,):
            label = "Rename branch" if source else "Edit merge" if self.merge else "Edit parameters"
            menu.addAction(label, lambda: self.canvas.edit(self.key))
        menu.addAction("Preview to merge" if self.merge else "Preview to here", self.canvas.request_preview)
        if self.key != (-1,) and not self.grouped:
            menu.addSeparator()
            menu.addAction("Delete", lambda: self.canvas.remove(self.key))
        menu.popup(event.globalPos())


class _Diagram(W.QWidget):
    def __init__(self, canvas):
        super().__init__()
        self.canvas = canvas
        self.cards = {}
        self.edges = []
        self.columns = 0
        self.setStyleSheet("background:#fafafa;")
        self.line(canvas.editor.recipe, ())
        self.widgets = [(child, child.x()//210) for child in self.children() if isinstance(child, W.QWidget)]
        self.setMinimumHeight(max(child.geometry().bottom() for child, _ in self.widgets)+8)
        self.marker = W.QFrame(self)
        self.marker.setAttribute(C.Qt.WA_TransparentForMouseEvents)
        self.marker.setStyleSheet("background:#2369b4;")
        self.marker.hide()
        self.fit(canvas.viewport().width())

    def destination(self, source, point):
        # Compute an insertion slot before removal. A combined merge has one
        # visible card but spans several adjacent recipe entries.
        for key,header in self.cards.items():
            if key[-1]!=-1 or not header.x()<=point.x()<header.x()+header.width():
                continue
            path = key[:-1]
            if path[:len(source)]==source:
                return None
            index = 0
            y = header.geometry().bottom()+6
            for loc,card in self.cards.items():
                if loc!=card.key or loc[:-1]!=path or loc[-1]<0:
                    continue
                rect = card.geometry()
                if point.y() < rect.top():
                    break
                if point.y() <= rect.bottom():
                    # On the same line move to the target card's original index.
                    if source[:-1]!=path or source[-1]>=index:
                        break
                index = loc[-1]+1
                y = rect.bottom()+6
            if source[:-1]==path:
                if source[-1]<index:
                    index -= 1
                if index==source[-1]:
                    return None
            return path+(index,), C.QRect(header.x(),y,header.width(),3)
        return None

    def fit(self, available):
        width = max(128, min(210, (available-2)//self.columns))
        self.setMinimumWidth(width*self.columns)
        for widget, column in self.widgets:
            widget.setGeometry(6+column*width, widget.y(), width-11, widget.height())
        self.update()

    def connect(self, a, b):
        self.edges.append((a, b))

    def card(self, key, title, detail, x, y, merge=False):
        widget = _Card(self, key, title, detail, merge)
        widget.setGeometry(x, y, 196, 48)
        self.cards[key] = widget
        return widget

    def line(self, recipe, location, incoming=None):
        x = self.columns*210+9
        self.columns += 1
        source = incoming.channel if incoming else "@input"
        title = incoming.branch_name if incoming and incoming.branch_name else f"Branch {self.columns}"
        label = "Parent input" if source == "@input" else source_label(source)
        if incoming is None:
            title = "Primary result"
        if incoming and not incoming.included:
            label = "Excluded"
        top = self.card(location+(-1,), title, "Primary channel" if not location else label, x, 9)
        prev = top
        i = 0
        while i < len(recipe.steps):
            step = recipe.steps[i]
            start = i
            y = prev.geometry().bottom()+16
            sources = [prev]
            if step.branch is not None:
                while (i+1 < len(recipe.steps) and not recipe.steps[i].node and
                       recipe.steps[i+1].branch is not None and recipe.steps[i+1].name==step.name):
                    i += 1
                position = 1
                active = []
                for offset in range(start,i+1):
                    entry = recipe.steps[offset]
                    other = self.line(entry.branch, location+(offset,), entry)
                    y = max(y, other.geometry().bottom()+16)
                    if entry.included:
                        if not active:
                            position = entry.primary_position
                        active.append(other)
                sources = active
                if position:
                    sources.insert(position-1,prev)
                title = step.name.title() if start != i else "Merge · " + step.name
                if len(sources)==1:
                    detail = "No active merge"
                elif position == 1:
                    detail = f"{len(sources)} inputs"
                elif position:
                    detail = f"Primary input #{position}"
                else:
                    detail = "Primary excluded"
            else:
                title = COMMANDS[step.name].title
                from .units import detail as parameter_text
                detail = parameter_text(step.params,self.canvas.editor.spacing) or "No parameters"
            if recipe.steps[i].node:
                detail = f"#{recipe.steps[i].node}   " + detail
            key = location+(i,)
            card = self.card(key, title, detail, x, y, step.branch is not None)
            if start != i:
                card.grouped = True
                card.findChild(W.QPushButton).hide()
                card.setToolTip("Double-click to choose inputs and order. Remove a branch from its header.")
                for offset in range(start,i):
                    self.cards[location+(offset,)] = card
            for source_widget in sources:
                self.connect(source_widget,card)
            prev = card
            i += 1
        add = button("+ Add step", lambda: self.canvas.add(location))
        add.setParent(self)
        add.setGeometry(x, prev.geometry().bottom()+16, 196, 28)
        add.setAccessibleName("Add step to " + top.accessibleName())
        self.connect(prev, add)
        return add

    def paintEvent(self, event):
        painter = G.QPainter(self)
        try:
            painter.setRenderHint(G.QPainter.Antialiasing)
            painter.setPen(G.QPen(G.QColor("#899ba4"), 1.6))
            for source, target in self.edges:
                a, b = source.geometry(), target.geometry()
                start = C.QPoint(a.center().x(), a.bottom())
                if a.x() == b.x():
                    end = C.QPoint(b.center().x(), b.top())
                    painter.drawLine(start, end)
                    dx, dy = 0, 1
                else:
                    elbow = C.QPoint(start.x(), b.center().y())
                    end = C.QPoint(b.right(), elbow.y())
                    painter.drawLine(start, elbow)
                    painter.drawLine(elbow, end)
                    dx, dy = -1, 0
                for side in (-4, 4):
                    painter.drawLine(end, end + C.QPoint(-dx*6+dy*side, -dy*6+dx*side))
        finally:
            painter.end()


class ChainCanvas(W.QScrollArea):
    previewRequested = C.Signal()
    pointChanged = C.Signal()

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.key = (-1,)
        self.setWidgetResizable(True)
        self.setMinimumSize(210, 135)
        self.setFocusPolicy(C.Qt.StrongFocus)
        self.setStyleSheet("QScrollArea{background:#fafafa;border:1px solid #b4b4b4;}")
        self.diagram = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.diagram is not None:
            self.diagram.fit(self.viewport().width())

    def rebuild(self):
        old = self.takeWidget()
        if old is not None:
            old.hide()
            old.deleteLater()
        self.diagram = _Diagram(self)
        self.setWidget(self.diagram)
        self.select((len(self.editor.recipe.steps)-1,))

    def select(self, key):
        if key not in self.diagram.cards:
            return
        key = self.diagram.cards[key].key
        self.key = key
        with C.QSignalBlocker(self.editor.steps):
            self.editor.steps.setCurrentRow(key[0])
        for location, card in self.diagram.cards.items():
            card.highlight(location == key)
        self.ensureWidgetVisible(self.diagram.cards[key], 8, 8)
        self.pointChanged.emit()

    def request_preview(self):
        self.previewRequested.emit()

    def commit(self, document, key):
        try:
            recipe = Macro.from_dict(document)
            recipe.validate_graph()
        except ValueError as exc:
            self.editor.error.emit(str(exc))
            return
        self.editor.set_recipe(recipe)
        self.select(key)

    def parallel(self):
        document = self.editor.recipe.to_dict()
        location = self.key[:-1]
        steps = _chain(document, location)
        channel = self.editor.channel.currentData() or self.editor.channel.currentText() or "@input"
        operation = self.editor.merge.currentText()
        steps.append(dict(channel=channel, merge=operation, branch=Macro().to_dict()))
        self.commit(document, location+(len(steps)-1, -1))

    def add(self, location=None):
        if location is None:
            location = self.key[:-1]
        try:
            step = Macro().then(self.editor.command.currentData(),
                                **self.editor.pixel_values())
        except (ValueError, TypeError) as exc:
            self.editor.error.emit(str(exc))
            return
        document = self.editor.recipe.to_dict()
        steps = _chain(document, location)
        steps.append(step.to_dict()["steps"][0])
        self.commit(document, location+(len(steps)-1,))

    def remove(self, key=None):
        key = self.key if key is None else key
        if key == (-1,):
            return
        if key[-1] >= 0 and self.diagram.cards[key].grouped:
            self.editor.error.emit("Select the branch header to remove that branch.")
            return
        if key[-1] == -1:
            key = key[:-1]
        document = self.editor.recipe.to_dict()
        _chain(document, key[:-1]).pop(key[-1])
        self.commit(document, key[:-1]+(key[-1]-1,))

    def move(self, delta):
        index = self.key[-1]
        if self.diagram.cards[self.key].grouped:
            self.edit(self.key)
            return
        if index < 0:
            return
        n = len(_chain(self.editor.recipe.to_dict(), self.key[:-1]))
        if 0 <= index+delta < n:
            target = self.key[:-1]+(index+delta,)
            card = self.diagram.cards[target]
            if card.grouped:
                # Jump over the whole merge, never between its inputs.
                keys = [key for key,node in self.diagram.cards.items() if node is card]
                target = max(keys) if delta>0 else min(keys)
            self.drop(self.key,target)

    def drop(self, source, target):
        if source[-1] < 0 or target[:-1][:len(source)] == source:
            self.editor.error.emit("A merge cannot move into its own branch.")
            return
        document = self.editor.recipe.to_dict()
        origin = _chain(document, source[:-1])
        dest = _chain(document, target[:-1])
        step = origin.pop(source[-1])
        index = max(0, target[-1])
        dest.insert(index, step)
        path = target[:-1]
        level = len(source)-1
        if len(path) > level and path[:level] == source[:-1] and path[level] > source[-1]:
            path = path[:level]+(path[level]-1,)+path[level+1:]
        self.commit(document, path+(index,))

    def edit(self, key):
        self.select(key)
        if key == (-1,):
            return
        document = self.editor.recipe.to_dict()
        if key[-1] < 0:
            parent = _chain(document, key[:-2])[key[-2]]
            name, ok = W.QInputDialog.getText(self, "Rename branch", "Branch name",
                                             text=parent.get("branch_name", ""))
            if ok:
                parent["branch_name"] = name.strip()
                self.commit(document, key)
            return
        step = _chain(document, key[:-1])[key[-1]]
        if "merge" in step:
            self.edit_merge(document, key, step)
        else:
            self.editor.show_parameters(step["command"], step["parameters"])

    def edit_merge(self, document, key, step):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Edit merge")
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(note("Select a branch to change its source. The operation applies to all inputs listed below."))
        channel = combo([])
        for i in range(self.editor.channel.count()):
            item = self.editor.channel
            label = "Original image" if item.itemText(i) == "@input" else item.itemText(i)
            channel.addItem(label, item.itemData(i) or item.itemText(i))
        if channel.findData(step["channel"]) < 0:
            channel.addItem(source_label(step["channel"]), step["channel"])
        channel.setCurrentIndex(channel.findData(step["channel"]))
        operation = combo(MERGES)
        operation.setCurrentText(step["merge"])
        layout.addWidget(row(channel, operation))
        # A chain of adjacent like operations represents an ordered multi-input merge.
        chain = _chain(document, key[:-1])
        start = end = key[-1]
        while start and chain[start-1].get("merge") == step["merge"] and "node" not in chain[start-1]:
            start -= 1
        while end+1 < len(chain) and chain[end+1].get("merge") == step["merge"] and "node" not in chain[end]:
            end += 1
        group = chain[start:end+1]
        from .merge_inputs import MergeInputs
        inputs = MergeInputs(group, operation, channel, key[-1]-start)
        layout.addWidget(inputs)
        apply = button("Apply merge", dialog.accept, True)
        inputs.validity.connect(apply.setEnabled)
        inputs.refresh()
        layout.addWidget(row(button("Cancel", dialog.reject), apply))
        if dialog.exec():
            chain[start:end+1] = inputs.entries()
            self.commit(document, key[:-1]+(end,))

    def replace(self):
        if self.key[-1] < 0:
            return
        document = self.editor.recipe.to_dict()
        step = _chain(document, self.key[:-1])[self.key[-1]]
        if "merge" in step:
            self.edit_merge(document, self.key, step)
        else:
            try:
                values=self.editor.pixel_values()
            except ValueError as exc:
                self.editor.error.emit(str(exc))
                return
            step.update(command=self.editor.command.currentData(),parameters=values)
            self.commit(document, self.key)
