# -*- coding: utf-8 -*-
"""netlib.py —— 抓网页 + 猜编码。只用标准库。

抓取这件事的真实难点从来不是"发请求"，而是这三件：
  1. 中文乱码（GBK / GB2312 / UTF-8 混着来）
  2. 403（没带正常的 User-Agent）
  3. 一次失败就整个崩掉（要重试，但别无限重试）
"""

import gzip
import os
import re
import ssl
import sys
import time
import zlib
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def force_utf8_stdout():
    """只在"输出被重定向到文件"时切 UTF-8。

    为什么：任务计划程序里 run_radar.bat 用 `>> run.log` 重定向输出，
    这时 Python 会用系统编码（中文 Windows 是 GBK）。日志里只要有 GBK
    编不了的字符，就会抛 UnicodeEncodeError，定时任务每天静默失败。

    但控制台里不能乱切：中文 Windows 的控制台是 GBK，
    强行输出 UTF-8 会把中文全变成乱码。控制台保持系统默认即可。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and stream.isatty():
                continue          # 控制台：保持系统编码，中文才不乱
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass

#: 这些状态码重试也没用，直接放弃
FATAL_CODES = {400, 401, 403, 404, 410}


def decode(raw, content_type=""):
    """字节 → 文本。按「响应头 → meta 标签 → 试 utf-8 → 试 gb18030」的顺序。"""
    candidates = []
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if m:
        candidates.append(m.group(1))
    m = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', raw[:4096], re.I)
    if m:
        candidates.append(m.group(1).decode("ascii", "ignore"))
    candidates += ["utf-8", "gb18030"]

    tried = set()
    for enc in candidates:
        enc = (enc or "").strip().lower()
        if not enc or enc in tried:
            continue
        tried.add(enc)
        # gb2312 / gbk 都是 gb18030 的子集；用超集解码不会漏字
        if enc in ("gb2312", "gbk"):
            enc = "gb18030"
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def _decompress(raw, encoding):
    encoding = (encoding or "").lower()
    try:
        if "gzip" in encoding or raw[:2] == b"\x1f\x8b":
            return gzip.decompress(raw)
        if "deflate" in encoding:
            return zlib.decompress(raw, -zlib.MAX_WBITS)
    except Exception:
        return raw
    return raw


def fetch(url, timeout=20, retries=2, referer=None):
    """抓一个 URL，返回 HTML 文本。失败抛 RuntimeError（带原因）。

    以 file:// 开头（或直接是一个已存在的本地路径）时读本地文件 ——
    这样"把页面另存为下来、离线调通、再上线"这条路也走得通。
    """
    if url.startswith("file://") or os.path.exists(url):
        path = url[7:] if url.startswith("file://") else url
        with open(path, "rb") as f:
            return decode(f.read())

    headers = {
        "User-Agent": UA,
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "image/avif,image/webp,*/*;q=0.8"),
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "close",          # 有时能躲开 keep-alive 的 502
    }
    if referer:
        headers["Referer"] = referer

    last = None
    relaxed = False        # 是否已经退到"不校验证书"的模式
    attempts = 0           # 只统计真正的失败重试；放宽证书那一次不算
    while True:
        try:
            req = Request(url, headers=headers)
            if relaxed:
                # 有些学校站/赛事官网的证书链不完整：浏览器会自动补中间证书，
                # Python 不会，于是报 CERTIFICATE_VERIFY_FAILED。
                # 我们只读公开页面、不提交任何信息，所以退一步允许不校验证书。
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                resp = urlopen(req, timeout=timeout, context=ctx)
            else:
                resp = urlopen(req, timeout=timeout)
            with resp:
                raw = resp.read()
                raw = _decompress(raw, resp.headers.get("Content-Encoding", ""))
                return decode(raw, resp.headers.get("Content-Type", ""))
        except ssl.SSLError as e:
            if not relaxed:
                relaxed = True
                continue
            last = e
        except HTTPError as e:
            last = e
            if e.code in FATAL_CODES:
                break
        except (URLError, TimeoutError, OSError) as e:
            if not relaxed and ("CERTIFICATE" in str(e).upper()
                                or "SSL" in str(e).upper()):
                relaxed = True
                continue
            last = e

        attempts += 1
        if attempts > retries:
            break
        time.sleep(1.5 * attempts)          # 退避，也顺便"礼貌"一点

    raise RuntimeError(f"抓取失败 {url} → {last}")


def is_spa(html):
    """粗判：这页是不是空壳（内容全靠 JS 渲染）。"""
    low = html.lower()
    if len(html) < 1500:
        pass
    markers = ("id=\"app\"", "id='app'", "__nuxt__", "__next_data__",
               "window.__initial_state__", "ng-app", "id=\"root\"")
    return any(mk in low for mk in markers)
