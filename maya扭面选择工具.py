# -*- coding: utf-8 -*-
import os
import sys
import math

try:
    import maya.cmds as cmds
    import maya.mel as mel
    from maya.api import OpenMaya as om
    _HAS_MAYA = True
except ImportError:
    cmds = None
    mel = None
    om = None
    _HAS_MAYA = False

DEFAULT_SCORE_THRESHOLD = 0.0
DEFAULT_TWIST_THRESHOLD = 15.0
TWIST_FULL_DEG = 25.0
ASPECT_FULL = 4.0
SKEW_FULL_DEG = 60.0
REPORT_LIMIT = 200
_EPS = 1e-10

_WIN = "twistFaceToolWin"
_SHELF_BTN = "twistFaceToolShelfBtn"
_WEIGHTS = (("twist", 0.40),
            ("angle", 0.20),
            ("aspect", 0.15),
            ("skew", 0.15),
            ("area", 0.10))


def _clamp(v, lo=0.0, hi=1.0):
    if v < lo:
        return lo
    if v > hi:
        return hi
    return v


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _length(v):
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _mid(a, b):
    return ((a[0] + b[0]) * 0.5,
            (a[1] + b[1]) * 0.5,
            (a[2] + b[2]) * 0.5)


def _angle_deg(a, b, unsigned=False):
    la = _length(a)
    lb = _length(b)
    if la <= _EPS or lb <= _EPS:
        return None
    c = _clamp(_dot(a, b) / (la * lb), -1.0, 1.0)
    if unsigned:
        c = abs(c)
    return math.degrees(math.acos(c))


def _tri_normal_area(a, b, c):
    n = _cross(_sub(b, a), _sub(c, a))
    ln = _length(n)
    if ln <= _EPS:
        return None, 0.0
    return (n[0] / ln, n[1] / ln, n[2] / ln), ln * 0.5


def _invalid(reason):
    return {"valid": False, "reason": reason}


def compute_quad_metrics(points):
    if points is None or len(points) != 4:
        return _invalid("not_quad")
    p = [(float(q[0]), float(q[1]), float(q[2])) for q in points]
    for q in p:
        if not all(math.isfinite(x) for x in q):
            return _invalid("non_finite")

    edges = [_sub(p[(i + 1) % 4], p[i]) for i in range(4)]
    if any(_length(e) <= 1e-9 for e in edges):
        return _invalid("zero_edge")

    n012, a012 = _tri_normal_area(p[0], p[1], p[2])
    n023, a023 = _tri_normal_area(p[0], p[2], p[3])
    n123, a123 = _tri_normal_area(p[1], p[2], p[3])
    n130, a130 = _tri_normal_area(p[1], p[3], p[0])
    if n012 is None or n023 is None or n123 is None or n130 is None:
        return _invalid("zero_area")

    fold_a = _angle_deg(n012, n023, unsigned=True)
    fold_b = _angle_deg(n123, n130, unsigned=True)
    twist = (fold_a + fold_b) * 0.5

    m01 = _mid(p[0], p[1])
    m12 = _mid(p[1], p[2])
    m23 = _mid(p[2], p[3])
    m30 = _mid(p[3], p[0])
    u = _sub(m23, m01)
    v = _sub(m30, m12)
    lu = _length(u)
    lv = _length(v)
    if lu <= _EPS or lv <= _EPS:
        return _invalid("degenerate_mid")
    mid_angle = _angle_deg(u, v)
    if mid_angle is None:
        return _invalid("degenerate_mid")
    skew = abs(90.0 - mid_angle)
    aspect = max(lu, lv) / min(lu, lv)

    corners = []
    for i in range(4):
        ang = _angle_deg(_sub(p[(i + 1) % 4], p[i]),
                         _sub(p[(i - 1) % 4], p[i]))
        if ang is None:
            return _invalid("zero_corner")
        corners.append(ang)
    min_angle = min(corners)
    max_angle = max(corners)

    def _ratio(x, y):
        return min(x, y) / max(x, y) if max(x, y) > _EPS else 0.0

    area_ratio = (_ratio(a012, a023) + _ratio(a123, a130)) * 0.5

    penalties = {
        "twist": _clamp(twist / TWIST_FULL_DEG),
        "angle": _clamp(max(abs(min_angle - 90.0), abs(max_angle - 90.0)) / 90.0),
        "aspect": _clamp((aspect - 1.0) / (ASPECT_FULL - 1.0)),
        "skew": _clamp(skew / SKEW_FULL_DEG),
        "area": _clamp(1.0 - area_ratio),
    }
    bad = sum(w * penalties[k] for k, w in _WEIGHTS)
    score = 100.0 * (1.0 - _clamp(bad))

    return {
        "valid": True,
        "reason": "",
        "twist": twist,
        "foldA": fold_a,
        "foldB": fold_b,
        "aspect": aspect,
        "skew": skew,
        "minAngle": min_angle,
        "maxAngle": max_angle,
        "areaRatio": area_ratio,
        "penalties": penalties,
        "score": score,
    }


