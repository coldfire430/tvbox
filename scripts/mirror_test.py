# -*- coding: utf-8 -*-
"""
线路测速 · 生成多仓降级配置
================================================================
用法：
    # 测你真实仓库的所有线路，并生成多仓配置
    python scripts/mirror_test.py --repo github:<用户名>/<仓库>
    python scripts/mirror_test.py --repo gitee:<用户名>/<仓库>

    # 两个后端一起（推荐：Gitee 为主，jsDelivr 兜底）
    python scripts/mirror_test.py \
        --repo github:<用户名>/<仓库> --gitee <用户名>/<仓库>

    # 仓库还没建？先用公共样本测「这台网络下哪些线路是通的」
    python scripts/mirror_test.py --bench

    # 只测，不写文件
    python scripts/mirror_test.py --repo github:<用户名>/<仓库> --dry-run

输出：
    config/tvbox_multi_cn.json   多仓降级配置（一条地址 + 多条兜底线路）
    config/线路测速.txt            可直接看的排行表
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mirror import (  # noqa: E402
    Repo,
    all_lines,
    probe_all,
    write_multi,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")


def parse_args():
    args = sys.argv[1:]
    opt = {"repo": "", "gitee": "", "bench": False, "dry": False, "path": "config/tvbox.json"}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--repo" and i + 1 < len(args):
            opt["repo"] = args[i + 1]
            i += 2
        elif a == "--gitee" and i + 1 < len(args):
            opt["gitee"] = args[i + 1]
            i += 2
        elif a == "--path" and i + 1 < len(args):
            opt["path"] = args[i + 1]
            i += 2
        elif a == "--bench":
            opt["bench"] = True
            i += 1
        elif a == "--dry-run":
            opt["dry"] = True
            i += 1
        else:
            i += 1
    return opt


def bench_repos():
    """
    基准测试用的公共仓库（长期存在，文件路径真实有效）。
    目的：在你还没建仓库时，也能知道这台网络下哪些线路是通的。
    """
    return [
        Repo("github", "jquery", "jquery", "main", path="package.json"),
        Repo("gitee", "oschina", "git-osc", "master", path="README.md"),
    ]


def print_table(rows):
    print()
    print("=" * 78)
    print(f"{'状态':<6}{'档':<5}{'耗时':<10}{'线路':<30}备注")
    print("-" * 78)
    for label, url, tier, ok, ms, note in rows:
        mark = "✅" if ok else "❌"
        cost = f"{ms}ms" if ms is not None else "-"
        print(f"{mark:<6}{tier:<5}{cost:<10}{label:<30}{note}")
    print("-" * 78)
    ok_n = sum(1 for r in rows if r[3])
    print(f"可用 {ok_n}/{len(rows)} 条线路")
    print("=" * 78)


def main():
    opt = parse_args()

    use_bench = opt["bench"] or (not opt["repo"] and not opt["gitee"])
    if use_bench:
        repos = bench_repos()
        print("【基准模式】用公共样本测试线路可达性（不针对你的仓库）")
    else:
        repos = []
        if opt["repo"]:
            r = Repo.parse("github:" + opt["repo"], path=opt["path"])
            if not r:
                print("仓库格式不对：github:<用户名>/<仓库>")
                return
            repos.append(r)
        if opt["gitee"]:
            r = Repo.parse("gitee:" + opt["gitee"], path=opt["path"])
            if not r:
                print("仓库格式不对：gitee:<用户名>/<仓库>")
                return
            repos.append(r)

    # 基准模式各仓库用各自的样本路径；实测模式统一用 --path
    lines = all_lines(repos, path=None if use_bench else opt["path"])
    print(f"开始实测 {len(lines)} 条线路 …")
    rows = probe_all(lines, require_tvbox=not use_bench)
    print_table(rows)

    alive = [(l, u) for l, u, _t, ok, _ms, _n in rows if ok]
    print()
    if alive:
        print("当前网络下可用的线路：")
        for label, url in alive:
            print(f"  {label:<32}{url}")
    else:
        print("当前网络下没有测通的线路（可能是仓库还没推，或 CDN 还没建缓存）。")
        print("多仓配置仍会生成全部候选线路 —— 电视盒子的网络可能和你这边不同。")

    if opt["dry"]:
        print("\n--dry-run：未写文件")
        return

    os.makedirs(CFG, exist_ok=True)
    out = os.path.join(CFG, "tvbox_multi_cn.json")
    obj = write_multi(out, lines, probe=rows, keep_all=True)
    print()
    print(f"✅ 多仓配置已生成：{out}")
    print(f"   含 {len(obj['urls'])} 条线路，播放器会按顺序尝试，第一条通的自动生效")
    for i, u in enumerate(obj["urls"][:12], 1):
        print(f"     {i:>2}. {u['name']}")

    # 单独存一份测速报告
    rep = os.path.join(CFG, "线路测速.txt")
    with open(rep, "w", encoding="utf-8") as fh:
        fh.write("TVBox 国内线路测速报告\n")
        fh.write("=" * 60 + "\n\n")
        for label, url, tier, ok, ms, note in rows:
            fh.write(f"[{'OK  ' if ok else 'FAIL'}] 档{tier} {label:<30}{(str(ms) + 'ms') if ms else '-':<9}{note}\n")
            fh.write(f"        {url}\n")
    print(f"   测速报告：{rep}")


if __name__ == "__main__":
    main()
