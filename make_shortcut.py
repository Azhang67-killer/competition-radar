# -*- coding: utf-8 -*-
"""make_shortcut.py —— 在桌面创建（或修复）竞赛雷达的快捷方式。

为什么要单独一个脚本：桌面图标这条路踩了不少坑，结论是——

    **图标文件不能放在项目文件夹里。**

资源管理器（外壳）读不到工作区内图标文件（这个工作区带沙箱的低完整性标签），
表现就是桌面图标变成一张白纸。而放到 C:\\Windows 里的系统图标就正常。
所以这里把图标复制到 %LOCALAPPDATA%\\CompetitionRadar\\radar.ico，
再让快捷方式指向它。

移动过项目文件夹、或者图标又变白纸了，双击「重建桌面图标.bat」重跑一次即可。
"""

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ICON_SRC = os.path.join(HERE, "icon.ico")
ICON_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                        "CompetitionRadar")
ICON_DST = os.path.join(ICON_DIR, "radar.ico")
BAT = os.path.join(HERE, "双击启动.bat")
LNK_NAME = "竞赛信息雷达.lnk"


def desktop_dir():
    """桌面路径。OneDrive 接管的机器上也能拿对。"""
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetFolderPath('Desktop')"],
        capture_output=True, text=True, errors="replace")
    path = (out.stdout or "").strip()
    return path if os.path.isdir(path) else os.path.join(os.path.expanduser("~"), "Desktop")


def copy_icon():
    os.makedirs(ICON_DIR, exist_ok=True)
    shutil.copyfile(ICON_SRC, ICON_DST)
    return os.path.getsize(ICON_DST)


def make_lnk(lnk_path):
    ps = "; ".join([
        "$ws = New-Object -ComObject WScript.Shell",
        '$s = $ws.CreateShortcut("%s")' % lnk_path,
        '$s.TargetPath = "%s"' % BAT,
        '$s.WorkingDirectory = "%s"' % HERE,
        '$s.IconLocation = "%s,0"' % ICON_DST,
        "$s.Description = '竞赛信息雷达 · 每天一封邮件'",
        "$s.WindowStyle = 7",
        "$s.Save()",
    ])
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True, errors="replace")
    return r.returncode == 0, (r.stderr or "").strip()


def refresh_cache():
    ie = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                      "System32", "ie4uinit.exe")
    if os.path.exists(ie):
        subprocess.run([ie, "-show"], capture_output=True)


def main():
    print("=" * 56)
    print("  为竞赛雷达创建桌面快捷方式")
    print("=" * 56)

    if not os.path.exists(ICON_SRC):
        print("\n[错误] 找不到 icon.ico，请确认文件和本脚本在同一目录。")
        return 1
    if not os.path.exists(BAT):
        print("\n[错误] 找不到 双击启动.bat，请确认文件和本脚本在同一目录。")
        return 1

    size = copy_icon()
    print("\n图标已准备：%s（%d 字节）" % (ICON_DST, size))

    desktop = desktop_dir()
    lnk = os.path.join(desktop, LNK_NAME)
    ok, err = make_lnk(lnk)
    if not ok:
        print("[错误] 创建快捷方式失败：%s" % err)
        return 1
    print("快捷方式已创建：%s" % lnk)

    refresh_cache()
    print("\n完成。桌面上的「竞赛信息雷达」现在应该显示雷达图标了。")
    print("如果还是白纸：注销再登录一次，或按 F5 刷新桌面。")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace") if hasattr(sys.stdout, "reconfigure") else None
    code = main()
    try:
        input("\n按回车关闭...")
    except (EOFError, KeyboardInterrupt):
        pass
    sys.exit(code)
