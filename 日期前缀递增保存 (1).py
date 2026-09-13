import maya.cmds as cmds
import os
import re
import shutil
from datetime import datetime


EXT = "ma"


def prefix_increment_save():
    current_path = cmds.file(q=True, sceneName=True)
    if not current_path:
        cmds.SaveSceneAs()
        return

    folder = os.path.dirname(current_path)
    current_basename = os.path.basename(current_path)

    now = datetime.now()
    date_prefix = now.strftime("%Y%m%d_%H%M")

    # 匹配两种格式：
    #   正式版： 20260821_2328_0042_法线查看.ma
    #   Edit版： 20260821_2328_0042Edit_法线查看.ma
    existing_pattern = re.compile(
        r"^(\d{8}_\d{4})_(\d{4})(Edit)?_(.+)\.(ma|mb)$",
        re.IGNORECASE
    )

    m = existing_pattern.match(current_basename)
    if m:
        core_name = m.group(4)
        current_num = int(m.group(2))
        is_edit = m.group(3) is not None
    else:
        core_name = os.path.splitext(current_basename)[0]
        current_num = 0
        is_edit = False

    # ===== 新增：每次运行都弹出窗口，让用户设置描述名（尾缀） =====
    result = cmds.promptDialog(
        title="递增保存 - 设置描述名",
        message="请输入文件描述名（尾缀）：",
        text=core_name,
        button=["确定", "取消"],
        defaultButton="确定",
        cancelButton="取消",
        dismissString="取消"
    )
    if result == "取消":
        print("用户取消了保存")
        return
    new_core_name = cmds.promptDialog(query=True, text=True).strip()
    if not new_core_name:
        cmds.warning("描述名不能为空，已取消保存")
        return

    # 计算正式版序号和下一个 Edit 序号：
    #   如果当前是 Edit(N) -> 正式版序号为 N，新 Edit 为 N+1
    #   如果当前是 正式版(N) -> 正式版序号为 N+1（升级保存），新 Edit 为 N+2
    #   如果当前是 原始文件(无序号) -> 正式版序号为 1，新 Edit 为 2
    if is_edit:
        official_num = current_num
        edit_num = current_num + 1
    else:
        if current_num == 0:
            official_num = 1
        else:
            official_num = current_num + 1
        edit_num = official_num + 1

    # 扫描目录（基于新描述名）防止序号冲突，取最大序号做兜底
    scan_pattern = re.compile(
        r"^\d{8}_\d{4}_(\d{4})(?:Edit)?_" + re.escape(new_core_name) + r"\.(ma|mb)$",
        re.IGNORECASE
    )
    max_scan_num = 0
    for f in os.listdir(folder):
        sm = scan_pattern.match(f)
        if sm:
            n = int(sm.group(1))
            if n > max_scan_num:
                max_scan_num = n

    # 如果扫描到的最大序号 >= 我们计算的序号，则进行兜底修正
    if max_scan_num >= official_num:
        official_num = max_scan_num + 1
        edit_num = official_num + 1

    # 新正式版文件名（当前时间 + official_num）
    official_filename = "%s_%04d_%s.%s" % (date_prefix, official_num, new_core_name, EXT)
    official_full_path = os.path.join(folder, official_filename)

    # 新 Edit 版文件名（同时间 + edit_num，追加 Edit 标记）
    edit_filename = "%s_%04dEdit_%s.%s" % (date_prefix, edit_num, new_core_name, EXT)
    edit_full_path = os.path.join(folder, edit_filename)

    # 步骤1：将当前场景保存为新正式版（重命名 + 保存）
    cmds.file(rename=official_full_path)
    cmds.file(save=True, type="mayaAscii" if EXT == "ma" else "mayaBinary")
    print("Saved (正式版): %s" % official_full_path)

    # 步骤1.5：如果当前打开的是 Edit 版，说明它已被"升级为正式版"
    #         则删除磁盘上原来的那个 Edit 文件（只删本次打开的这一个，历史Edit不动）
    if is_edit and os.path.exists(current_path) and current_path != official_full_path:
        try:
            os.remove(current_path)
            print("Removed (已升级的旧Edit): %s" % os.path.basename(current_path))
        except OSError as e:
            print("Warning: 无法删除旧 Edit 文件 %s: %s" % (current_path, e))

    # 步骤2：复制正式版 -> 新 Edit 版（写盘，文件夹中会多一个 Edit 文件）
    shutil.copy2(official_full_path, edit_full_path)
    print("Copied (Edit版): %s" % edit_full_path)

    # 步骤3：将 Maya 当前场景切换为新 Edit 版（仅内存中改名，后续编辑在新 Edit 上）
    cmds.file(rename=edit_full_path)
    print("当前编辑已切换为: %s" % edit_full_path)


prefix_increment_save()
