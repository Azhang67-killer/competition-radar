# -*- coding: utf-8 -*-
"""检查那些"不是 Python 代码、但决定你能不能跑起来"的文件。

为什么需要：我第一版把 .bat 写成了 LF 换行，cmd.exe 只认 CRLF，
双击后满屏 `'not' 不是内部或外部命令` —— 代码没错，但项目对用户是坏的。

跑法：
    python tests/test_files.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f"   {detail}" if detail and not cond else ""))


def read_bytes(name):
    with open(os.path.join(ROOT, name), "rb") as f:
        return f.read()


def test_bat(name, must_be_ascii):
    print(f"\n[{name}]")
    if not os.path.exists(os.path.join(ROOT, name)):
        check(f"{name} 存在", False)
        return
    data = read_bytes(name)
    check("存在", True)
    # cmd.exe 按字节解析，LF-only 会解析错乱
    only_lf = b"\n" in data.replace(b"\r\n", b"")
    check("用 CRLF 换行（cmd.exe 的要求）", not only_lf, "发现裸 LF")
    if must_be_ascii:
        try:
            data.decode("ascii")
            check("纯 ASCII（避免不同代码页下乱码）", True)
        except UnicodeDecodeError:
            check("纯 ASCII（避免不同代码页下乱码）", False, "含非 ASCII 字节")


def test_sources():
    print("\n[sources.py]")
    from sources import SOURCES
    enabled = [s for s in SOURCES if s.get("enabled")]
    check("至少启用了一个源", bool(enabled), str(len(enabled)))
    for s in enabled:
        url = (s.get("url") or "").strip()
        check(f"「{s.get('name')}」填了 http 开头的 url",
              url.startswith("http"), url[:40])


def test_entry_files():
    print("\n[入口文件]")
    for name in ("radar.py", "radar_ui.py", "probe.py", "menu.py", "extract.py",
                 "netlib.py", "sources.py", "icon.ico", "make_shortcut.py",
                 "history.py", "学长参赛记录.md", "AI学院赛事清单.md",
                 "ranking.py", "ranking_data.py", "赛事客观排名.md"):
        check(f"{name} 存在", os.path.exists(os.path.join(ROOT, name)))
    for name in ("tests/test_extract.py", "tests/test_pipeline.py",
                 "tests/test_files.py", "tests/test_ui.py"):
        check(f"{name} 存在", os.path.exists(os.path.join(ROOT, name)))


def test_icon():
    """图标格式回归检查。

    踩过的坑：只含 PNG 压缩条目的 .ico，Windows 外壳在小尺寸上不认，
    桌面快捷方式会显示成一张白纸。ExtractIconEx 却抽得出来，所以极难查。
    """
    print("\n[icon.ico]")
    path = os.path.join(ROOT, "icon.ico")
    if not os.path.exists(path):
        check("icon.ico 存在", False)
        return
    data = read_bytes("icon.ico")
    import struct
    reserved, itype, count = struct.unpack("<HHH", data[:6])
    check("是合法 ICO（type=1）", reserved == 0 and itype == 1)
    check("至少 5 个尺寸", count >= 5, str(count))

    small_dib = False
    for i in range(count):
        off = 6 + i * 16
        w, h, _c, _r, _p, _bpp, size, offset = struct.unpack("<BBBBHHII", data[off:off + 16])
        w = w or 256
        payload = data[offset:offset + size]
        is_png = payload[:8] == b"\x89PNG\r\n\x1a\n"
        if w <= 32 and not is_png:
            small_dib = True
    check("小尺寸用 BMP/DIB 而不是 PNG（否则外壳显示白纸）", small_dib)


def main():
    test_bat("双击启动.bat", must_be_ascii=True)
    test_bat("run_radar.bat", must_be_ascii=True)
    test_bat("重建桌面图标.bat", must_be_ascii=True)
    test_sources()
    test_entry_files()
    test_icon()
    print("\n" + "=" * 56)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    for f in FAIL:
        print("  - " + f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