def is_problem_face(metrics,
                    score_thr=0.0,
                    twist_thr=DEFAULT_TWIST_THRESHOLD):
    if not metrics.get("valid"):
        return True
    if metrics["twist"] > twist_thr:
        return True
    if score_thr and score_thr > 0.0 and metrics["score"] < score_thr:
        return True
    return False


def _require_maya():
    if not _HAS_MAYA:
        raise RuntimeError("此功能只能在 Maya 内运行")


def _mesh_dag(node):
    if isinstance(node, om.MDagPath):
        dag = om.MDagPath(node)
    else:
        sel = om.MSelectionList()
        sel.add(node)
        dag = sel.getDagPath(0)
    if dag.apiType() != om.MFn.kMesh:
        dag.extendToShape()
    if dag.apiType() != om.MFn.kMesh:
        raise RuntimeError("对象不是网格: %s" % node)
    return dag


def _selected_mesh_dags():
    items = cmds.ls(selection=True, long=True, flatten=True) or []
    nodes = []
    seen = set()
    for item in items:
        node = item.split(".", 1)[0]
        if node not in seen:
            seen.add(node)
            nodes.append(node)
    sel = om.MSelectionList()
    for node in nodes:
        try:
            sel.add(node)
        except Exception:
            continue
    dags = []
    for i in range(sel.length()):
        try:
            dag = sel.getDagPath(i)
        except Exception:
            continue
        if dag.apiType() == om.MFn.kMesh:
            dags.append(dag)
            continue
        try:
            d2 = om.MDagPath(dag)
            d2.extendToShape()
            if d2.apiType() == om.MFn.kMesh:
                dags.append(d2)
        except Exception:
            continue
    return dags


def _mesh_label(dag):
    try:
        d = om.MDagPath(dag)
        if d.apiType() == om.MFn.kMesh:
            d.pop()
        label = d.partialPathName()
        if label:
            return label
    except Exception:
        pass
    return dag.partialPathName()


def _pt(mpt):
    return (mpt.x, mpt.y, mpt.z)


def analyze_mesh(node=None, verbose=True):
    _require_maya()
    if node is None:
        dags = _selected_mesh_dags()
        if not dags:
            raise RuntimeError("未选择网格，请先选择一个或多个网格")
        dag = dags[0]
    else:
        dag = _mesh_dag(node)

    results = []
    skipped = 0
    degenerate = 0
    label = _mesh_label(dag)
    it = om.MItMeshPolygon(dag)
    while not it.isDone():
        idx = it.index()
        if it.polygonVertexCount() != 4:
            skipped += 1
        else:
            pts = [_pt(it.point(i, om.MSpace.kWorld)) for i in range(4)]
            metrics = compute_quad_metrics(pts)
            metrics["index"] = idx
            results.append(metrics)
            if not metrics["valid"]:
                degenerate += 1
                if verbose:
                    print("f[%d] 退化面(%s)" % (idx, metrics["reason"]))
            elif verbose:
                print("f[%d] 扭曲=%.2f° 总分=%.1f"
                      % (idx, metrics["twist"], metrics["score"]))
        it.next()

    if verbose:
        print("[%s] 四边面 %d，非四边跳过 %d，退化 %d"
              % (label, len(results), skipped, degenerate))
    return results


