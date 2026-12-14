# -*- coding: utf-8 -*-
"""
TVBox 源工具链 · 公共模块
================================================================
纯 Python 标准库实现，不需要 pip install 任何东西。
Windows / macOS / Linux 均可直接运行。

提供：
  * http_get / http_get_json  带重试与证书降级的 HTTP 抓取
  * normalize_cms_api          苹果CMS(MacCMS) 接口地址规范化
  * is_private_host            内网 / 环回 / 占位地址安全校验
  * guess_cms_base             从任意 URL 反推 CMS 采集接口根地址
  * parallel_map               线程池并发映射
"""

import concurrent.futures
import ipaddress
import json
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

DEFAULT_TIMEOUT = 12

# 苹果CMS 的 provide/vod 接口路径特征
_CMS_RE = re.compile(r"/api\.php/provide/vod", re.I)

# 一些站点用 /api.php/provide/vod/at/xml/ 这种 XML 后缀，这里只取到 /provide/vod
_BAD_HOST_SUFFIX = (".local", ".internal", ".localhost", ".invalid", ".test")


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def http_get(url, timeout=DEFAULT_TIMEOUT, headers=None, binary=False):
    """
    GET 一个 URL。
    返回 (文本或字节, 耗时秒)。失败返回 (None, 耗时)。
    证书有问题时会用「不校验证书」再试一次（自建源工具常见场景）。
    """
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            **(headers or {}),
        },
    )
    ctx = ssl.create_default_context()
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read()
        cost = time.time() - started
        return (raw if binary else raw.decode("utf-8", "replace")), cost
    except Exception:
        pass
    # 第二次尝试：跳过证书校验（很多 CMS 站证书不规范）
    try:
        unverified = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=unverified) as resp:
            raw = resp.read()
        cost = time.time() - started
        return (raw if binary else raw.decode("utf-8", "replace")), cost
    except Exception:
        return None, time.time() - started


def http_get_status(url, timeout=DEFAULT_TIMEOUT, headers=None):
    """
    GET 并返回 (状态码, 文本, 耗时秒)。
    状态码为 None 表示连不上（超时 / DNS 失败 / 连接被拒）。
    用来区分「文件不存在(404)」和「线路不通」。
    """
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            **(headers or {}),
        },
    )
    ctx = ssl.create_default_context()
    started = time.time()
    for context in (ctx, ssl._create_unverified_context()):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
                raw = resp.read()
                return resp.status, raw.decode("utf-8", "replace"), time.time() - started
        except urllib.error.HTTPError as exc:
            # HTTP 错误码也算「拿到了响应」，内容有时是错误页，有时是正文
            try:
                raw = exc.read()
            except Exception:  # noqa: BLE001
                raw = b""
            return exc.code, raw.decode("utf-8", "replace"), time.time() - started
        except Exception:
            continue
    return None, "", time.time() - started


def http_get_json(url, timeout=DEFAULT_TIMEOUT, headers=None):
    """GET 并解析 JSON。成功返回 (对象, 耗时)，失败返回 (None, 耗时)。"""
    text, cost = http_get(url, timeout=timeout, headers=headers)
    if not text:
        return None, cost
    try:
        return json.loads(text), cost
    except Exception:
        return None, cost


# --------------------------------------------------------------------------
# 地址规范化与安全校验
# --------------------------------------------------------------------------
def strip_query(url):
    """去掉 URL 的查询串与锚点，保留 scheme://host/path。"""
    p = urllib.parse.urlsplit(url.strip())
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def is_private_host(host):
    """
    判断 host 是否指向内网 / 环回 / 链路本地 / 保留地址 / 占位域名。
    用于剔除「解析接口把请求打到本机」这类危险配置。
    """
    if not host:
        return True
    h = host.split(":")[0].strip().lower().strip("[]")
    if h in ("localhost", "0.0.0.0", "::", "::1"):
        return True
    if h.endswith(_BAD_HOST_SUFFIX):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return bool(
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        pass
    # example.com / example.org 这类文档占位域名
    if h in ("example.com", "example.org", "example.net"):
        return True
    return False


def is_safe_url(url):
    """只允许 http/https，且不能指向内网。"""
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        return False
    host = urllib.parse.urlsplit(url).netloc
    return not is_private_host(host)


def normalize_cms_api(api):
    """
    把各种写法的苹果CMS 接口统一成 `https://host/api.php/provide/vod/`。
    非 CMS 接口返回 None。
    """
    if not api or not isinstance(api, str):
        return None
    api = api.strip()
    if not api.lower().startswith("http"):
        return None
    p = urllib.parse.urlsplit(api)
    m = _CMS_RE.search(p.path)
    if not m:
        return None
    base_path = p.path[: m.end()] + "/"
    return urllib.parse.urlunsplit((p.scheme, p.netloc, base_path, "", ""))


def guess_cms_base(url):
    """
    从一个任意站点首页地址，猜测它对应的苹果CMS 采集接口。
    例如 https://www.abc.com/movie/abc123.html  ->  https://www.abc.com/api.php/provide/vod/
    返回 None 表示猜不到。
    """
    if not url or not isinstance(url, str) or "://" not in url:
        return None
    p = urllib.parse.urlsplit(url.strip())
    if p.scheme not in ("http", "https") or not p.netloc:
        return None
    if is_private_host(p.netloc):
        return None
    return urllib.parse.urlunsplit((p.scheme, p.netloc, "/api.php/provide/vod/", "", ""))


# --------------------------------------------------------------------------
# 并发
# --------------------------------------------------------------------------
def parallel_map(func, items, workers=16, timeout=None):
    """
    并发执行 func(item)。返回 [(结果, 异常), ...]，顺序与 items 对齐。
    """
    results = [None] * len(items)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(func, it): i for i, it in enumerate(items)}
        for fut in concurrent.futures.as_completed(futures, timeout=timeout):
            idx = futures[fut]
            try:
                results[idx] = (fut.result(), None)
            except Exception as exc:  # noqa: BLE001
                results[idx] = (None, exc)
    return results


def parallel_values(func, items, workers=16, timeout=None, default=None):
    """
    并发执行 func(item)，**只返回结果列表**（异常处为 default）。
    顺序与 items 对齐。

    想用 parallel_map 但不关心异常时用这个，省掉双层解包的坑。
    """
    return [
        (value if err is None else default)
        for value, err in parallel_map(func, items, workers=workers, timeout=timeout)
    ]


def load_json_file(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json_file(path, data):
    """原子写：先写临时文件再替换，避免中途失败留下半截 JSON。"""
    import os

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
