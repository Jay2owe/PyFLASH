"""Review images and animal identities before creating a portable FLASH project."""
import csv
from dataclasses import replace
from pathlib import Path

from qtpy import QtCore as Q, QtGui as G, QtWidgets as W
from MacroBuilder.image_selection import CONTAINERS
from .editor import button, heading, note, row
from .project_inputs import HEADERS, SavedSource, infer, inspect_file, make_project, normal, read_roster, similar_conditions, validate_axis
from .project_inputs import reconnect_source, selection_rows, source_reference
from .recipes import check_destination
from .series_table import SeriesTable

FORMATS=(".tif",".tiff",*CONTAINERS,".ics",".ids")


def recent_projects():
    from .home import recent
    return [(r["label"],Path(r["path"])) for r in recent()
            if Path(r["path"]).suffix.lower()==".pyflash"]


class Builder(W.QDialog):
    def __init__(self,home):
        super().__init__(home)
        self.home=home
        self.setWindowTitle("FLASH Project Builder")
        self.resize(1100,640)
        self.setAcceptDrops(True)
        self.axes=[]
        self.name=W.QLineEdit()
        self.root=W.QLineEdit()
        box=W.QVBoxLayout(self)
        self.original=None
        self.title=heading("New project")
        box.addWidget(self.title)
        form=W.QFormLayout()
        box.addLayout(form)
        form.addRow("Project name",self.name)
        form.addRow("Output root",row(self.root,button("Browse...",self.browse)))
        box.addWidget(row(button("Add folder...",self.folder),button("Add files...",self.files),
                          button("Open project...",self.choose_project),button("Open recent...",self.choose_recent),
                          button("Open sample sheet...",self.sheet),button("Remove selected",self.remove)))
        box.addWidget(row(button("Import roster...",self.import_roster),button("Export roster...",self.export_roster),
                          button("Edit grammar...",self.grammar),button("Infer...",self.infer),button("Add condition axis...",self.add_axis),button("Remove axis...",self.remove_axis)))
        box.addWidget(note("Drop files or folders here. Right-click selected rows to edit them together. "
                           "Unticked rows keep their names and labels. Only ticked images are saved for analysis."))
        self.series_hint=note("Click a file arrow to show its series. Untick the file to clear all series. Shift-click to select a range within a file.")
        self.series_hint.hide()
        box.addWidget(self.series_hint)
        self.table=SeriesTable(len(self.headers))
        self.table.setHorizontalHeaderLabels(self.headers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.table.setContextMenuPolicy(Q.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        self.table.itemChanged.connect(self.confirm)
        box.addWidget(self.table,1)
        for j,width in enumerate((46,206,57,55,98,96,110,98,130)):
            self.table.setColumnWidth(j,width)
        self.summary=note("")
        self.status=note("")
        self.status.setTextFormat(Q.Qt.PlainText)
        review=W.QHBoxLayout()
        review.addWidget(self.summary,1)
        review.addWidget(button("Review next",self.review))
        box.addLayout(review)
        box.addWidget(self.status)
        box.addWidget(row(button("Cancel",self.reject),button("Save && Open",self.save,True)))
        self.refresh()

    def restore(self,project,path):
        self.original=project
        self.finished.connect(self.release_sources)
        self.title.setText("EDIT PROJECT   /   Save a new copy")
        self.name.setText(path.stem+" edited")
        self.root.setText(str(path.parent))
        with Q.QSignalBlocker(self.table):
            axes=(project.selection or {}).get("axes",[])
            for key in dict.fromkeys([*axes,*(k for f in project.fields for k in f.condition_axes)]):
                self.insert_axis(key)
            previous=None
            for src,values in selection_rows(project,path):
                name=src.reference.get("image",src.path.name)
                if src.count>1 and src.reference["group"]!=previous:
                    self.table.add_group(src,name)
                previous=src.reference["group"]
                i=self.table.rowCount()
                self.table.insertRow(i)
                label=name if src.count==1 else f"    Series {src.index+1}"
                series="Saved" if "archive_index" in src.reference else self.series_label(src)
                active=src.original is not None
                tip=(f"{name} (saved frame {values['Frame']})" if active else
                     f"Excluded. Tick this row and choose {src.reference['name']} when saving to restore it.")
                for j,value in enumerate(["",label,series,*(values.get(k,"") for k in self.headers[3:])]):
                    cell=W.QTableWidgetItem(value)
                    if j<3 or j==3 and (active or "archive_index" in src.reference):
                        cell.setFlags(cell.flags() & ~Q.Qt.ItemIsEditable)
                    elif j>=3:
                        cell.setData(Q.Qt.UserRole,bool(value))
                    cell.setToolTip(tip)
                    if j==0:
                        cell.setData(Q.Qt.UserRole,src)
                        cell.setCheckState(Q.Qt.Checked if active else Q.Qt.Unchecked)
                    self.table.setItem(i,j,cell)
        self.refresh()

    def series_label(self,src):
        series=str(src.index+1)
        if src.series_name:
            series+=f"   {src.series_name}"
            width=self.table.fontMetrics().horizontalAdvance(series)+24
            self.table.series_width=max(self.table.series_width,min(240,width))
            self.table.setColumnWidth(2,self.table.series_width)
        return series

    def prepare_selection(self):
        records=[]
        selected=[]
        group=-1
        linked={}
        for i in range(self.table.rowCount()):
            if self.table.group(i):
                group+=1
                continue
            item=self.table.item(i,0)
            src=item.data(Q.Qt.UserRole)
            if src.count==1:
                group+=1
            values={key:self.table.item(i,j).text().strip() for j,key in enumerate(self.headers) if j>=3}
            record=dict(source=source_reference(src,group),field=None)
            if item.checkState()==Q.Qt.Checked:
                if isinstance(src,SavedSource) and src.original is None:
                    key=src.reference["group"]
                    filename=None
                    if key not in linked:
                        filename=W.QFileDialog.getOpenFileName(self,
                            f"Locate {src.reference['name']} to include {values['Animal']} (series {src.index+1})",
                            self.root.text(),"All files (*)")[0]
                        if not filename:
                            raise ValueError("No source selected. Choose the original file or untick the row.")
                    src=reconnect_source(src,filename,linked)
                record["field"]=len(selected)
                selected.append((src,values))
            else:
                record["values"]=values
            records.append(record)
        return selected,dict(rows=records,axes=list(self.axes))

    def release_sources(self,*_):
        # A hidden dialog must not keep all the embedded image arrays alive.
        with Q.QSignalBlocker(self.table):
            self.table.setRowCount(0)
        self.original=None

    @property
    def headers(self):
        return [*HEADERS,*self.axes,"Notes"]

    def rows(self):
        for i in range(self.table.rowCount()):
            item=self.table.item(i,0)
            if not self.table.group(i) and item.checkState()==Q.Qt.Checked:
                yield i,item.data(Q.Qt.UserRole),{key:self.table.item(i,j).text().strip()
                                                  for j,key in enumerate(self.headers) if j>=3}

    def refresh(self,*_):
        self.pending=[]
        total=0
        with Q.QSignalBlocker(self.table):
            groups=self.table.sync_groups()
            self.series_hint.setVisible(bool(groups))
            for i,src,v in self.rows():
                total+=1
                for j in (4,7):
                    cell=self.table.item(i,j)
                    missing=not cell.text().strip()
                    cell.setBackground(G.QColor("#ffe9be") if missing else G.QBrush())
                    if missing:
                        self.pending.append(cell)
        self.summary.setText(f"{total} of {self.table.rowCount()-groups} selected    /    "
                             f"{len(self.pending)} missing animal or condition values")
        if self.axes:
            self.summary.setText(self.summary.text()+"    /    Extra groups: "+", ".join(self.axes))
        needs_source={source.reference["group"] for _,source,_ in self.rows()
                      if isinstance(source,SavedSource) and source.original is None}
        self.status.setText("Choose the original files when saving to include previously unticked images."
                            if needs_source else "")

    def review(self):
        if not self.pending:
            self.status.setText("All selected images have an animal and condition. Check the suggested names before saving.")
            return
        item=next((c for c in self.pending if c.row()>self.table.currentRow()),self.pending[0])
        self.table.reveal(item.row())
        self.table.setCurrentItem(item)
        self.table.editItem(item)

    def grammar(self):
        from .grammar_editor import GrammarEditor
        self.dialog=GrammarEditor(self)
        self.dialog.open()

    def infer(self):
        from .project_inference import Inference
        self.dialog=Inference(self)
        self.dialog.open()

    def confirm(self,cell):
        if cell.column()==0:
            self.table.cascade(cell)
        if cell.column()>=3:
            with Q.QSignalBlocker(self.table):
                cell.setData(Q.Qt.UserRole,bool(cell.text().strip()))
        self.refresh()

    def fill(self,column,mode):
        indices=self.selected_images()
        if not indices:
            return
        def cell(i):
            return self.table.item(i,column)
        values={}
        if mode=="Apply cell to same animal":
            chosen={}
            for i in indices:
                animal=self.table.item(i,4).text().strip()
                if animal and cell(i).text():
                    chosen.setdefault(animal,cell(i).text())
            for i in range(self.table.rowCount()):
                animal=self.table.item(i,4).text().strip()
                if animal in chosen:
                    if cell(i).flags() & Q.Qt.ItemIsEditable:
                        values[i]=chosen[animal]
        else:
            value=cell(indices[0]).text()
            for i in indices[1:]:
                if mode=="Fill blanks (from above)" and cell(i).text().strip():
                    value=cell(i).text()
                elif value:
                    values[i]=value
        with Q.QSignalBlocker(self.table):
            for i,value in values.items():
                cell(i).setText(value)
                cell(i).setData(Q.Qt.UserRole,True)
        self.refresh()

    def condition_values(self,column):
        return [self.table.item(i,column).text().strip() for i in range(self.table.rowCount())]

    def replace_values(self,column,sources,target):
        changed=0
        with Q.QSignalBlocker(self.table):
            for i,value in enumerate(self.condition_values(column)):
                if value and value in sources:
                    cell=self.table.item(i,column)
                    cell.setText(target)
                    cell.setData(Q.Qt.UserRole,True)
                    changed+=int(value!=target)
        self.refresh()
        return changed

    def rename_value(self,column,index):
        values=self.condition_values(column)
        value=values[index]
        if not value:
            self.status.setText("Choose a non-empty group label to rename.")
            return
        target,ok=W.QInputDialog.getText(self,"Rename condition value",
            f'Change "{value}" in {self.headers[column]} on all {values.count(value)} matching rows, including unticked rows, to:',text=value)
        if ok:
            changed=self.replace_values(column,{value},target.strip())
            self.status.setText(f"Changed {changed} rows in {self.headers[column]}.")

    def merge_values(self,column):
        groups=similar_conditions(self.condition_values(column))
        axis=self.headers[column]
        if not groups:
            self.status.setText(f"No similar values found for {axis}.")
            return
        changed=0
        for group in groups:
            target,ok=W.QInputDialog.getItem(self,"Merge similar values",
                f"Combine these {axis} values on all rows, including unticked rows?\n"
                +", ".join(group)+"\nChoose the spelling to keep or cancel to skip this group.",group,0,False)
            if ok:
                changed+=self.replace_values(column,set(group),target)
        self.status.setText(f"Changed {changed} rows in {axis}.")

    def selected_images(self):
        rows=set()
        for idx in self.table.selectionModel().selectedRows():
            if self.table.group(idx.row()):
                rows.update(self.table.children_of(idx.row()))
            else:
                rows.add(idx.row())
        return sorted(rows)

    def menu(self,point):
        index=self.table.rowAt(point.y())
        if index<0:
            return
        if not self.table.selectionModel().isRowSelected(index,Q.QModelIndex()):
            self.table.selectRow(index)
        menu=W.QMenu(self)
        saved=any(isinstance(self.table.item(idx.row(),0).data(Q.Qt.UserRole),SavedSource)
                  for idx in self.table.selectionModel().selectedRows())
        first=4 if saved else 3
        options={menu.addAction("Set "+key+"..."):j for j,key in enumerate(self.headers) if j>=first}
        j=self.table.columnAt(point.x())
        cleanup={}
        if self.table.group(index):
            collapsed=self.table.isRowHidden(index+1)
            cleanup[menu.addAction("Expand series" if collapsed else "Collapse series")]=lambda:self.table.toggle_group(index)
        if 7<=j<len(self.headers)-1 and not self.table.group(index):
            menu.addSeparator()
            cleanup[menu.addAction("Rename condition value...")]=lambda:self.rename_value(j,index)
            cleanup[menu.addAction("Merge similar values...")]=lambda:self.merge_values(j)
            if j>7:
                cleanup[menu.addAction("Remove this condition axis")]=lambda:self.remove_axis(self.headers[j])
        fills={}
        if j>=first:
            menu.addSeparator()
            fills={menu.addAction(k):k for k in ("Fill down","Fill blanks (from above)","Apply cell to same animal")}
        menu.addSeparator()
        cleanup[menu.addAction("Remove")]=self.remove
        action=menu.exec(self.table.viewport().mapToGlobal(point))
        if action in cleanup:
            cleanup[action]()
            return
        if action in fills:
            self.fill(j,fills[action])
            return
        if action in options:
            j=options[action]
            value,ok=W.QInputDialog.getText(self,"Edit selected rows",self.headers[j])
            if ok:
                with Q.QSignalBlocker(self.table):
                    for i in self.selected_images():
                        cell=self.table.item(i,j)
                        cell.setText(value.strip())
                        cell.setData(Q.Qt.UserRole,bool(value.strip()))
                self.refresh()

    def choose_project(self):
        path=next((p for _,p in recent_projects() if p.is_file()),None)
        chosen=W.QFileDialog.getOpenFileName(self,"Open FLASH project",
            str(path) if path else self.root.text(),"Project (*.pyflash)")[0]
        if chosen:
            self.switch_project(Path(chosen))

    def choose_recent(self):
        entries=recent_projects()
        if not entries:
            self.status.setText("No recent projects yet. Choose Open project... to browse.")
            return
        picker=W.QDialog(self)
        picker.setWindowTitle("Open recent")
        picker.resize(min(680,self.width()-32),min(380,100+36*len(entries)))
        box=W.QVBoxLayout(picker)
        projects=W.QListWidget()
        projects.setHorizontalScrollBarPolicy(Q.Qt.ScrollBarAlwaysOff)
        projects.setTextElideMode(Q.Qt.ElideMiddle)
        for label,path in entries:
            prefix="" if path.is_file() else "Missing   ·   "
            item=W.QListWidgetItem(f"{prefix}{label}  —  {path}")
            item.setToolTip(str(path))
            projects.addItem(item)
        projects.setCurrentRow(0)
        projects.itemActivated.connect(lambda *_:picker.accept())
        box.addWidget(projects)
        controls=W.QDialogButtonBox(W.QDialogButtonBox.Open|W.QDialogButtonBox.Cancel)
        controls.accepted.connect(picker.accept)
        controls.rejected.connect(picker.reject)
        box.addWidget(controls)
        try:
            if picker.exec()!=W.QDialog.Accepted or projects.currentRow()<0:
                return
            _,path=entries[projects.currentRow()]
        finally:
            picker.deleteLater()
        if path.is_file():
            self.switch_project(path)
            return
        if W.QMessageBox.question(self,"Recent project moved",
                f"Could not find {path}. Locate the moved project now?",
                W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)!=W.QMessageBox.Yes:
            return
        folder=next((p for p in path.parents if p.is_dir()),Path.home())
        chosen=W.QFileDialog.getOpenFileName(self,"Locate project",str(folder),"Project (*.pyflash)")[0]
        if chosen:
            self.switch_project(Path(chosen),previous=path)

    def switch_project(self,path,previous=None):
        from .home import remember
        from .project import Project
        # Stage the entire replacement before touching the visible table or its unsaved edits.
        candidate=None
        try:
            project=Project.load(path)
            candidate=Builder(self.home)
            candidate.restore(project,path)
            if (self.table.rowCount() or self.axes or self.name.text().strip() or self.root.text().strip()):
                choice=W.QMessageBox.question(self,"Replace current draft?",
                    f"Open {path.name} in the builder? Unsaved changes to this draft will be lost.",
                    W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)
                if choice!=W.QMessageBox.Yes:
                    candidate.deleteLater()
                    return
            remember(path,project,previous=previous)
        except Exception as exc:
            if candidate is not None:
                candidate.deleteLater()
            self.status.setText(f"Project not loaded. {exc}")
            return
        candidate.setGeometry(self.geometry())
        self.home.builder=candidate
        self.accept()
        candidate.open()
        self.deleteLater()

    def browse(self):
        path=W.QFileDialog.getExistingDirectory(self,"Output root",self.root.text())
        if path:
            self.root.setText(path)

    def sheet(self):
        path=W.QFileDialog.getOpenFileName(self,"Open a sample sheet","","Samples (*.csv)")[0]
        if path:
            self.home.open_path(path)
            if not self.home.isVisible():
                self.accept()
            else:
                self.status.setText(self.home.status.text())

    def folder(self):
        path=W.QFileDialog.getExistingDirectory(self,"Add folder")
        if path:
            self.add([path])

    def files(self):
        choices=" ".join("*"+suffix for suffix in FORMATS)
        self.add(W.QFileDialog.getOpenFileNames(self,"Add files","",f"Images ({choices})")[0])

    def dragEnterEvent(self,event):
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self,event):
        paths=[Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if any(path.suffix.lower()==".pyflash" for path in paths):
            if len(paths)!=1:
                self.status.setText("Drop one project at a time, separately from image files.")
                return
            self.switch_project(paths[0])
        else:
            self.add(paths)
        event.acceptProposedAction()

    def add(self,paths):
        seen={self.table.item(i,0).data(Q.Qt.UserRole).path for i in range(self.table.rowCount())}
        errors=[]
        with Q.QSignalBlocker(self.table):
            for value in paths:
                path=Path(value).resolve()
                root=path if path.is_dir() else path.parent
                files=sorted(root.rglob("*")) if path.is_dir() else [path]
                for file in files:
                    if file in seen or file.suffix.lower() not in FORMATS or not file.is_file():
                        continue
                    try:
                        sources=inspect_file(file)
                    except Exception as exc:
                        errors.append(f"{file.name}: {exc}")
                        continue
                    seen.add(file)
                    if not self.root.text():
                        self.root.setText(str(root))
                    if not self.name.text():
                        self.name.setText(root.name)
                    animal,side,condition=infer(file,root)
                    if len(sources)>1:
                        self.table.add_group(sources[0],str(file.relative_to(root)))
                    for src in sources:
                        i=self.table.rowCount()
                        self.table.insertRow(i)
                        series=self.series_label(src)
                        label=str(file.relative_to(root)) if len(sources)==1 else f"    Series {src.index+1}"
                        values=["",label,series,"1",animal,side,"Whole image",condition]
                        for j,text in enumerate(values+[""]*(len(self.axes)+1)):
                            cell=W.QTableWidgetItem(text)
                            if j<3:
                                cell.setFlags(cell.flags() & ~Q.Qt.ItemIsEditable)
                            if j==0:
                                cell.setData(Q.Qt.UserRole,src)
                                cell.setCheckState(Q.Qt.Checked)
                            cell.setToolTip(f"{file}\nSeries {series}\n{src.axes or 'TZCYX'} {src.shape}    Frames 1 to {src.frames}")
                            self.table.setItem(i,j,cell)
        self.refresh()
        if errors:
            self.status.setText(f"Skipped {len(errors)} files. {errors[0]}")
        elif paths and not self.table.rowCount():
            self.status.setText("No supported images found in this folder.")

    def remove(self):
        with Q.QSignalBlocker(self.table):
            self.table.anchor=None
            for i in reversed(self.selected_images()):
                self.table.removeRow(i)
            for i in reversed(range(self.table.rowCount())):
                if self.table.group(i) and not self.table.children_of(i):
                    self.table.removeRow(i)
        self.refresh()

    def insert_axis(self,name):
        validate_axis(name,self.axes)
        # Qt 5 emits itemChanged for each cell before the next row exists.
        with Q.QSignalBlocker(self.table):
            self.axes.append(name)
            j=self.table.columnCount()-1
            self.table.insertColumn(j)
            self.table.setHorizontalHeaderLabels(self.headers)
            for i in range(self.table.rowCount()):
                cell=W.QTableWidgetItem("")
                if self.table.group(i):
                    cell.setFlags(cell.flags() & ~Q.Qt.ItemIsEditable)
                self.table.setItem(i,j,cell)

    def add_axis(self):
        name,ok=W.QInputDialog.getText(self,"Add condition axis","Axis name")
        if ok:
            try:
                with Q.QSignalBlocker(self.table):
                    self.insert_axis(name.strip())
                self.refresh()
                self.table.horizontalScrollBar().setValue(self.table.horizontalScrollBar().maximum())
            except ValueError as exc:
                self.status.setText(str(exc))

    def remove_axis(self,axis=None):
        if not self.axes:
            self.status.setText("Add an extra axis first. Condition is the primary grouping.")
            return
        if isinstance(axis,str):
            name=axis
            ok=W.QMessageBox.question(self,"Remove condition axis",f"Remove {axis} from this draft?",
                                      W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)==W.QMessageBox.Yes
        else:
            name,ok=W.QInputDialog.getItem(self,"Remove condition axis","Remove from this draft",self.axes,0,False)
        if ok:
            j=self.headers.index(name)
            self.axes.remove(name)
            self.table.removeColumn(j)
            self.refresh()

    def import_roster(self):
        path=W.QFileDialog.getOpenFileName(self,"Import roster","","Roster (*.csv *.tsv)")[0]
        if not path:
            return
        try:
            axes,records=read_roster(path)
            existing={normal(k):k for k in ["Condition",*self.axes]}
            matches=set()
            conflicts=[]
            changes=[]
            rows=list(self.rows())
            for i,src,v in rows:
                animal=v["Animal"]
                if animal not in records:
                    continue
                matches.add(animal)
                for axis,value in records[animal].items():
                    key=existing.get(normal(axis),axis)
                    if v.get(key) and v[key]!=value:
                        conflicts.append(f"{animal} / {key}: {v[key]} → {value}")
                    changes.append((i,key,value))
            if not matches:
                raise ValueError("No matching animals. Check the identifiers, including leading zeros.")
            if conflicts:
                text=f"Replace {len(conflicts)} conflicting cells?\n"+"\n".join(conflicts[:8])
                if W.QMessageBox.question(self,"Review roster",text,W.QMessageBox.Yes|W.QMessageBox.No,
                                           W.QMessageBox.No)!=W.QMessageBox.Yes:
                    return
            with Q.QSignalBlocker(self.table):
                for axis in axes:
                    if normal(axis) not in existing:
                        self.insert_axis(axis)
                for i,key,value in changes:
                    cell=self.table.item(i,self.headers.index(key))
                    cell.setText(value)
                    cell.setData(Q.Qt.UserRole,True)
            self.refresh()
            if self.axes:
                self.table.scrollToItem(self.table.item(0,self.headers.index(self.axes[-1])))
            missing=sorted(({v["Animal"] for _,_,v in rows}|records.keys())-matches)
            self.status.setText(f"Matched {len(matches)} animals. Unmatched: "+(", ".join(missing[:8]) or "none"))
        except (ValueError,OSError,csv.Error) as exc:
            self.status.setText(str(exc))

    def export_roster(self):
        try:
            records={}
            names=["Condition",*self.axes]
            for _,_,v in self.rows():
                key=v["Animal"]
                if not key:
                    raise ValueError("Enter animal names before exporting.")
                values=[v[k] for k in names]
                if records.setdefault(key,values)!=values:
                    raise ValueError(f"{key} has conflicting values. A roster requires one row per animal.")
            if not records:
                raise ValueError("Tick at least one image.")
            path=W.QFileDialog.getSaveFileName(self,"Export new roster","roster.csv","Roster (*.csv *.tsv)")[0]
            if not path:
                return
            with Path(path).open("x",encoding="utf-8-sig",newline="") as out:
                writer=csv.writer(out,delimiter="\t" if path.lower().endswith(".tsv") else ",")
                writer.writerow(["Animal",*names])
                for key,values in records.items():
                    writer.writerow([key,*values])
            self.status.setText(f"Saved {len(records)} animals to {Path(path).name}.")
        except (OSError,ValueError) as exc:
            self.status.setText(str(exc))

    def save(self):
        try:
            name=self.name.text().strip()
            if not name or Path(name).name!=name or name in (".","..") or not self.root.text().strip():
                raise ValueError("Enter a project name and choose an output folder.")
            root=Path(self.root.text().strip())
            check_destination(root)
            path=root/(name if name.lower().endswith(".pyflash") else name+".pyflash")
            if path.exists():
                raise ValueError("That project already exists. Choose another name.")
            rows,selection=self.prepare_selection()
            project=make_project(rows,self.axes)
            if self.original is not None:
                fields=self.original.fields
                if len(rows)==len(fields) and all(isinstance(src,SavedSource) and src.original is f
                                                  for (src,_),f in zip(rows,fields)):
                    aggregation=self.original.aggregation
                    if aggregation and aggregation.get("hemispheres"):
                        sides=list(aggregation["hemispheres"])
                        for i,(before,after) in enumerate(zip(fields,project.fields)):
                            if before.hemisphere!=after.hemisphere:
                                if not after.hemisphere and aggregation.get("granularity")=="hemisphere":
                                    raise ValueError("Choose LH or RH for hemisphere aggregation.")
                                sides[i]=after.hemisphere
                        aggregation=dict(aggregation,hemispheres=sides)
                    project=replace(self.original,fields=project.fields,aggregation=aggregation)
                else:
                    ok=W.QMessageBox.question(self,"Changed image selection",
                        "Create a fresh project from the selected images and metadata? "
                        "This copy will omit saved masks, reviewed labels, region sets, landmarks and analysis settings. "
                        "Your original project will stay unchanged.",W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)
                    if ok!=W.QMessageBox.Yes:
                        return
                    project.fields=[replace(f,labels=None,roi=None,reviewed_regions={}) for f in project.fields]
            project.selection=selection
            project.save(path)
            self.home.enter(project,path)
            self.accept()
        except Exception as exc:
            self.status.setText(str(exc))
