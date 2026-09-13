# -*- coding: utf-8 -*-
import maya.cmds as cmds
import math
import re

WINDOW_NAME = "HighLowPivotMatchTool"

ROLE_RE = re.compile(r'_(low|high|mid)\d*\s*$', re.IGNORECASE)


def _split(path):
    if '|' in path:
        parent, leaf = path.rsplit('|', 1)
        parent += '|'
    else:
        parent, leaf = '', path
    ns = ''
    if ':' in leaf:
        ns = leaf.rsplit(':', 1)[0] + ':'
    return parent, ns, leaf


def _bare(path):
    return _split(path)[2]


def _exists(path):
    return bool(cmds.ls(path))


class HighLowPivotTool(object):
    def __init__(self):
        self.high_objs = []
        self.low_objs = []
        self.create_ui()

    def create_ui(self):
        if cmds.window(WINDOW_NAME, exists=True):
            cmds.deleteUI(WINDOW_NAME, window=True)
        self.win = cmds.window(
            WINDOW_NAME, title=u"高低模自动匹配", width=240,
            sizeable=True, resizeToFitChildren=True)
        col = cmds.columnLayout(adjustableColumn=True, rowSpacing=4)

        row = cmds.rowLayout(numberOfColumns=2, columnWidth2=(70, 150))
        cmds.text(label=u"枢轴容差:")
        self.tol_field = cmds.textField(text="0.001", width=150)
        cmds.setParent('..')

        row = cmds.rowLayout(numberOfColumns=2, columnWidth2=(70, 150))
        cmds.text(label=u"尺寸倍数:")
        self.ratio_field = cmds.textField(text="2", width=150)
        cmds.setParent('..')

        row = cmds.rowLayout(numberOfColumns=3, columnWidth3=(73, 73, 73))
        cmds.button(label=u"设置高模", command=self.do_set_high, height=22)
        cmds.button(label=u"设置低模", command=self.do_set_low, height=22)
        cmds.button(label=u"清空", command=self.do_clear, height=22)
        cmds.setParent('..')

        self.info_txt = cmds.text(label=u"高模: 0    低模: 0", align="center")
        cmds.separator(style="in", height=6)

        row = cmds.rowLayout(numberOfColumns=2, columnWidth2=(95, 125))
        cmds.button(label=u"开始匹配", command=self.do_match, height=24)
        self.mode_menu = cmds.optionMenu(width=125)
        cmds.menuItem(label=u"自动匹配")
        cmds.menuItem(label=u"强制匹配")
        cmds.setParent('..')

        self.feedback_txt = cmds.text(label="", align="center", height=16)
        cmds.showWindow(self.win)
        self._refresh()

    def _is_mesh(self, path):
        return bool(cmds.listRelatives(path, shapes=True, type="mesh",
                                       noIntermediate=True))

    def _selected_meshes(self):
        sel = cmds.ls(selection=True, type="transform", long=True) or []
        return [m for m in sel if self._is_mesh(m)]

    def _feedback(self, msg):
        cmds.inViewMessage(amg=msg, pos="topCenter", fade=True, fadeStayTime=1200)
        cmds.text(self.feedback_txt, edit=True, label=msg)

    def _tolerance(self):
        try:
            t = cmds.textField(self.tol_field, query=True, text=True) or "0.001"
            return abs(float(t.replace(",", ".")))
        except Exception:
            self._feedback(u"枢轴容差格式错误")
            return None

    def _ratio(self):
        try:
            t = cmds.textField(self.ratio_field, query=True, text=True) or "2"
            r = abs(float(t.replace(",", ".")))
            if r < 1:
                r = 1
            return r
        except Exception:
            self._feedback(u"尺寸倍数格式错误")
            return None

    def _box_size(self, path):
        try:
            bb = cmds.exactWorldBoundingBox(path)
            return sorted((bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2]),
                          reverse=True)
        except Exception:
            return None

    def _size_ok(self, a, b, ratio):
        if a is None or b is None:
            return True
        for sa, sb in zip(a, b):
            big = max(sa, sb)
            small = min(sa, sb)
            if big <= 1e-6:
                continue
            if small <= 1e-6:
                return False
            if big / small > ratio:
                return False
        return True

    def _pivot(self, path):
        try:
            p = cmds.xform(path, query=True, rotatePivot=True, worldSpace=True)
            return (p[0], p[1], p[2])
        except Exception:
            return None

    def _faces(self, path):
        total = 0
        shapes = cmds.listRelatives(path, shapes=True, type="mesh",
                                    noIntermediate=True, fullPath=True) or []
        for s in shapes:
            try:
                n = cmds.polyEvaluate(s, face=True)
                if isinstance(n, dict):
                    n = n.get("face", 0)
                total += int(n)
            except Exception:
                pass
        return total

    def _base(self, leaf):
        base = ROLE_RE.sub("", leaf).strip()
        return base if base else leaf

    def _add_selected(self, target, other):
        meshes = self._selected_meshes()
        if not meshes:
            self._feedback(u"请先选中网格模型")
            return
        added = 0
        for m in meshes:
            for d in other[:]:
                if d["path"] == m:
                    other.remove(d)
            if any(d["path"] == m for d in target):
                continue
            target.append({"path": m, "leaf": _bare(m)})
            added += 1
        self._refresh()
        if added:
            self._feedback(u"已加入 %d 个" % added)

    def do_set_high(self, *args):
        self._add_selected(self.high_objs, self.low_objs)

    def do_set_low(self, *args):
        self._add_selected(self.low_objs, self.high_objs)

    def do_clear(self, *args):
        self.high_objs = []
        self.low_objs = []
        self._refresh()
        self._feedback(u"已清空")

    def _refresh(self):
        cmds.text(self.info_txt, edit=True,
                  label=u"高模: %d    低模: %d" % (len(self.high_objs),
                                                  len(self.low_objs)))

    def do_match(self, *args):
        mode = cmds.optionMenu(self.mode_menu, query=True, select=True)
        if mode == 1:
            self._auto_match()
        else:
            self._force_match()

    def _make_unique(self, ns, desired, planned):
        name = desired
        n = 1
        while _exists(ns + name) or (ns, name) in planned:
            name = desired + str(n)
            n += 1
        planned.add((ns, name))
        return name

    def _rename_batch(self, jobs):
        staged = []
        failed = []
        for old_path, desired in jobs:
            if not _exists(old_path):
                failed.append(old_path)
                continue
            parent, ns, _ = _split(old_path)
            staged.append({"old": old_path, "parent": parent, "ns": ns,
                           "desired": desired})
        for idx, s in enumerate(staged):
            tmp = "__hltmp_%04d" % idx
            tmp_full = s["parent"] + s["ns"] + tmp
            guard = 0
            while _exists(tmp_full) and guard < 20:
                tmp += "x"
                tmp_full = s["parent"] + s["ns"] + tmp
                guard += 1
            s["tmp"] = tmp
            try:
                cmds.rename(s["old"], s["tmp"])
            except Exception:
                failed.append(s["old"])
                s["skip"] = True
        mapping = {}
        planned = set()
        for s in staged:
            if s.get("skip"):
                continue
            final = self._make_unique(s["ns"], s["desired"], planned)
            tmp_full = s["parent"] + s["ns"] + s["tmp"]
            try:
                cmds.rename(tmp_full, final)
            except Exception:
                failed.append(s["old"])
                continue
            mapping[s["old"]] = s["parent"] + s["ns"] + final
        return mapping, failed

    def _auto_match(self):
        if self.high_objs or self.low_objs:
            self._feedback(u"已人工指定高/低模，请先清空")
            return
        tol = self._tolerance()
        if tol is None:
            return
        ratio = self._ratio()
        if ratio is None:
            return
        meshes = self._selected_meshes()
        if not meshes:
            self._feedback(u"请先选中网格模型")
            return
        data = []
        for m in meshes:
            pv = self._pivot(m)
            if pv is None:
                continue
            data.append({"path": m, "leaf": _bare(m), "pivot": pv,
                         "size": self._box_size(m), "faces": self._faces(m)})
        if not data:
            self._feedback(u"无法读取枢轴信息")
            return
        n = len(data)
        parent = list(range(n))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        for i in range(n):
            pi = data[i]["pivot"]
            for j in range(i + 1, n):
                pj = data[j]["pivot"]
                d = math.sqrt((pi[0] - pj[0]) ** 2 + (pi[1] - pj[1]) ** 2 +
                              (pi[2] - pj[2]) ** 2)
                if (d <= tol and
                        self._size_ok(data[i]["size"], data[j]["size"], ratio)):
                    union(i, j)
        groups = {}
        for i in range(n):
            groups.setdefault(find(i), []).append(i)

        jobs = []
        n_low = n_high = n_mid = 0
        for idxs in groups.values():
            if len(idxs) == 1:
                d = data[idxs[0]]
                base = self._base(d["leaf"])
                desired = base + "_mid"
                if d["leaf"] != desired:
                    jobs.append((d["path"], desired))
                n_mid += 1
            else:
                mem = [data[i] for i in idxs]
                mem.sort(key=lambda x: (x["faces"], x["leaf"]))
                low = mem[0]
                highs = mem[1:]
                base = self._base(low["leaf"])
                low_name = base + "_low"
                if low["leaf"] != low_name:
                    jobs.append((low["path"], low_name))
                n_low += 1
                for k, h in enumerate(highs):
                    if len(highs) == 1:
                        h_name = base + "_high"
                    else:
                        h_name = base + "_high%d" % (k + 1)
                    if h["leaf"] != h_name:
                        jobs.append((h["path"], h_name))
                    n_high += 1

        mapping, failed = self._rename_batch(jobs)
        msg = u"低模%d 高模%d 中模%d，改名%d 个" % (
            n_low, n_high, n_mid, len(mapping))
        if failed:
            msg += u"，失败 %d 个" % len(failed)
        self._feedback(msg)

    def _force_match(self):
        lows = [d["path"] for d in self.low_objs if _exists(d["path"])]
        highs = [d["path"] for d in self.high_objs if _exists(d["path"])]
        if not lows:
            self._feedback(u"请先设置低模")
            return
        tol = self._tolerance()
        if tol is None:
            return
        ratio = self._ratio()
        if ratio is None:
            return

        high_assign = {l: [] for l in lows}
        unattached = []
        if len(lows) == 1:
            high_assign[lows[0]] = highs
        else:
            low_pivots = {}
            low_sizes = {}
            for l in lows:
                low_pivots[l] = self._pivot(l)
                low_sizes[l] = self._box_size(l)
            for h in highs:
                hp = self._pivot(h)
                if hp is None:
                    unattached.append(h)
                    continue
                hs = self._box_size(h)
                best = None
                best_d = None
                for l, lp in low_pivots.items():
                    if lp is None:
                        continue
                    d = ((hp[0] - lp[0]) ** 2 + (hp[1] - lp[1]) ** 2 +
                         (hp[2] - lp[2]) ** 2) ** 0.5
                    if d > tol:
                        continue
                    if not self._size_ok(low_sizes[l], hs, ratio):
                        continue
                    if best_d is None or d < best_d:
                        best = l
                        best_d = d
                if best is not None:
                    high_assign[best].append(h)
                else:
                    unattached.append(h)

        jobs = []
        n_low = n_high = 0
        for l in lows:
            _, ns, leaf = _split(l)
            base = self._base(leaf)
            low_name = base + "_low"
            if leaf != low_name:
                jobs.append((l, low_name))
            n_low += 1
            h_info = []
            for h in high_assign.get(l) or []:
                if h in lows:
                    continue
                h_info.append({"path": h, "leaf": _bare(h),
                               "faces": self._faces(h)})
            h_info.sort(key=lambda x: (x["faces"], x["leaf"]))
            for k, hi in enumerate(h_info):
                if len(h_info) == 1:
                    h_name = base + "_high"
                else:
                    h_name = base + "_high%d" % (k + 1)
                if hi["leaf"] != h_name:
                    jobs.append((hi["path"], h_name))
                n_high += 1

        mapping, failed = self._rename_batch(jobs)

        def update_list(lst):
            for d in lst:
                if d["path"] in mapping:
                    new_p = mapping[d["path"]]
                    d["path"] = new_p
                    d["leaf"] = _bare(new_p)

        update_list(self.low_objs)
        update_list(self.high_objs)
        self._refresh()

        msg = u"低模%d 高模%d，改名%d 个" % (n_low, n_high, len(mapping))
        if len(lows) > 1 and unattached:
            msg += u"，%d 个高模未匹配到低模" % len(unattached)
        if failed:
            msg += u"，失败 %d 个" % len(failed)
        self._feedback(msg)


def run():
    tool = HighLowPivotTool()
    return tool


if __name__ == "__main__":
    try:
        run()
    except Exception:
        import traceback
        traceback.print_exc()
