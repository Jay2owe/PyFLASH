"""Read-only measurements with full precision clipboard access."""
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W


class Measurements(Q.QAbstractTableModel):
    def __init__(self,parent):
        super().__init__(parent)
        self.frame=None

    def rowCount(self,parent=Q.QModelIndex()):
        return 0 if parent.isValid() or self.frame is None else len(self.frame)

    def columnCount(self,parent=Q.QModelIndex()):
        return 0 if parent.isValid() or self.frame is None else len(self.frame.columns)

    def headerData(self,section,orientation,role=Q.Qt.DisplayRole):
        if role==Q.Qt.DisplayRole:
            return str(self.frame.columns[section]) if orientation==Q.Qt.Horizontal else str(section+1)

    def data(self,index,role=Q.Qt.DisplayRole):
        if index.isValid() and role in (Q.Qt.DisplayRole,Q.Qt.ToolTipRole):
            value=self.frame.iat[index.row(),index.column()]
            if role==Q.Qt.DisplayRole and isinstance(value,float):
                return f"{value:.6g}"
            return str(value)


class ResultTable(W.QTableView):
    def __init__(self):
        super().__init__()
        self.setModel(Measurements(self))
        self.setSelectionMode(W.QAbstractItemView.ContiguousSelection)
        self.setAlternatingRowColors(True)
        self.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.horizontalHeader().setResizeContentsPrecision(100)
        self.setAccessibleName("Measurements")
        self.setToolTip("Select cells and press Ctrl+C to copy the original values.")

    def rowCount(self):
        return self.model().rowCount()

    def show_frame(self,frame):
        model=self.model()
        model.beginResetModel()
        model.frame=frame
        model.endResetModel()
        self.scrollToTop()
        self.horizontalScrollBar().setValue(0)
        self.resizeColumnsToContents()

    def keyPressEvent(self,event):
        if event.matches(G.QKeySequence.Copy):
            selection=self.selectionModel().selection()
            if selection:
                block=selection[0]
                data=self.model().frame.iloc[block.top():block.bottom()+1,block.left():block.right()+1]
                text=data.to_csv(sep="\t",header=False,index=False,lineterminator="\n")
                W.QApplication.clipboard().setText(text.removesuffix("\n"))
            return
        super().keyPressEvent(event)
