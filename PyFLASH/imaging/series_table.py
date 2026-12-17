"""Project builder controls for named scenes in a single microscopy file."""
from qtpy import QtCore as Q, QtWidgets as W


class SeriesTable(W.QTableWidget):
    GROUP=Q.Qt.UserRole+1
    def __init__(self,columns):
        super().__init__(0,columns)
        self.anchor=None
        self.compact=None
        self.series_width=57

    def resizeEvent(self,event):
        super().resizeEvent(event)
        compact=self.width()<930
        if compact!=self.compact:
            self.compact=compact
            widths=(40,148,self.series_width,52,76,91,95,90) if compact else (46,206,self.series_width,55,98,96,110,98)
            for j,width in enumerate(widths):
                self.setColumnWidth(j,width)

    def group(self,row):
        if row<0 or row>=self.rowCount():
            return False
        item=self.item(row,0)
        return bool(item and item.data(self.GROUP))

    def add_group(self,source,name):
        row=self.rowCount()
        self.insertRow(row)
        for j in range(self.columnCount()):
            cell=W.QTableWidgetItem()
            cell.setFlags(cell.flags() & ~Q.Qt.ItemIsEditable)
            if j==0:
                cell.setData(self.GROUP,True)
                cell.setData(Q.Qt.UserRole,source)
                cell.setCheckState(Q.Qt.Checked)
            self.setItem(row,j,cell)
        button=W.QToolButton()
        button.setToolButtonStyle(Q.Qt.ToolButtonTextBesideIcon)
        button.setText(name.replace("&","&&"))
        button.setToolTip(f"{name} — collapse or expand the series in this file")
        button.setAutoRaise(True)
        button.setArrowType(Q.Qt.DownArrow)
        marker=self.item(row,0)
        button.clicked.connect(lambda:self.toggle_group(marker.row()))
        self.setCellWidget(row,1,button)

    @staticmethod
    def group_key(source):
        # Two files in different folders may have the same name after a portable save.
        return (source.path,getattr(source,"reference",{}).get("group"))

    def children_of(self,row):
        end=row+1
        key=self.group_key(self.item(row,0).data(Q.Qt.UserRole))
        while end<self.rowCount() and not self.group(end):
            if self.group_key(self.item(end,0).data(Q.Qt.UserRole))!=key:
                break
            end+=1
        return range(row+1,end)

    def toggle_group(self,row):
        button=self.cellWidget(row,1)
        hide=button.arrowType()==Q.Qt.DownArrow
        button.setArrowType(Q.Qt.RightArrow if hide else Q.Qt.DownArrow)
        for i in self.children_of(row):
            self.setRowHidden(i,hide)

    def reveal(self,row):
        if self.isRowHidden(row):
            for i in range(row-1,-1,-1):
                if self.group(i):
                    self.toggle_group(i)
                    break

    def sync_groups(self):
        # Called with table signals blocked, including after a range edit.
        groups=0
        for i in range(self.rowCount()):
            if not self.group(i):
                continue
            rows=self.children_of(i)
            count=sum(self.item(j,0).checkState()==Q.Qt.Checked for j in rows)
            self.item(i,0).setCheckState(Q.Qt.Checked if count else Q.Qt.Unchecked)
            self.item(i,2).setText(f"{count}/{len(rows)}")
            groups+=1
        return groups

    def cascade(self,cell):
        if self.group(cell.row()):
            with Q.QSignalBlocker(self):
                for i in self.children_of(cell.row()):
                    self.item(i,0).setCheckState(cell.checkState())
            self.anchor=None

    def mousePressEvent(self,event):
        cell=self.itemAt(event.pos())
        if cell and cell.column()==0 and event.button()==Q.Qt.LeftButton:
            source=cell.data(Q.Qt.UserRole)
            if not self.group(cell.row()) and source.count>1:
                if (event.modifiers() & Q.Qt.ShiftModifier and self.anchor
                        and self.anchor[0]==self.group_key(source)):
                    start,end=sorted((self.anchor[1],cell.row()))
                    state=Q.Qt.Unchecked if cell.checkState()==Q.Qt.Checked else Q.Qt.Checked
                    with Q.QSignalBlocker(self):
                        for row in range(start,end+1):
                            self.item(row,0).setCheckState(state)
                    self.itemChanged.emit(cell)
                    event.accept()
                    return
                self.anchor=(self.group_key(source),cell.row())
            else:
                self.anchor=None
        super().mousePressEvent(event)
