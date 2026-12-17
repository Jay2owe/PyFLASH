"""Edit nested parallel branches as one undoable recipe change."""
from qtpy import QtCore as C, QtWidgets as W
from .editor import MacroEditor, combo, button, note, row, source_label
from .macro import MERGES, Macro


class BranchGraph(W.QDialog):
    def __init__(self,owner,*,add=False):
        super().__init__(owner)
        self.setWindowTitle("Filter Builder - branches and merges")
        self.resize(920,690)
        self.owner=owner
        self.document=owner.recipe.to_dict()
        self.path=()
        self.loading=False
        self.history=[]
        self.future=[]
        self.channels=[owner.channel.itemText(i) for i in range(owner.channel.count())] or ["@input"]
        root=W.QVBoxLayout(self)
        panes=W.QSplitter(C.Qt.Horizontal)
        root.addWidget(panes,1)
        left=W.QWidget()
        flow=W.QVBoxLayout(left)
        flow.addWidget(note("Select a branch to edit its steps. Each merge combines its input with the result above it."))
        self.tree=W.QTreeWidget()
        self.tree.setHeaderLabels(["Branch / step","Operation"])
        self.tree.setColumnWidth(0,210)
        self.tree.currentItemChanged.connect(self.choose)
        flow.addWidget(self.tree,1)
        self.channel=combo(self.channels)
        self.operation=combo(MERGES)
        self.channel.currentTextChanged.connect(self.update_merge)
        self.operation.currentTextChanged.connect(self.update_merge)
        flow.addWidget(row(self.channel,self.operation))
        self.reuse=combo([])
        self.reuse.activated.connect(self.link)
        flow.addWidget(self.reuse)
        flow.addWidget(button("+ Add parallel branch",self.add_branch))
        self.delete=button("Delete branch",self.remove)
        flow.addWidget(row(self.delete,button("Undo graph",lambda:self.restore(self.history,self.future)),
                           button("Redo graph",lambda:self.restore(self.future,self.history))))
        panes.addWidget(left)
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        self.editor=MacroEditor()
        self.editor.set_channels(self.channels[1:])
        self.editor.changed.connect(self.edited)
        self.editor.combine.hide()
        scroll.setWidget(self.editor)
        panes.addWidget(scroll)
        panes.setSizes([440,440])
        self.status=note("")
        self.editor.error.connect(self.status.setText)
        root.addWidget(self.status)
        root.addWidget(row(button("Cancel",self.reject),button("Apply branches",self.apply,True)))
        self.refresh(())
        if add:
            self.add_branch()

    def recipe(self,path):
        node=self.document
        for index in path:
            node=node["steps"][index]["branch"]
        return node

    def change(self):
        from copy import deepcopy
        self.history.append((deepcopy(self.document),self.path))
        self.future.clear()

    def restore(self,source,dest):
        if source:
            dest.append((self.document,self.path))
            self.document,path=source.pop()
            self.refresh(path)

    def refresh(self,path,*,preserve=False):
        self.loading=True
        self.tree.clear()
        root=W.QTreeWidgetItem(self.tree,["Primary channel",""])
        self.nodes={():root}
        self.order=[]
        self.before={}
        def populate(item,location):
            item.setData(0,C.Qt.UserRole,(location,-1))
            for i,step in enumerate(self.recipe(location)["steps"]):
                if "merge" in step:
                    child=W.QTreeWidgetItem(item,[f"{i+1}. {step.get('branch_name', 'Branch')}: {source_label(step['channel'])}",step["merge"]])
                    self.nodes[location+(i,)]=child
                    self.before[location+(i,)]=len(self.order)
                    populate(child,location+(i,))
                else:
                    child=W.QTreeWidgetItem(item,[f"{i+1}. {step['command']}",
                                             ", ".join(f"{k}={v}" for k,v in step["parameters"].items())])
                    child.setData(0,C.Qt.UserRole,(location,i))
                if "node" in step:
                    child.setText(0,child.text(0)+f" [output {step['node']}]")
                self.order.append((step,".".join(str(j+1) for j in location+(i,)),child.text(0).split(". ",1)[-1]))
        populate(root,())
        if preserve:
            self.list_sources(path)
        self.tree.expandAll()
        self.tree.setCurrentItem(self.nodes[path])
        self.loading=False
        if not preserve:
            self.choose(self.nodes[path])

    def list_sources(self,path):
        self.reuse.clear()
        self.reuse.addItem("Reuse an earlier output...")
        for _,number,text in self.order[:self.before.get(path,0)]:
            self.reuse.addItem(f"{number}. {text}")
        self.reuse.setEnabled(self.reuse.count()>1)

    def choose(self,item,*_):
        if self.loading or item is None:
            return
        path,index=item.data(0,C.Qt.UserRole)
        self.loading=True
        self.path=tuple(path)
        self.list_sources(self.path)
        self.channel.clear()
        self.channel.addItems(self.channels)
        for control in (self.channel,self.operation,self.delete):
            control.setEnabled(bool(self.path))
        if self.path:
            node=self.recipe(self.path[:-1])["steps"][self.path[-1]]
            text=source_label(node["channel"])
            if self.channel.findText(text)<0:
                self.channel.addItem(text,node["channel"])
            self.channel.setCurrentText(text)
            self.operation.setCurrentText(node["merge"])
        self.editor.set_recipe(Macro.from_dict(self.recipe(self.path)),reset=True)
        if index>=0:
            self.editor.steps.setCurrentRow(index)
            self.editor.edit_step(self.editor.steps.item(index))
        self.loading=False

    def link(self,index):
        if not self.path or index<1:
            return
        self.change()
        source=self.order[index-1][0]
        if "node" not in source:
            source["node"]=1+max(s.get("node",0) for s,_,_ in self.order)
        self.recipe(self.path[:-1])["steps"][self.path[-1]]["channel"]=f"@node:{source['node']}"
        self.refresh(self.path)

    def add_branch(self):
        self.change()
        steps=self.recipe(self.path)["steps"]
        steps.append(dict(channel=self.channels[-1],merge="add",branch=Macro().to_dict()))
        self.refresh(self.path+(len(steps)-1,))

    def remove(self):
        if self.path:
            self.change()
            self.recipe(self.path[:-1])["steps"].pop(self.path[-1])
            self.refresh(self.path[:-1])

    def update_merge(self):
        if not self.loading and self.path:
            self.change()
            self.recipe(self.path[:-1])["steps"][self.path[-1]].update(
                channel=self.channel.currentData() or self.channel.currentText(),merge=self.operation.currentText())
            self.refresh(self.path,preserve=True)

    def edited(self):
        if not self.loading:
            self.change()
            self.recipe(self.path).update(self.editor.recipe.to_dict())
            self.refresh(self.path,preserve=True)

    def apply(self):
        try:
            recipe=Macro.from_dict(self.document)
            recipe.validate_graph()
            self.owner.set_recipe(recipe)
            self.accept()
        except Exception as exc:
            self.status.setText(str(exc))
