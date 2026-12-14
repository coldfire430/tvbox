# -*- coding: utf-8 -*-
"""
解析 Windows 快捷方式(.lnk)，纯标准库实现。
按 MS-SHLLINK 规范读取 Header / IDList / LinkInfo / StringData。
"""
import struct
import sys

u16 = lambda b, o: struct.unpack_from("<H", b, o)[0]
u32 = lambda b, o: struct.unpack_from("<I", b, o)[0]
u64 = lambda b, o: struct.unpack_from("<Q", b, o)[0]


def read_sz(b, o):
    """StringData 项：2 字节字符数 + UTF-16LE 字符串。"""
    if o + 2 > len(b):
        return None, o
    n = u16(b, o)
    o += 2
    raw = b[o:o + n * 2]
    try:
        return raw.decode("utf-16-le"), o + n * 2
    except Exception:
        return None, o + n * 2


def parse(path):
    b = open(path, "rb").read()
    info = {"size": len(b)}
    if b[:4] != b"L\x00\x00\x00"[:4] and u32(b, 0) != 0x4C:
        pass

    hdr_size = u32(b, 0)
    flags = u32(b, 0x14)
    file_attrs = u32(b, 0x18)
    file_size = u32(b, 0x34)
    show_cmd = u32(b, 0x3C)

    info["header_size"] = hdr_size
    info["flags"] = {
        "HasLinkTargetIDList": bool(flags & 0x01),
        "HasLinkInfo": bool(flags & 0x02),
        "HasName": bool(flags & 0x04),
        "HasRelativePath": bool(flags & 0x08),
        "HasWorkingDir": bool(flags & 0x10),
        "HasArguments": bool(flags & 0x20),
        "HasIconLocation": bool(flags & 0x40),
        "IsUnicode": bool(flags & 0x80),
    }
    info["file_size"] = file_size
    info["show_command"] = {1: "正常窗口", 3: "最大化", 7: "最小化"}.get(show_cmd, show_cmd)

    o = hdr_size

    # ---- IDList ----
    if flags & 0x01:
        idlist_size = u16(b, o)
        o += 2 + idlist_size
        o = (o + 1) & ~1  # 对齐

    # ---- LinkInfo ----
    local_base = None
    if flags & 0x02:
        li_size = u32(b, o)
        li_hdr = u32(b, o + 4)
        li_flags = u32(b, o + 8)
        lb_off = u32(b, o + 0x10)
        if lb_off:
            p = o + lb_off
            end = b.find(b"\x00", p)
            local_base = b[p:end].decode("mbcs", "replace")
        # unicode 版
        if li_hdr >= 0x24:
            lb_off_u = u32(b, o + 0x1C)
            if lb_off_u:
                p = o + lb_off_u
                end = b.find(b"\x00\x00", p)
                local_base = b[p:end].decode("utf-16-le", "replace")
        o += li_size

    # ---- StringData ----
    def take(flag):
        nonlocal o
        if not flag:
            return None
        s, o = read_sz(b, o)
        return s

    name = take(flags & 0x04)
    rel_path = take(flags & 0x08)
    work_dir = take(flags & 0x10)
    args = take(flags & 0x20)
    icon = take(flags & 0x40)

    info.update({
        "name": name,
        "relative_path": rel_path,
        "working_dir": work_dir,
        "arguments": args,
        "icon_location": icon,
        "local_base_path": local_base,
    })
    return info


if __name__ == "__main__":
    p = sys.argv[1]
    i = parse(p)
    for k, v in i.items():
        print(f"{k:>18} : {v}")
