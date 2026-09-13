import maya.cmds as cmds

WINDOW = "keywordSelectTool"
FIELD = "keywordSelectField"


def get_hits(keyword, root=None):
    if root:
        names = [root]
        names += cmds.listRelatives(root, allDescendents=True, type="transform", fullPath=True) or []
    else:
        names = cmds.ls(type="transform", dag=True, long=True)
    hits = []
    low = keyword.lower()
    for n in names:
        if low in n.split("|")[-1].lower():
            hits.append(n)
    return hits


def do_select(from_selection):
    keyword = cmds.textField(FIELD, query=True, text=True)
    if not keyword:
        cmds.confirmDialog(title="提示", message="请输入关键词", button=["确定"])
        return
    selected = cmds.ls(selection=True, type="transform", long=True)
    if from_selection and not selected:
        cmds.confirmDialog(title="提示", message="请先选中模型", button=["确定"])
        return
    results = []
    if from_selection:
        for s in selected:
            results += get_hits(keyword, s)
    else:
        results = get_hits(keyword)
    unique = []
    seen = set()
    for r in results:
        if r not in seen:
            seen.add(r)
            unique.append(r)
    if unique:
        cmds.select(unique, replace=True)
    else:
        cmds.confirmDialog(title="提示", message="未找到匹配模型", button=["确定"])


def show_ui():
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW)
    cmds.window(WINDOW, title="关键词选模", widthHeight=(240, 88), sizeable=False, rtf=False)
    cmds.columnLayout(adj=True, rowSpacing=6)
    cmds.textField(FIELD, placeholderText="输入关键词", enterCommand=lambda *_: do_select(True))
    cmds.rowLayout(numberOfColumns=2, columnWidth2=(110, 110), columnAlign2=("center", "center"))
    cmds.button(label="选中", command=lambda *_: do_select(True))
    cmds.button(label="所有", command=lambda *_: do_select(False))
    cmds.setParent("..")
    cmds.showWindow()


show_ui()