def print_report(name, results,
                 score_thr=0.0,
                 twist_thr=DEFAULT_TWIST_THRESHOLD):
    valid = [r for r in results if r.get("valid")]
    degener = [r for r in results if not r.get("valid")]
    bad = [r for r in valid if is_problem_face(r, score_thr, twist_thr)]

    print("=" * 72)
    print("网格: %s | 四边面: %d | 退化面: %d"
          % (name, len(results), len(degener)))
    if score_thr and score_thr > 0.0:
        print("判定标准: 扭曲 > %.1f° 或 总分 < %.0f" % (twist_thr, score_thr))
    else:
        print("判定标准: 扭曲 > %.1f°（总分阈值未启用）" % twist_thr)
    print("%-8s %8s %8s %8s %8s %8s %8s %8s"
          % ("面", "扭曲°", "长宽比", "歪斜°", "最小角", "最大角", "面积比", "总分"))

    if len(valid) <= REPORT_LIMIT:
        rows = valid
    else:
        rows = sorted(valid, key=lambda r: r["score"])[:10]
        print("(面数超过 %d，仅列总分最低的 10 个)" % REPORT_LIMIT)
    for r in rows:
        print("%-8s %8.2f %8.2f %8.2f %8.1f %8.1f %8.2f %8.1f"
              % ("f[%d]" % r["index"], r["twist"], r["aspect"], r["skew"],
                 r["minAngle"], r["maxAngle"], r["areaRatio"], r["score"]))

    if valid:
        n = float(len(valid))
        print("平均: 扭曲=%.2f° 长宽比=%.2f 歪斜=%.2f 总分=%.1f | 最低总分=%.1f"
              % (sum(r["twist"] for r in valid) / n,
                 sum(r["aspect"] for r in valid) / n,
                 sum(r["skew"] for r in valid) / n,
                 sum(r["score"] for r in valid) / n,
                 min(r["score"] for r in valid)))

    bad_names = ["f[%d]" % r["index"] for r in bad]
    deg_names = ["f[%d](%s)" % (r["index"], r.get("reason", "?"))
                 for r in degener]
    print("问题面: %d 个 %s%s"
          % (len(bad), " ".join(bad_names[:30]),
             " ..." if len(bad_names) > 30 else ""))
    if deg_names:
        print("退化面: %d 个 %s%s"
              % (len(deg_names), " ".join(deg_names[:30]),
                 " ..." if len(deg_names) > 30 else ""))
    return len(bad) + len(degener)


def analyze_selected(score_thr=0.0,
                     twist_thr=DEFAULT_TWIST_THRESHOLD,
                     verbose=False):
    _require_maya()
    dags = _selected_mesh_dags()
    if not dags:
        cmds.warning("请先选择一个或多个网格")
        return []
    all_results = []
    for dag in dags:
        results = analyze_mesh(dag, verbose=verbose)
        print_report(_mesh_label(dag), results, score_thr, twist_thr)
        all_results.append((dag, results))
    return all_results


def select_problem_faces(score_thr=0.0,
                         twist_thr=DEFAULT_TWIST_THRESHOLD,
                         nodes=None,
                         verbose=False):
    _require_maya()
    if nodes is None:
        dags = _selected_mesh_dags()
    else:
        dags = [_mesh_dag(n) for n in nodes]
    if not dags:
        cmds.warning("请先选择一个或多个网格")
        return 0

    sel = om.MSelectionList()
    total = 0
    for dag in dags:
        results = analyze_mesh(dag, verbose=verbose)
        indices = [r["index"] for r in results
                   if is_problem_face(r, score_thr, twist_thr)]
        if indices:
            comp_fn = om.MFnSingleIndexedComponent()
            comp = comp_fn.create(om.MFn.kMeshPolygonComponent)
            comp_fn.addElements(om.MIntArray(indices))
            sel.add((dag, comp))
            total += len(indices)

    om.MGlobal.setActiveSelectionList(sel)
    if score_thr and score_thr > 0.0:
        rule = "扭曲>%.1f° 或 总分<%.0f" % (twist_thr, score_thr)
    else:
        rule = "扭曲>%.1f°" % twist_thr
    if total:
        print("已选择问题面 %d 个（%s，含退化面）" % (total, rule))
    else:
        print("未发现问题面（判定标准: %s）" % rule)
    return total


