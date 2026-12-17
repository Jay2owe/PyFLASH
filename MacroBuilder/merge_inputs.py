"""Fiji-style input selection and ordered merge controls."""
from qtpy import QtCore as C, QtWidgets as W

from .editor import button, note, row, source_label


class MergeInputs(W.QWidget):
    validity = C.Signal(bool)

    def __init__(self, group, operation, channel, selected):
        super().__init__()
        self.group, self.operation, self.channel = group, operation, channel
        self.boxes = {}
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(W.QLabel("Inputs"))
        area = W.QScrollArea()
        area.setWidgetResizable(True)
        area.setMinimumWidth(330)
        area.setFixedHeight(min(170, 16+30*(len(group)+1)))
        panel = W.QWidget()
        choices = W.QVBoxLayout(panel)
        choices.setContentsMargins(5,4,5,4)
        active = [i for i,e in enumerate(group) if e.get("included", True)]
        position = group[active[0]].get("primary_position",1) if active else 1
        if position:
            active.insert(position-1,-1)
        for index in range(-1,len(group)):
            box = W.QCheckBox(self.label(index))
            box.setChecked(index in active)
            box.toggled.connect(lambda checked,i=index:self.toggle(i,checked))
            self.boxes[index] = box
            choices.addWidget(box)
        area.setWidget(panel)
        layout.addWidget(area)
        layout.addWidget(W.QLabel("Input order"))
        self.order = W.QListWidget()
        self.order.setAccessibleName("Input order")
        self.order.setFixedHeight(min(140, 30*(len(group)+1)+10))
        for index in active:
            self.append(index)
        self.order.setCurrentRow(active.index(selected) if selected in active else 0)
        layout.addWidget(self.order)
        self.up = button("Move up", lambda:self.move(-1))
        self.down = button("Move down", lambda:self.move(1))
        layout.addWidget(row(self.up,self.down))
        self.hint = note("")
        self.hint.setTextFormat(C.Qt.PlainText)
        layout.addWidget(self.hint)
        self.order.currentRowChanged.connect(self.refresh)
        channel.currentIndexChanged.connect(self.source_changed)
        operation.currentIndexChanged.connect(self.refresh)

    def label(self,index):
        if index == -1:
            return "Primary result"
        entry = self.group[index]
        title = entry.get("branch_name") or f"Branch {index+2}"
        source = "Original image" if entry["channel"]=="@input" else source_label(entry["channel"])
        return f"{title} ({source})"

    def append(self,index):
        item = W.QListWidgetItem(self.label(index))
        item.setData(C.Qt.UserRole,index)
        self.order.addItem(item)

    def indexes(self):
        return [self.order.item(i).data(C.Qt.UserRole) for i in range(self.order.count())]

    def toggle(self,index,checked):
        if checked:
            self.append(index)
            self.order.setCurrentRow(self.order.count()-1)
        else:
            self.order.takeItem(self.indexes().index(index))
        self.refresh()

    def move(self,delta):
        index = self.order.currentRow()
        if index >= 0 and 0 <= index+delta < self.order.count():
            item = self.order.takeItem(index)
            self.order.insertItem(index+delta,item)
            self.order.setCurrentRow(index+delta)
            self.refresh()

    def refresh(self,*_):
        row_number = self.order.currentRow()
        indexes = self.indexes()
        self.up.setEnabled(row_number > 0)
        self.down.setEnabled(0 <= row_number < len(indexes)-1)
        selected = indexes[row_number] if 0 <= row_number < len(indexes) else -1
        self.channel.setEnabled(selected >= 0)
        source = self.group[selected]["channel"] if selected >= 0 else "@input"
        with C.QSignalBlocker(self.channel):
            if self.channel.findData(source) < 0:
                self.channel.addItem(source_label(source),source)
            self.channel.setCurrentIndex(self.channel.findData(source))
        separator = " minus " if self.operation.currentText()=="subtract" else " then "
        valid = len(indexes)>=2
        self.hint.setText(separator.join(map(self.label,indexes)) if valid else "Select at least two inputs.")
        self.validity.emit(valid)

    def source_changed(self,*_):
        item = self.order.currentItem()
        if item is None:
            return
        index = item.data(C.Qt.UserRole)
        if index >= 0:
            self.group[index]["channel"] = self.channel.currentData()
            item.setText(self.label(index))
            self.boxes[index].setText(self.label(index))
            self.refresh()

    def entries(self):
        indexes = self.indexes()
        position = indexes.index(-1)+1 if -1 in indexes else 0
        active = [i for i in indexes if i >= 0]
        entries = []
        for index in active + [i for i in range(len(self.group)) if i not in active]:
            entry = self.group[index]
            entry["merge"] = self.operation.currentText()
            entry.pop("included",None)
            entry.pop("primary_position",None)
            if index not in active:
                entry["included"] = False
            elif index == active[0] and position != 1:
                entry["primary_position"] = position
            entries.append(entry)
        return entries
