# -*- coding: utf-8 -*-
"""
第七步 · 发布（publish）
================================================================
把配置推到托管平台，电视盒子填**一条地址**即可，不依赖你的电脑是否开机。

支持两个后端（可只用一个，也可两个都用来做冗余）：

  · GitHub → 通过 jsDelivr / GitHub 代理取用（实测 10 条线路全通）
  · Gitee  → 国内原生平台，最稳，实测 raw 直链 0.25-0.4s

发布完会生成 **多仓降级配置**：里面按优先级列了所有线路，
播放器拉取时逐条尝试，第一条通的自动生效 —— 单条线路挂了不影响使用。

用法：
    # 只发 GitHub
    python scripts/publish.py --repo https://github.com/<用户名>/<仓库>.git

    # GitHub + Gitee 双后端（推荐）
    python scripts/publish.py \
        --repo https://github.com/<用户名>/<仓库>.git \
        --gitee https://gitee.com/<用户名>/<仓库>.git

    # 试运行（不真的推）
    python scripts/publish.py --repo <url> --dry-run

首次推送会提示输入用户名和密码（GitHub 用 Personal Access Token，
Gitee 用私人令牌）。之后凭据存进 Windows 凭据管理器，不用重复输入。
"""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mirror import (  # noqa: E402
    Repo,
    all_lines,
    probe_all,
    set_ref_counts,
    write_meta,
    write_multi,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")

# 会随配置一起推到仓库的文件
PAYLOAD = (
    "tvbox.json",
    "tvbox_top.json",
    "tvbox_multi.json",
    "tvbox_multi_cn.json",
    "tvbox_clean.json",
    "tvbox_clean_top.json",
    "tvbox_clean_multi_cn.json",
    "订阅地址.json",
    "订阅地址-无成人版.json",
)

# 无成人版的三件套（存在才发）
CLEAN_PAYLOAD = ("tvbox_clean.json", "tvbox_clean_top.json", "tvbox_clean_multi_cn.json")


def run(cmd, cwd=None, check=True, capture=False):
    print("  $", " ".join(cmd))
    r = subprocess.run(
        cmd,
        cwd=cwd,
        check=check,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
    )
    if capture and r.stdout:
        print("   ", r.stdout.strip()[:500])
    return r


def git_config():
    """确保 git 有身份配置，否则 push 会失败。"""
    for key, val in (
        ("user.name", "tvbox-bot"),
        ("user.email", "tvbox-bot@users.noreply.github.com"),
    ):
        r = subprocess.run(["git", "config", "--global", "--get", key], capture_output=True, text=True)
        if r.returncode != 0:
            run(["git", "config", "--global", key, val])


def prepare():
    """检查必要的产物是否齐备。"""
    os.makedirs(CFG, exist_ok=True)
    missing = [
        f
        for f in ("tvbox.json", "tvbox_top.json", "tvbox_multi.json")
        if not os.path.exists(os.path.join(CFG, f))
    ]
    if missing:
        print("  缺少 " + "、".join(missing) + "，请先跑 build.py")
        return False
    return True


def commit_all(msg):
    """把 config/ 等内容提交。返回是否有变更。"""
    run(["git", "add", "config", ".github", "scripts", "README.md", ".gitignore"])
    st = subprocess.run(["git", "status", "--short"], capture_output=True, text=True)
    if not st.stdout.strip():
        return False
    run(["git", "commit", "-m", msg])
    return True


def sync_remote(remote_name, branch):
    """
    推送前先合并远端最新提交。

    远端（Actions）每天也会提交，本机和它改的是同一批 config/ 文件，
    直接 push 会报 "fetch first" 被拒；普通 rebase 也会因为同一文件冲突而卡住。

    策略：用 `git merge -X ours` —— 冲突时**以本地为准**。
    本机跑的是境内网络，排序依据是国内实测结果，比远端的境外视角更可信。
    """
    print(f"  同步远端 {remote_name}/{branch} …")
    run(["git", "fetch", remote_name, branch], capture=True)
    r = subprocess.run(
        ["git", "merge", "-X", "ours", f"{remote_name}/{branch}", "-m", "chore: 合并远端更新（本地配置优先）"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode != 0:
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        print("  ⚠️ 合并失败，尝试中止后强推：", out[:200])
        subprocess.run(["git", "merge", "--abort"], capture_output=True)
        return False
    print("  ✅ 已合并远端更新（冲突处保留本地版本）")
    return True


def push_to(remote_name, url, branch, dry=False):
    """把内容推到指定远端。返回是否成功。"""
    print()
    print("-" * 62)
    print(f"  推送到 {remote_name}: {url}")
    print("-" * 62)

    if not os.path.isdir(os.path.join(ROOT, ".git")):
        run(["git", "init"])

    r = subprocess.run(["git", "remote"], capture_output=True, text=True)
    if remote_name in r.stdout.split():
        run(["git", "remote", "set-url", remote_name, url])
    else:
        run(["git", "remote", "add", remote_name, url])

    cur = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
    if cur != branch:
        run(["git", "checkout", "-B", branch])

    if dry:
        st = subprocess.run(["git", "status", "--short"], capture_output=True, text=True)
        if st.stdout.strip():
            print("  [--dry-run] 将提交：")
            for line in st.stdout.strip().splitlines()[:15]:
                print("     ", line)
        print("  [--dry-run] 跳过推送")
        return True

    commit_all("chore: 更新 TVBox 配置与流水线")
    sync_remote(remote_name, branch)

    print("  推送中 …")
    r = subprocess.run(
        ["git", "push", remote_name, f"{branch}:{branch}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 0:
        print("  ❌ 推送失败")
        print("  " + out[:700])
        print()
        print("  常见原因：")
        print("   · 仓库地址不对")
        print("   · 凭据不对：GitHub 用 Personal Access Token，Gitee 用私人令牌")
        print("   · 仓库里有文件冲突：先 git pull --rebase " + remote_name + " " + branch)
        print("   · Gitee 新账号需实名认证后才能创建/推送公开仓库")
        return False
    print("  ✅ 推送成功")
    return True


def purge_cdn(repo_slug, branch="main"):
    """推送后清掉 jsDelivr 缓存。

    jsDelivr 对分支的缓存不主动失效，不清的话盒子里可能一直拿到上一版配置。
    """
    import urllib.request

    files = [
        "tvbox.json",
        "tvbox_top.json",
        "tvbox_multi.json",
        "tvbox_multi_cn.json",
        "tvbox_clean.json",
        "tvbox_clean_top.json",
        "tvbox_clean_multi_cn.json",
    ]
    ok = 0
    for f in files:
        url = f"https://purge.jsdelivr.net/gh/{repo_slug}@{branch}/config/{f}"
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                ok += 1 if r.status == 200 else 0
        except Exception:  # noqa: BLE001
            pass
    print(f"  jsDelivr 缓存已清理（{ok}/{len(files)}），CDN 生效约需 1-3 分钟")


def gen_multi(repos):
    """生成多仓降级配置。返回 (线路数, 实测结果)。"""
    lines = all_lines(repos, path="config/tvbox.json")
    print()
    print(f"  实测 {len(lines)} 条线路 …")
    rows = probe_all(lines, require_tvbox=True)
    for label, url, tier, ok, ms, note in rows:
        mark = "✅" if ok else "❌"
        cost = f"{ms}ms" if ms is not None else "-"
        print(f"    {mark} 档{tier} {cost:<9}{label:<30}{note}")
    out = os.path.join(CFG, "tvbox_multi_cn.json")
    obj = write_multi(out, lines, probe=rows, keep_all=True)
    print()
    print(f"  ✅ 多仓降级配置：config/tvbox_multi_cn.json（{len(obj['urls'])} 条线路）")

    # 入口地址元信息：盒子要填的是「多仓配置自身」的地址，不是里面的单仓地址
    meta_path = os.path.join(CFG, "订阅地址.json")
    meta = write_meta(meta_path, repos)
    print(f"  ✅ 订阅地址元信息：config/订阅地址.json")
    print(f"     首选入口：{meta['primary']}")
    return len(obj["urls"]), rows


def gen_multi_clean(repos):
    """
    生成**无成人版**的多仓降级配置。

    结构与普通版一样，只是里面的单仓换成 tvbox_clean.json / tvbox_clean_top.json。
    入口线路仍用 jsDelivr 优先（入口文件几乎不变，要的是国内能打开）。
    """
    clean_file = os.path.join(CFG, "tvbox_clean.json")
    if not os.path.exists(clean_file):
        print("  ⚠️ 没有 tvbox_clean.json，跳过无成人版多仓配置")
        return 0

    lines = all_lines(repos, path="config/tvbox_clean.json")
    print()
    print(f"  实测无成人版 {len(lines)} 条线路 …")
    rows = probe_all(lines, require_tvbox=True)
    for label, url, tier, ok, ms, note in rows:
        mark = "✅" if ok else "❌"
        cost = f"{ms}ms" if ms is not None else "-"
        print(f"    {mark} 档{tier} {cost:<9}{label:<30}{note}")

    out = os.path.join(CFG, "tvbox_clean_multi_cn.json")
    obj = write_multi(out, lines, probe=rows, keep_all=True)
    print()
    print(f"  ✅ 无成人版多仓配置：config/tvbox_clean_multi_cn.json（{len(obj['urls'])} 条线路）")

    # 无成人版的订阅地址元信息（单独一份，和普通版不混）
    meta_path = os.path.join(CFG, "订阅地址-无成人版.json")
    meta = write_meta(meta_path, repos, multi_path="config/tvbox_clean_multi_cn.json")
    print(f"  ✅ 无成人版订阅地址：config/订阅地址-无成人版.json")
    print(f"     首选入口：{meta['primary']}")
    return len(obj["urls"])


def main():
    args = sys.argv[1:]
    opt = {"repo": "", "gitee": "", "branch": "main", "dry": False}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--repo" and i + 1 < len(args):
            opt["repo"] = args[i + 1]
            i += 2
        elif a == "--gitee" and i + 1 < len(args):
            opt["gitee"] = args[i + 1]
            i += 2
        elif a == "--branch" and i + 1 < len(args):
            opt["branch"] = args[i + 1]
            i += 2
        elif a == "--dry-run":
            opt["dry"] = True
            i += 1
        else:
            i += 1

    if not opt["repo"] and not opt["gitee"]:
        print("用法：")
        print("  python scripts/publish.py --repo https://github.com/<用户名>/<仓库>.git")
        print("  python scripts/publish.py --repo <github地址> --gitee https://gitee.com/<用户名>/<仓库>.git")
        return

    print("=" * 64)
    print("  发布 TVBox 配置")
    print("=" * 64)

    if not prepare():
        return
    git_config()

    repos = []
    pushed = {}

    if opt["repo"]:
        r = Repo.parse("github:" + opt["repo"], path="config/tvbox.json")
        if r:
            repos.append(r)
            if push_to("origin", opt["repo"], opt["branch"], opt["dry"]):
                pushed["github"] = r
    if opt["gitee"]:
        r = Repo.parse("gitee:" + opt["gitee"], path="config/tvbox.json")
        if r:
            repos.append(r)
            if push_to("gitee", opt["gitee"], opt["branch"], opt["dry"]):
                pushed["gitee"] = r

    if not repos:
        print("\n没有可用的仓库地址，退出。")
        return

    # 生成多仓降级配置（Gitee 优先排前面）
    live_repos = []
    for key in ("gitee", "github"):
        if key in pushed:
            live_repos.append(pushed[key])
    live_repos += [r for r in repos if r not in live_repos]

    # 告诉线路探测器「当前版本各有多少站」，
    # 它才能认出哪些 CDN 边缘节点还在吐旧版缓存（29 源 vs 51 源）。
    refs = set_ref_counts()
    print(f"  当前版本基准：{refs}")

    alive, _rows = gen_multi(live_repos)
    clean_alive = gen_multi_clean(live_repos)

    # 降级配置本身也要推上去，否则播放器拿不到它
    if not opt["dry"]:
        print()
        print("  推送降级配置 …")
        if commit_all("chore: 更新多仓降级配置"):
            pass
        second_ok = True
        for key, repo in pushed.items():
            remote = "origin" if key == "github" else "gitee"
            r = subprocess.run(
                ["git", "push", remote, f"{opt['branch']}:{opt['branch']}"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if r.returncode != 0:
                second_ok = False
                print(f"  ❌ {remote} 二次推送失败：{((r.stdout or '') + (r.stderr or '')).strip()[:300]}")
        if not pushed:
            print("  ⚠️ 没有已推送成功的后端，本次无二次推送")
        elif second_ok:
            print("  ✅ 已推送")
            for key, repo in pushed.items():
                purge_cdn(repo.slug, opt["branch"])

    if not pushed:
        print()
        print("=" * 64)
        print("  ❌ 没有一个后端推送成功 —— 下面的地址全都不可用，别填到盒子里")
        print("=" * 64)
        return

    print()
    print("=" * 64)
    print("  ✅ 发布完成")
    print("=" * 64)
    print()
    print("  【电视盒子填这一条】自动降级，第一条通的生效：")
    print()
    for repo in live_repos:
        entry = repo.first_entry("config/tvbox_multi_cn.json")
        if entry:
            print(f"    {repo.kind:<8}→ {entry[1]}")
    print()
    if clean_alive:
        print("  【无成人版·另一条订阅】源站实测零成人内容：")
        print()
        for repo in live_repos:
            entry = repo.first_entry("config/tvbox_clean_multi_cn.json")
            if entry:
                print(f"    {repo.kind:<8}→ {entry[1]}")
        print()
    print("  【备选·单仓直连】")
    # 实测每个单仓直链，被平台拦截的（451）直接标出来，
    # 别让用户填了才发现打不开 —— Gitee 对含采集 API 的普通版就是 451。
    singles = []
    for repo in live_repos:
        for path, label in (
            ("config/tvbox.json", "全量"),
            ("config/tvbox_top.json", "精简"),
            ("config/tvbox_clean.json", "无成人"),
        ):
            if not clean_alive and "clean" in path:
                continue
            ent = repo.first(path)
            if ent:
                singles.append((repo.kind, label, ent[1], path))
    rows = probe_all([(f"{k}·{lb}", u, 0) for k, lb, u, _p in singles])
    # probe_all 会按「档位→延迟」重排，返回顺序和输入对不上，
    # 必须按 URL 对齐，不能按下标 zip。
    by_url = {r[1]: r for r in rows}
    for k, lb, u, _p in singles:
        row = by_url.get(u)
        ok = bool(row and row[3])
        note = (row[5] if row else "未测")
        mark = "✅" if ok else "❌"
        tail = "" if ok else f"   ← {note}"
        print(f"    {mark} {k}·{lb:<4} {u}{tail}")
    print()
    print(f"  共 {alive} 条内容线路参与降级。")
    if any(r.kind == "gitee" for r in live_repos):
        print("  Gitee 在国内最稳，建议优先用它。")
    else:
        print("  提示：加一个 Gitee 仓库做主线路更稳 → --gitee https://gitee.com/<用户名>/<仓库>.git")
    print("  首次访问 CDN 需要 1-2 分钟建缓存，之后就快了。")
    print("  仓库内的 update.yml 每天自动跑一遍流水线并提交最新配置。")


if __name__ == "__main__":
    main()