def show_ui():
    _require_maya()
    if cmds.window(_WIN, exists=True):
        cmds.deleteUI(_WIN)
    win = cmds.window(_WIN, title="扭曲面检测", widthHeight=(292, 196),
                      sizeable=False)
    cmds.columnLayout(adjustableColumn=True, rowSpacing=6,
                      columnOffset=("both", 8))
    cmds.separator(height=2, style="none")
    cmds.text(label="默认只按扭曲度判定；总分阈值填0为不启用",
              align="left")
    cmds.text(label="先在场景选择一个或多个网格", align="left")
    score_field = cmds.floatFieldGrp(
        numberOfFields=1, label="总分阈值(0=不启用)",
        value1=0.0, precision=0,
        columnWidth2=(126, 60))
    twist_field = cmds.floatFieldGrp(
        numberOfFields=1, label="扭曲阈值(度)",
        value1=DEFAULT_TWIST_THRESHOLD, precision=1,
        columnWidth2=(126, 60))
    status = cmds.text(label="就绪", align="left")
    cmds.rowLayout(numberOfColumns=3,
                   columnWidth3=(80, 80, 80),
                   adjustableColumn=3)
    cmds.button(label="计算并报告",
                command=lambda *_: _ui_report(score_field, twist_field, status))
    cmds.button(label="选择问题面",
                command=lambda *_: _ui_select(score_field, twist_field, status))
    cmds.button(label="清除选择",
                command=lambda *_: _ui_clear(status))
    cmds.showWindow(win)
    return win


def _thresholds(score_field, twist_field):
    return (cmds.floatFieldGrp(score_field, query=True, value1=True),
            cmds.floatFieldGrp(twist_field, query=True, value1=True))


def _ui_report(score_field, twist_field, status):
    score_thr, twist_thr = _thresholds(score_field, twist_field)
    dags = _selected_mesh_dags()
    if not dags:
        cmds.text(status, edit=True, label="未选择网格")
        cmds.warning("请先选择一个或多个网格")
        return
    total_bad = 0
    for dag in dags:
        results = analyze_mesh(dag, verbose=False)
        total_bad += print_report(_mesh_label(dag), results,
                                  score_thr, twist_thr)
    cmds.text(status, edit=True,
              label="完成: 问题面 %d 个，详见脚本编辑器" % total_bad)


def _ui_select(score_field, twist_field, status):
    score_thr, twist_thr = _thresholds(score_field, twist_field)
    dags = _selected_mesh_dags()
    if not dags:
        cmds.text(status, edit=True, label="未选择网格")
        cmds.warning("请先选择一个或多个网格")
        return
    count = select_problem_faces(score_thr, twist_thr, nodes=dags)
    cmds.text(status, edit=True, label="已选择问题面 %d 个" % count)


def _ui_clear(status):
    cmds.select(clear=True)
    cmds.text(status, edit=True, label="已清除选择")


def install_shelf_button():
    _require_maya()
    try:
        top_level = mel.eval("$tmp=$gShelfTopLevel")
        current = cmds.tabLayout(top_level, query=True, selectTab=True)
    except Exception:
        return False
    full = current + "|" + _SHELF_BTN
    if cmds.shelfButton(full, exists=True):
        return True
    cmds.shelfButton(
        _SHELF_BTN, parent=current,
        image="polySpin.png", annotation="扭曲面检测",
        label="扭曲面", style="iconOnly",
        command="import twistFaceTool; twistFaceTool.show_ui()")
    return True


def uninstall_shelf_button():
    if not _HAS_MAYA:
        return
    try:
        shelves = cmds.shelfLayout("ShelfLayout",
                                   query=True, childArray=True) or []
    except Exception:
        return
    for shelf in shelves:
        full = shelf + "|" + _SHELF_BTN
        if cmds.shelfButton(full, exists=True):
            cmds.deleteUI(full)


def initializePlugin(plugin):
    plugin_dir = os.path.dirname(os.path.abspath(__file__))
    if plugin_dir not in sys.path:
        sys.path.append(plugin_dir)
    install_shelf_button()
    print("twistFaceTool 已加载: import twistFaceTool; twistFaceTool.show_ui()")


def finalizePlugin(plugin):
    uninstall_shelf_button()


