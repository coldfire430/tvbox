# TVBox 订阅地址总览（2026-12-14 整理版）

> 一句话：**你只需要填第 ① 条**。其余是备份、工具页和另一套源。

---

## ① 主订阅（推荐填这个）

```
https://tvbox-live-38229.app.workbuddy.host/pandown.json?sharecode=ZUIWBWEH4N
```

pandown 源正文，30 个站（天天 / 拾光 / 修罗 / 剧评 / 巧技 / 巧技五 / 云云 / 狂风 / 火猫 / 驿站 / 主角 / 柚子 / 永夜 / 星河 …）。

已经做过自托管改造，**不再依赖 pandown.pro**：

| 原来的依赖 | 现在 | 状态 |
|---|---|---|
| `spider: http://tv.laohu.cool/lh260315.jar` | `…/jar/lh260315.jar`（自托管，md5 不变） | 0.29 s，盒子实测可拉 |
| 解析 `zy.qiaoji8.com` ×3 | `jx.hls.one` / `jx.xmflv.com` | 原域名已改版失效，已换活源 |
| 壁纸 `bing.img.run` | `picsum.photos` | 原源不可达 |

**源站恢复时正文自动跟上**：盒子上的采集器（`/data/adb/service.d/tvbox_keeper.sh`，每 30 分钟一轮）
抓到新正文就 POST 到中转 `/ingest`，云端校验 → 改写 → 落盘 → 这条地址的内容自动更新。
日志在盒子上：`/sdcard/tvbox_live/keeper.log`。

## ② 多线路入口（更稳，播放器自动降级）

```
https://tvbox-live-38229.app.workbuddy.host/pandown_multi.json?sharecode=ZUIWBWEH4N
```

一份清单里 27 条线路：自建主通道 + GitHub/jsDelivr/gh-proxy 副本 + 12 条每日自动更新的解密镜像
（饭太硬 / 摸鱼 / 南风 / 小马 / 老刘备 / 菜妮丝 / 巴拉 / 肥猫 / 东辰 / 道长 / 小白 / 业余）。

## ③ 完全独立的备份（不依赖 WorkBuddy 应用）

| 用途 | 地址 |
|---|---|
| pandown 正文（jar 走 gh-proxy） | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/pandown_github.json` |
| 同上·raw 直连 | `https://raw.githubusercontent.com/coldfire430/tvbox/main/config/pandown_github.json` |
| pandown 正文（jar 走自建中转） | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/pandown.json` |
| pandown 多线路入口 | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/pandown_multi_cn.json` |
| 独立版多线路入口 | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/pandown_github_multi_cn.json` |

③ 这一套的 jar 也在 GitHub 上（`assets/lh260315.jar`，经 gh-proxy 实测 3.97 s / 372151 B / md5 一致），
所以**即使 WorkBuddy 上那个应用被下线，③ 也能独立工作**。

## ④ 另一套源（并列关系，不是 pandown 的备份）

| 用途 | 地址 |
|---|---|
| 精选直连 51 站（不依赖 jar，纯 CMS 接口） | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/tvbox.json` |
| 精选直连 多线路 | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/tvbox_multi_cn.json` |
| 无成人版 | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/tvbox_clean.json` |
| 无成人版 多线路 | `https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/tvbox_clean_multi_cn.json` |

想同时用 pandown 和精选直连，就在 TVBox 里**分别存两条配置地址**，在"我的"里切换。

## ⑤ 工具页（不是订阅，别填进播放器）

全部在 `https://tvbox-live-38229.app.workbuddy.host` 下，`?sharecode=ZUIWBWEH4N` 通用：

| 路径 | 作用 |
|---|---|
| `/` | 状态页（浏览器打开，就是上面这份导航，带复制按钮） |
| `/health` | 诊断 JSON：正文来源 / 更新时间 / 站点数 / 17 个候选源探测结果 |
| `/probe` | 存活探测页：手机连盒子同一 Wi-Fi 打开，一键判定源站活没活 |
| `/jar/lh260315.jar` | jar 本体（被 ① 引用，md5 `f0da1869e7a46e57141d006aa70fe886`） |
| `/tvbox.json`、`/tvbox_multi.json` | **旧地址**，已自动 302 跳到新地址，不会失效 |

## ⑥ 局域网（可选，电脑要开着）

```
http://192.168.2.200:8000/tvbox.json
http://192.168.2.200:8000/tvbox_top.json
http://192.168.2.200:8000/tvbox_multi_cn.json
```

## ⑦ Gitee 现状（注意）

`gitee.com/fanxy430/tvbox` 的 `config/tvbox.json` 已被 Gitee 判违规返回 **451**，
所以 **Gitee 侧只放小文件**（各类 `_multi_cn.json` 入口清单这类），正文一律走 GitHub + jsDelivr。

---

## 三个常见误解

1. **"能看到更新的视频" ≠ "配置是新的"**：TVBox 配置只是电话本（存接口地址），内容是每次点进去时
   实时从各接口拉的。所以旧配置照样能出今天的新剧。
2. **源站不是"死透了"，是"时好时坏"**：2026-12-14 09:57 盒子还在用它看剧（播放记录「天天」就在
   09:57:19），19:30 后全网静默。境外/机房 IP 则长期被屏蔽（GitHub Actions 流水线连挂 42 天）。
3. **jar 和解析会跟着源站一起死**：源站那套 30 个站全靠 jar，专属解析也在同一个域名上。
   自托管就是为了把这两样摘出来。
