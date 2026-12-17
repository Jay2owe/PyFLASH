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
        self.start = None
        self.setObjectName("stepCard")
        self.setAcceptDrops(True)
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
            delete = button("\u00d7", lambda: self.canvas.remove(key[:-1] if key[-1] == -1 else key))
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
        if event.button() == C.Qt.LeftButton:
            self.start = event.pos()

    def mouseDoubleClickEvent(self, event):
        if event.button() == C.Qt.LeftButton:
            self.canvas.edit(self.key)

    def mouseMoveEvent(self, event):
        if (self.start is None or self.key[-1] < 0 or not event.buttons() & C.Qt.LeftButton
                or (event.pos()-self.start).manhattanLength() < W.QApplication.startDragDistance()):
            return
        self.start = None
        drag = G.QDrag(self)
        mime = C.QMimeData()
        mime.setText(self.accessibleName())
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.exec(C.Qt.MoveAction)

    def dragEnterEvent(self, event):
        source = event.source()
        if isinstance(source, _Card) and source.canvas is self.canvas and self.key != source.key:
            event.acceptProposedAction()

    def dropEvent(self, event):
        source = event.source()
        if isinstance(source, _Card) and source.canvas is self.canvas:
            event.acceptProposedAction()
            self.canvas.drop(source.key, self.key)

    def contextMenuEvent(self, event):
        self.canvas.select(self.key)
        menu = W.QMenu(self)
        source = self.key[-1] == -1
        if self.key != (-1,):
            label = "Rename branch" if source else "Edit merge" if self.merge else "Edit parameters"
            menu.addAction(label, lambda: self.canvas.edit(self.key))
        menu.addAction("Preview to merge" if self.merge else "Preview to here", self.canvas.request_preview)
        if self.key != (-1,):
            menu.addSeparator()
            menu.addAction("Delete", lambda: self.canvas.remove(self.key[:-1] if source else self.key))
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
        self.fit(canvas.viewport().width())

    def fit(self, available):
        width = max(128, min(210, (available-2)//min(self.columns, 2)))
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
        top = self.card(location+(-1,), title, "Primary channel" if not location else label, x, 9)
        prev = top
        for i, step in enumerate(recipe.steps):
            key = location+(i,)
            y = prev.geometry().bottom()+16
            if step.branch is not None:
                other = self.line(step.branch, key, step)
                y = max(y, other.geometry().bottom()+16)
                title = "Merge \u00b7 " + step.name
                detail = step.branch_name or ("Parent input" if step.channel == "@input" else source_label(step.channel))
            else:
                title = COMMANDS[step.name].title
                detail = ", ".join(f"{k}={v:g}" for k, v in step.params.items()) or "No parameters"
            if step.node:
                detail = f"#{step.node}   " + detail
            card = self.card(key, title, detail, x, y, step.branch is not None)
            self.connect(prev, card)
            if step.branch is not None:
                self.connect(other, card)
            prev = card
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
                                **{k: w.value() for k, w in self.editor.inputs.items()})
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
        if key[-1] == -1:
            key = key[:-1]
        document = self.editor.recipe.to_dict()
        _chain(document, key[:-1]).pop(key[-1])
        self.commit(document, key[:-1]+(key[-1]-1,))

    def move(self, delta):
        index = self.key[-1]
        if index < 0:
            return
        n = len(_chain(self.editor.recipe.to_dict(), self.key[:-1]))
        if 0 <= index+delta < n:
            self.drop(self.key, self.key[:-1]+(index+delta,))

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
            channel.addItem(item.itemText(i), item.itemData(i) or item.itemText(i))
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
        order = W.QListWidget()
        order.setAccessibleName("Input order")
        order.setMinimumWidth(310)
        order.setFixedHeight(min(200, 30*(len(group)+1)+10))
        order.addItem("Primary result")
        for offset, entry in enumerate(group):
            title = entry.get("branch_name") or f"Branch {offset+2}"
            order.addItem(f"{title} ({source_label(entry['channel'])})")
            order.item(offset+1).setData(C.Qt.UserRole, offset)
        order.setCurrentRow(1+key[-1]-start)
        hint = note("")
        def move(delta):
            index = order.currentRow()
            if 1 <= index+delta < order.count():
                item = order.takeItem(index)
                order.insertItem(index+delta, item)
                order.setCurrentRow(index+delta)
                refresh()
        up = button("Move up", lambda: move(-1))
        down = button("Move down", lambda: move(1))
        def refresh(*_):
            index = order.currentRow()
            up.setEnabled(index > 1)
            down.setEnabled(0 < index < order.count()-1)
            channel.setEnabled(index > 0)
            if index > 0:
                entry = group[order.item(index).data(C.Qt.UserRole)]
                with C.QSignalBlocker(channel):
                    if channel.findData(entry["channel"]) < 0:
                        channel.addItem(source_label(entry["channel"]),entry["channel"])
                    channel.setCurrentIndex(channel.findData(entry["channel"]))
            separator = " minus " if operation.currentText()=="subtract" else " then "
            hint.setText(separator.join(order.item(i).text() for i in range(order.count())))
        def source_changed(*_):
            index = order.currentRow()
            if index > 0:
                item = order.item(index)
                offset = item.data(C.Qt.UserRole)
                entry = group[offset]
                entry["channel"] = channel.currentData()
                title = entry.get("branch_name") or f"Branch {offset+2}"
                item.setText(f"{title} ({channel.currentText()})")
                refresh()
        channel.currentIndexChanged.connect(source_changed)
        operation.currentIndexChanged.connect(refresh)
        order.currentRowChanged.connect(refresh)
        layout.addWidget(W.QLabel("Input order"))
        layout.addWidget(order)
        layout.addWidget(row(up,down))
        layout.addWidget(hint)
        refresh()
        layout.addWidget(row(button("Cancel", dialog.reject), button("Apply merge", dialog.accept, True)))
        if dialog.exec():
            for i in range(1,order.count()):
                entry = group[order.item(i).data(C.Qt.UserRole)]
                entry["merge"] = operation.currentText()
                chain[start+i-1] = entry
            self.commit(document, key[:-1]+(end,))

    def replace(self):
        if self.key[-1] < 0:
            return
        document = self.editor.recipe.to_dict()
        step = _chain(document, self.key[:-1])[self.key[-1]]
        if "merge" in step:
            self.edit_merge(document, self.key, step)
        else:
            step.update(command=self.editor.command.currentData(),
                        parameters={k: w.value() for k, w in self.editor.inputs.items()})
            self.commit(document, self.key)