def _selftest():
    cases = []

    def case(name, pts, checker):
        cases.append((name, pts, checker))

    case("默认规则不标记平面",
         ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)),
         lambda m: m["valid"] and not is_problem_face(m))

    case("平面正方形",
         ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)),
         lambda m: (m["valid"]
                    and abs(m["twist"]) < 1e-6
                    and abs(m["skew"]) < 1e-6
                    and abs(m["aspect"] - 1.0) < 1e-6
                    and abs(m["minAngle"] - 90.0) < 1e-6
                    and abs(m["maxAngle"] - 90.0) < 1e-6
                    and abs(m["areaRatio"] - 1.0) < 1e-6
                    and abs(m["score"] - 100.0) < 1e-6))

    case("扭曲鞍形面",
         ((-1, -1, 0.3), (1, -1, -0.3), (1, 1, 0.3), (-1, 1, -0.3)),
         lambda m: (m["valid"]
                    and m["twist"] > 20.0
                    and abs(m["foldA"] - m["foldB"]) < 1e-6
                    and m["score"] < 80.0
                    and is_problem_face(m)))

    case("平面凹四边形",
         ((0, 0, 0), (2, 2, 0), (0, 4, 0), (1, 2, 0)),
         lambda m: (m["valid"]
                    and abs(m["twist"]) < 1e-6
                    and not is_problem_face(m)))

    case("平面细长扇形面",
         ((0, 0, 0), (10, 0.2, 0), (10, 0.8, 0), (0, 1, 0)),
         lambda m: (m["valid"]
                    and abs(m["twist"]) < 1e-6
                    and m["aspect"] > 8.0
                    and m["score"] < 85.0
                    and not is_problem_face(m)))

    case("平面斜细长面",
         ((0, 0, 0), (10, 2, 0), (11, 2, 0), (1, 0, 0)),
         lambda m: (m["valid"]
                    and abs(m["twist"]) < 1e-6
                    and m["score"] < 60.0
                    and not is_problem_face(m)))

    case("细长矩形10比1",
         ((0, 0, 0), (10, 0, 0), (10, 1, 0), (0, 1, 0)),
         lambda m: (m["valid"]
                    and abs(m["twist"]) < 1e-6
                    and abs(m["aspect"] - 10.0) < 1e-4
                    and abs(m["minAngle"] - 90.0) < 1e-6))

    case("45度斜平行四边形",
         ((0, 0, 0), (1, 1, 0), (4, 1, 0), (3, 0, 0)),
         lambda m: (m["valid"]
                    and abs(m["skew"] - 45.0) < 1e-6
                    and abs(m["minAngle"] - 45.0) < 1e-6
                    and abs(m["maxAngle"] - 135.0) < 1e-6))

    case("共线退化面",
         ((0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)),
         lambda m: not m["valid"] and m["reason"] == "zero_area")

    case("重合顶点退化面",
         ((0, 0, 0), (0, 0, 0), (1, 1, 0), (0, 1, 0)),
         lambda m: not m["valid"] and m["reason"] == "zero_edge")

    case("非法数值面",
         ((0, 0, 0), (1, 0, 0), (float("nan"), 1, 0), (0, 1, 0)),
         lambda m: not m["valid"] and m["reason"] == "non_finite")

    passed = 0
    for i, (name, pts, checker) in enumerate(cases):
        m = compute_quad_metrics(pts)
        if m["valid"]:
            line = ("f[%d] %-14s 扭曲=%6.2f° 长宽比=%5.2f 歪斜=%5.2f "
                    "角=%5.1f~%5.1f 面积比=%.2f 总分=%5.1f"
                    % (i, name, m["twist"], m["aspect"], m["skew"],
                       m["minAngle"], m["maxAngle"], m["areaRatio"],
                       m["score"]))
        else:
            line = "f[%d] %-14s 退化(%s)" % (i, name, m["reason"])
        good = False
        try:
            good = checker(m)
        except Exception:
            good = False
        passed += 1 if good else 0
        print(line + "  " + ("PASS" if good else "FAIL"))

    print("-" * 60)
    print("自检结果: %d/%d 通过" % (passed, len(cases)))
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    if _HAS_MAYA:
        try:
            import maya.utils
            maya.utils.executeDeferred(show_ui)
        except Exception:
            show_ui()
    else:
        sys.exit(_selftest())
