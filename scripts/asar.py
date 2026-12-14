# -*- coding: utf-8 -*-
"""
读取 Electron app.asar 的文件清单（不完整解压，只读 header）。
用于定位 app 内部的 JS 模块。
"""
import json
import struct
import sys


def read_asar(path):
    f = open(path, "rb")
    # 前 4 字节: uint32 = 4 (pickle payload size for header size field)
    # 接着 4 字节: uint32 = header_size
    # 接着 4 字节: uint32 = json_size
    # 再接着 4 字节: uint32 = json_size (again) -> 实际 header JSON 从偏移 16 开始
    f.seek(0)
    a = struct.unpack("<I", f.read(4))[0]
    b = struct.unpack("<I", f.read(4))[0]
    c = struct.unpack("<I", f.read(4))[0]
    d = struct.unpack("<I", f.read(4))[0]
    json_size = d
    json_start = 16
    raw = f.read(json_size)
    header = json.loads(raw.decode("utf-8", "replace"))
    base = json_start + json_size
    # asar 里 header 之后可能有 padding
    f.seek(0)
    f.seek(json_start + json_size)
    # 真实数据区起始 = align(base, 4)
    base = (base + 3) & ~3
    return header, base


def walk(files, prefix=""):
    out = []
    for name, node in files.items():
        p = f"{prefix}{name}"
        if "files" in node:
            out.extend(walk(node["files"], p + "/"))
        else:
            out.append((p, node.get("offset", "0"), node.get("size", 0)))
    return out


def extract(path, offset, size):
    f = open(path, "rb")
    f.seek(int(offset))
    return f.read(size)


if __name__ == "__main__":
    asar = sys.argv[1]
    header, base = read_asar(asar)
    entries = walk(header["files"])
    if len(sys.argv) == 2:
        for p, o, s in sorted(entries):
            print(f"{s:>10}  {p}")
    else:
        pat = sys.argv[2]
        for p, o, s in sorted(entries):
            if pat.lower() in p.lower():
                print(f"{s:>10}  {p}")
