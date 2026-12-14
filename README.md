# TVBox 自制影视源 · 工具链

一套**纯 Python 标准库**（无需 pip install）的工具，用来自己制作、探活、维护 TVBox / 影视仓 的配置文件。

## 它到底在做什么

TVBox 本身**不含任何影视内容**，只是个播放器外壳。所谓"影视源"本质就是一个 **JSON 配置文件**，
里面的 `sites` 每一项指向一个"采集接口"——播放器拿着它去请求，返回片单和播放地址。

最省事的一类接口是 **苹果CMS（MacCMS）** 的标准接口：

```
https://某站点/api.php/provide/vod/
```

这个接口本身就吐 JSON，播放器直接就能读，**不需要执行任何第三方 JAR 代码**（安全性远好于爬虫站）。

## 两条流水线

**主流水线**（生成普通版配置）：

| 步骤 | 脚本 | 干什么 |
|---|---|---|
| 1 收集 | `scripts/harvest.py` | 从多个公开配置仓库抓取散落的源地址，汇总成候选池 |
| 2 探活 | `scripts/probe.py` | 对每个接口做列表/详情/搜索三段式真实请求验证 + 主流影视覆盖度检测 |
| 3 验播 | `scripts/playtest.py` | 搜索→详情→取播放地址→**实际拉一次流**，确认真的放得出来 |
| 4 取名 | `scripts/fetch_names.py` | 抓站点首页标题 / meta，把 `bf` 这种缩写换成「非凡资源网」 |
| 5 生成 | `scripts/build.py` | 组装成 TVBox 能吃的配置，按推荐度排序 |
| 6 部署 | `scripts/deploy.py` | 生成盒子部署包（含订阅地址清单） |
| 7 发布 | `scripts/publish.py` | 推到 GitHub / Gitee，生成多仓降级配置 |

**无成人流水线**（生成干净版配置）：

| 步骤 | 脚本 | 干什么 |
|---|---|---|
| A 扫池 | `scripts/adult_scan_pool.py` | 扫全候选池，按分类名+标题实测判定成人/干净/证据不足 |
| B 首页 | `scripts/adult_scan_home.py` | 实测播放器首页那一页有没有成人标题 |
| C 探活 | `scripts/probe_clean.py` | 干净名单低并发探活 + 端到端验播 |
| D 生成 | `scripts/build_clean.py` | 组装无成人版配置 |
| E 复检 | `scripts/verify_clean.py` | **对着成品配置**再扫一遍（分类/首页/搜索/直播全通道） |

**辅助工具**：

| 脚本 | 干什么 |
|---|---|
| `scripts/mirror.py` | 线路池定义（被 publish / mirror_test 共用） |
| `scripts/mirror_test.py` | 实测各条国内线路的延迟，生成最优线路顺序 |
| `scripts/serve.py` | 本地起服务，手机连同一 Wi-Fi 直接测 |
| `scripts/find_seeds.py` | 用 GitHub API 探测候选仓的配置文件路径，扩候选池 |
| `scripts/expand_pool.py` | 递归展开多仓索引，验证候选池是否已到底 |
| `scripts/adult_scan_live.py` | 直播 m3u 全频道名成人内容检测 |
| `scripts/check_winbox.py` | 用 Win-Box 官方示例校验配置合法性 |
| `scripts/check_workflow.py` | GitHub Actions 工作流结构自检 |

## 快速上手

```bash
python scripts/harvest.py     # 收集
python scripts/probe.py        # 探活
python scripts/playtest.py     # 验播
python scripts/fetch_names.py  # 取名
python scripts/build.py        # 生成

python scripts/deploy.py       # 生成盒子部署包
python scripts/serve.py 8000 deploy   # 本地起服务（部署包目录）
```

生成的文件在 `config/`：

- `tvbox.json` —— 全量单仓
- `tvbox_top.json` —— 精简单仓（只留推荐度最高的 12 个站，低配盒子用）
- `tvbox_multi.json` —— 多仓索引
- `tvbox_multi_cn.json` —— **多仓降级配置**（国内线路自动切换，发布后生成）
- `tvbox_clean.json` —— **无成人版**全量单仓（见下方「无成人版」）
- `tvbox_clean_top.json` —— 无成人版精简单仓
- `tvbox_clean_multi_cn.json` —— 无成人版多仓降级入口

## 无成人版（给家里电视/孩子看用）

公开的采集站里**绝大多数带成人分类**，实测 267 个候选源中：
**51 个是确凿的成人站、58 个各带 1 个成人分类**（伦理片/伦理），
只有 **17 个源实测零成人内容**。无成人版就是只留这 17 个。

17 个不是最终数字，还要过活：**低并发探活后剩 14 个**，按片库去重再剩
**11 个站**（对应 12 个独立片库，多个域名挂同一片库的只留最快的那条）；
直播那边从 37 个里剔掉 1 个 2066 台的日文无码台和 1 个可疑台，剩 **35 个**。

判定不是靠站名猜，是三条独立证据实测：

| 检查 | 脚本 | 做什么 |
|---|---|---|
| 分类名 | `adult_scan.py` | 拉 `?ac=list` 的全部分类，匹配成人分类词 |
| 视频标题 | `adult_scan.py` | 每个分类抽标题（自适应，保证 ≥15 条样本），匹配成人标题词 |
| 首页内容 | `adult_scan_home.py` | 拉 `?ac=list` 的第一页 —— 这正是播放器首页显示的东西 |
| 直播频道 | `adult_scan_live.py` | 拉整个 m3u，取**全部**频道名匹配（2066 台的日文无码台藏得很深，光看台数看不出来）|

生成完之后还有一步**成品复检**：前面几段扫描是分段做的，各自用的名单可能不是同一批；
`verify_clean.py` 直接对着 `config/tvbox_clean.json` 再实测一遍 —— 每个站拉分类、
拉首页、拉搜索结果，每个直播拉整个 m3u。实测结果：**11/11 站、35/35 直播全部零命中**。

### 为什么不能靠「删掉配置里的分类」来挡

翻过 Win-Box 的实现（`app.asar` 里的 `dist/main.cjs` + renderer bundle）：

- 主进程 `parseSortJson()` 读源站响应里的 `class` 字段 → `sortClasses`
- 渲染进程 `ve.home()` → 标签页**直接用源站的分类列表**
- 配置里的 `categories` 只在「配置」页的「预设分类」预览里用（按名字匹配 type_id），
  **不参与播放器的标签过滤**

所以源站只要有「伦理片」这个分类，播放器就一定会显示这个标签 —— 配置层藏不掉。
**结论：想要干净，只能整源不要，不能靠洗分类。**

### 用法

```bash
python scripts/adult_scan_pool.py 8 --retry   # 扫候选池，出干净名单
python scripts/probe_clean.py 4                # 干净名单低并发探活+验播
python scripts/adult_scan_home.py              # 首页实测
python scripts/build_clean.py                  # 生成无成人版三件套
python scripts/verify_clean.py 4               # 对着成品再复检一遍
```

盒子订阅地址和普通版**分开填**，别混：

```
普通版   https://gitee.com/fanxy430/tvbox/raw/main/config/tvbox_multi_cn.json
无成人版 https://gitee.com/fanxy430/tvbox/raw/main/config/tvbox_clean_multi_cn.json
```

两条都走 Gitee（国内最稳），备份走 GitHub/jsDelivr：

```
普通版   https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/tvbox_multi_cn.json
无成人版 https://cdn.jsdelivr.net/gh/coldfire430/tvbox@main/config/tvbox_clean_multi_cn.json
```

### 两句实话

1. **源会挂，数量会变。** 干净名单是某一天的实测结果，源随时可能改域名、
   换分类、甚至开始塞成人内容。定期重跑上面五条命令，
   `verify_clean.py` 就是用来卡住「看起来还活着、其实已经脏了」的源。
2. **直播是频道级保证，不是单个频道保证。** 35 个直播源里有一个是 11346 台的
   全球直播聚合台 —— 它的**频道名**全部扫过、零成人命中，
   但里面任何一个频道的实际画面是什么，扫描是管不到的。
   介意的话，直播只留央视/卫视那几个精选源（`tvbox_clean_top.json` 里已经只留 5 个）。

## 排序逻辑（你看到的源顺序是怎么定的）

源不是随便排的，而是按**推荐度分**从高到低排。分数由 5 个因子加权：

| 因子 | 满分 | 依据 |
|---|---|---|
| **可播性** | 40 | 验播真能拉到 `#EXTM3U` 才给满分，拿不到就是 0 |
| **片库量** | 24 | 对数缩放，10 万部 ≈ 满分（增长递减，避免大站碾压一切）|
| **响应速度** | 16 | 1 秒封顶，之后不再扣分 |
| **分类覆盖** | 8 | 分类越多，筛选体验越好 |
| **主流覆盖** | 12 | 搜《流浪地球》《庆余年》《三体》命中几个 |

最后一项是实战里补上的：有些站虽然活着、片库也大，但**题材太窄**
（只有国产自拍区那种），搜不到热门剧。有这个维度之后，
「题材单一」的站会自动沉到后面，而不是排前面占位置。

实测效果：新排序前 10 名里 **9 个直接出 m3u8**，且全部是主流覆盖 3/3 的站。

### 去重

同一个片库经常挂多个域名（实测：非凡资源网 ×3、魔都资源网 ×2、暴风资源 ×2）。
判据是**片库量 + 分类数完全一致**——不同片库不可能碰巧有完全相同的总量和分类数。
只在首页标题里报同一个名字的，也会视为同一片库。

### 源名怎么来的

按可靠性依次尝试：`meta site_name` → `<title>` 清洗 → `meta keywords` 第一项
→ **按接口分类特征推断**（"电影片/动作片" = 影视资源站，"国产偷拍/黑料" = 国产自拍区）
→ 域名主体。

### 直播怎么排

先按**内容分类**分档，档内按台数降序：

```
央视卫视 → 境外频道 → 游戏直播 → 影视娱乐 → 其他
```

分类依据是**实际抓下来的频道名**（探活时会顺便抽样），不是猜 URL 里的关键词。
同一个源被多个仓库转载时（台数完全相同），只留一条。

---

## 怎么用在电视盒子上

TVBox / 影视仓 / FongMi TV / OK影视 这些播放器本身不含影视内容，
它只是个外壳——**你给它一个配置地址，它就去拉片单**。

所以「在盒子上用」= 把配置地址填进播放器的「配置地址 / 订阅地址」。

### 方式 A · 局域网（先验证，最快）

```bash
python scripts/deploy.py            # 生成部署包
python scripts/serve.py 8000 deploy # 起服务
```

输出：

```
电视盒子填这个地址：
    http://192.168.2.200:8000/tvbox.json
```

盒子上打开播放器 → 设置 → 找到「配置地址 / 订阅地址 / 仓库」→ 粘贴 → 保存 → 回首页刷新。

> 前提：盒子要和这台电脑连**同一个 Wi-Fi**。电脑关机或换网络后地址就失效了。

### 方式 B · 云端托管（长期用，推荐）

推到云端后**不依赖你的电脑开不开机**。

```bash
# GitHub + Gitee 双后端（推荐）
python scripts/publish.py \
    --repo https://github.com/<你的用户名>/<仓库名>.git \
    --gitee https://gitee.com/<你的用户名>/<仓库名>.git
```

推送成功后脚本会直接打印可用地址：

```
【电视盒子填这一条】自动降级，第一条通的生效：
    gitee   → https://gitee.com/<用户名>/<仓库名>/raw/main/config/tvbox_multi_cn.json
    github  → https://cdn.jsdelivr.net/gh/<用户名>/<仓库名>@main/config/tvbox_multi_cn.json
```

---

## 国内线路：GitHub 被墙怎么破

**先看实测结论**（本机 2026-12-14 实测，10 条线路全部 HTTP 200）：

| 档 | 线路 | 实测 | 说明 |
|---|---|---|---|
| 0 | **Gitee raw** | 0.25-0.4s | 国内原生平台，**最稳，首选** |
| 1 | jsDelivr 四个官方节点 | 0.34-0.9s | 腾讯持股，缓存随仓库 push 自动刷新 |
| 2 | jsDelivr 国内CDN | 0.10s | 最快，但缓存最长 24 小时、需手动刷新 |
| 3 | GitHub 代理（ghproxy / gh-proxy） | 0.4-0.9s | 源站挂了还能撑一会 |
| 4 | GitHub 直连 | 0.3-0.9s | 时通时不通，零依赖兜底 |

**GitHub 内容本身可以完整绕过去**——墙的是 `github.com` 的网页，
不是 jsDelivr / Gitee 这些 CDN 节点。

### Gitee 的内容审核：普通版被拦，干净版放行

Gitee 有内容审核，而且**按文件判**。实测同一个仓库里的文件：

| 文件 | Gitee 状态 | 原因 |
|---|---|---|
| `tvbox.json`（普通版全量） | **451 拦截** | 里面是 51 个采集 API，其中含成人站地址 |
| `tvbox_top.json`（普通版精简） | **451 拦截** | 同上 |
| `tvbox_multi_cn.json`（普通版多仓入口） | 200 | 只含线路地址，不含采集 API |
| `tvbox_clean*.json`（无成人版全部） | **200 正常** | 只有 11 个正经影视站 |

所以最终是**各取所需**：

- 普通版只能走 GitHub + jsDelivr + 代理（`build_multi` 会自动剔除 451 线路）
- **无成人版的国内主线直接用 Gitee** —— 审核能过，且 Gitee raw 实测 0.68s，是最快的线路

> 一个坑：Gitee 审核是**异步**的。刚 push 上去的几分钟内 raw 返回 404（还没扫完），
> 扫完放行后才变 200。碰到 404 别急着判死刑，等一两分钟再试。
>
> 另一个坑：入口地址模板必须**按平台区分**。Gitee 仓库如果套用 GitHub 的
> jsDelivr 模板，会生成 `cdn.jsdelivr.net/gh/<Gitee用户名>/…` 这种
> 根本不存在的 GitHub 仓库地址 —— 填进盒子必然 404。
> `mirror.py` 里因此拆出了 `GITEE_ENTRY_TEMPLATES`。

### 怎么实现自动降级

利用 TVBox 的**多仓配置**格式：

```json
{ "urls": [ {"name": "Gitee·raw", "url": "https://gitee.com/..."},
             {"name": "jsDelivr·主站", "url": "https://cdn.jsdelivr.net/gh/..."},
             ... ] }
```

播放器拉多仓配置时会**逐条尝试，第一条通的自动生效**。
所以你在盒子上只填**一个地址**，背后有 10 条线路兜底。

多仓配置由 `publish.py` 自动生成，顺序按「档位 → 实测延迟」排。

### 先测一下你这边哪条线路通

```bash
python scripts/mirror_test.py --bench          # 用公共样本测，仓库还没建也能跑
python scripts/mirror_test.py --repo github:<用户名>/<仓库名>   # 测你的真实仓库
```

输出是速度排行表，并生成 `config/tvbox_multi_cn.json` 和 `config/线路测速.txt`。

> ⚠️ **测不通的线路也会保留在配置里**。我的网络 ≠ 电视盒子的网络
> （不同宽带、不同运营商），留着才能在盒子那边兜底。

### 三档托管方案，按省心程度选

**① 只用 GitHub + jsDelivr（零门槛，你现在就能用）**

```bash
python scripts/publish.py --repo https://github.com/<用户名>/<仓库>.git
```

实测 jsDelivr 四个节点全通，够用。缺点：偶尔会有 CDN 缓存延迟。

**② 加一个 Gitee（最稳，推荐）**

在 gitee.com 注册 → 新建仓库 → 然后：

```bash
python scripts/publish.py \
    --repo https://github.com/<用户名>/<仓库>.git \
    --gitee https://gitee.com/<用户名>/<仓库>.git
```

Gitee 是国内原生平台，实测最快最稳。
⚠️ Gitee 新账号需要**实名认证**后才能创建/推送公开仓库，认证要等审核。

**③ 对象存储（最稳但要花钱）**

阿里云 OSS / 腾讯云 COS，直接当静态文件托管，绑 CDN 域名后速度最快。
适合不想折腾 git 的人，但需要账号、域名备案。

### 让 Gitee 每天自动同步

在 GitHub 仓库的 `Settings → Secrets and variables → Actions` 加三个 Secret：

| 名称 | 值 | 说明 |
|---|---|---|
| `GITEE_USER` | 你的 Gitee 用户名 | |
| `GITEE_REPO` | `用户名/仓库名` | 如 `fanxy01/tvbox-config` |
| `GITEE_TOKEN` | Gitee 私人令牌 | 勾选 `projects` 权限 |

工作流每天跑完会**自动把产物推到 Gitee**，两边始终一致。

### 盒子上的操作要点

1. **播放器安装**：架构选 `arm64-v8a`（大多数新盒子）或 `armeabi-v7a`（旧盒子），
   装错直接闪退。系统设置里要允许「安装未知来源应用」。
2. **配置地址**：粘贴完整 URL，别少 `https://` 前缀、别多空格。
3. **播放卡顿**：播放页「设置」里换解码（软解/硬解）。
4. **低配盒子**：用 `tvbox_top.json`（12 个源），配置更轻、加载更快。
5. **多仓模式**：填 `tvbox_multi_cn.json` 就能自动降级，不用手动切线路。

### 部署包里有什么

```
deploy/
├── tvbox.json           全量配置（29 站 + 27 直播）
├── tvbox_top.json       精简配置（12 站，低配盒子用）
├── tvbox_multi.json     多仓索引
├── tvbox_multi_cn.json  多仓降级配置（国内线路自动切换）← 盒子填这个
├── 订阅地址.txt         所有可用订阅地址，按推荐排序，可直接抄
└── README.txt           盒子操作说明（纯文本，可在电视浏览器打开）
```

`deploy/README.txt` 就是给电视看的说明，盒子浏览器打开
`http://<你的IP>:8000/README.txt` 就能直接照着操作。

---

## 怎么用起来（Win-Box 桌面版）

**方式 A · 本机局域网（先验证）**

```bash
python scripts/serve.py
```

脚本会打印你的局域网 IP。把 `http://<你的IP>:8000/tvbox.json` 填进
TVBox 的「设置 → 配置地址」。手机和电脑连同一个 Wi-Fi 即可。

**方式 B · GitHub 托管（长期用）**

见上文「方式 B · GitHub 托管」。

## 自己加源

想加某个站点，两种方式：

**A. 加一个苹果CMS 站点**（推荐，零代码）

编辑 `scripts/harvest.py` 顶部的 `SEED_CONFIGS`，加一条配置地址；
或者更直接——新建 `config/mysites.json`：

```json
["https://你想加的站点/api.php/provide/vod/"]
```

然后在 `harvest.py` 里读这个文件追加到候选池即可。

**B. 抓一个没有采集接口的网站**（要写爬虫）

TVBox 的 `type >= 2` 站点靠 **JAR** 或 **JS 扩展** 抓网页。这条路要写代码、
且播放器会下载执行第三方代码，安全成本高。具体做法：

- JS 扩展（drpy2 风格）：写一个 JS 文件，用 `rule` + `request` 描述抓取逻辑，
  托管到 jsDelivr，配置里写：

```json
{ "key": "mysite", "name": "我的站", "type": 3, "api": "csp_MySite", "ext": "https://cdn.jsdelivr.net/gh/你/仓库@main/spider.js" }
```

- JAR 扩展（CatVodSpider）：Android Java，打包成 jar，配置里 `jar` 字段指向它，
  并用 `md5` 字段固定校验值。

## 配置字段速查

```jsonc
{
  "spider": "",              // 顶层爬虫引擎。留空 = 不加载任何 JAR（最安全）
  "sites": [
    {
      "key": "zuidapi",       // 唯一标识
      "name": "非凡资源网·直连", // 显示名
      "type": 1,             // 0/1 = 苹果CMS采集站；>=2 = 需要执行 JAR
      "api": "https://.../api.php/provide/vod/",
      "searchable": 1,       // 支持搜索
      "quickSearch": 1,      // 支持快速搜索
      "changeable": 1,       // 支持换源
      "categories": ["电影","电视剧"]  // 分类名，覆盖接口自带分类
    }
  ],
  "parses": [                // 解析线路：直链播不了时用它兜底
    { "name": "Json聚合", "type": 1, "url": "csp_Json" }
  ],
  "lives": [                 // 直播
    { "name": "综合直播", "type": 0, "url": "http://.../iptv.m3u",
      "playerType": 1, "ua": "okhttp/3.8.1", "timeout": 20 }
  ]
}
```

## 探活的三态判定

只看 HTTP 200 会把错误页当成功。这个工具用**三态**：

- **alive** —— 列表、详情（拿到真实 `vod_play_url`）、搜索三段全过
- **dead** —— 明确返回错误码 / 空列表 / 不是 JSON
- **unknown** —— 超时、403、限流、证书问题

`unknown` 一律**保留**不删。采集站大多在 GitHub 的服务器上跑，
网络环境和用户本地不同，误杀会直接让源变空。

## 目录结构

```
tvbox/
├── scripts/
│   ├── common.py      # 公共库：HTTP、状态码抓取、地址规范化、安全校验、并发
│   ├── harvest.py     # 1 收集
│   ├── probe.py       # 2 探活（含主流影视覆盖度检测）
│   ├── playtest.py    # 3 验播
│   ├── fetch_names.py # 4 取名
│   ├── build.py       # 5 生成（排序 + 去重在这里）
│   ├── deploy.py      # 6 生成盒子部署包
│   ├── publish.py     # 7 推到 GitHub / Gitee，生成多仓降级配置
│   ├── mirror.py      # 国内线路池定义（档位 + 模板）
│   ├── mirror_test.py # 实测各线路延迟，生成最优顺序
│   ├── serve.py       # 本地服务
│   ├── check_winbox.py         # 按 Win-Box 官方示例校验配置
│   ├── winbox_import.py        # 导入到 Win-Box（自动备份）
│   ├── make_winbox_validator.py# 抽取 Win-Box 自己的解析器做验证
│   ├── asar.py / parse_lnk.py  # 读取 Electron asar / Windows 快捷方式
├── config/
│   ├── sources.json   # 候选池
│   ├── probe.json     # 探活 + 验播 + 覆盖度报告
│   ├── names.json     # 站点名字
│   ├── tvbox.json     # 全量成品
│   ├── tvbox_top.json # 精简成品
│   ├── tvbox_multi.json     # 多仓索引
│   ├── tvbox_multi_cn.json  # 多仓降级配置（国内线路自动切换）
│   ├── 订阅地址.json          # 订阅地址元信息（入口 + 内容线路）
│   └── 线路测速.txt           # 线路速度排行报告
├── deploy/            # 盒子部署包（deploy.py 生成）
└── .github/workflows/update.yml
```

---

# 接入 Win-Box（CatVod 引擎 Windows 桌面版）

Win-Box 是 TVBox 的 Windows 桌面移植版，装在
`C:\Users\fanxy\AppData\Local\Programs\Win-Box`。
它内部跑的是真正的 CatVod 引擎（会拉起 `java.exe` 执行 JAR），
所以 **type=3 的 jar/JS 蜘蛛源在桌面版也能跑**，这是它相对手机版的优势。

## 它的配置格式

官方示例文件在
`resources/app.asar.unpacked/resources/config.example.json`，
原文写得很清楚：

- 顶层：`version` / `spider` / `flags` / `sites` / `lives`（另有 `parses` / `ads` / `wallpaper` 等）
- `type=0` → 苹果 CMS（XML）；`type=1` → 苹果 CMS（JSON）；`type=3` → Spider
- `type=3` 时 `api` 以 `.js` 结尾走 JS 沙箱，形如 `csp_XXX` 走 JVM 桥（jar/dex）
- **`api` 以 `.py` 结尾桌面版不支持**（与安卓 normal flavor 一致）
- 可以「粘贴 JSON 文本导入」或「从地址导入」，导入是**全量替换**

我们的 `config/tvbox.json` 就是这个格式，直接可用。

## 验证：用它自己的解析器检查

`make_winbox_validator.py` 会从 `app.asar` 里抽出 Win-Box 自己的
`parseSiteConfig` 函数，用 Node 跑一遍：

```bash
python scripts/make_winbox_validator.py
```

输出：

```
✅ parseSiteConfig 通过
   sites  : 29
   lives  : 27
   parses : 3
   flags  : 0
   spider : ""
   warns  : []
```

`parses` 比我们写的多 1 条，是应用自动补的「超级解析」。零警告。

> 注：`parseLives` 里用了 `clampLiveTimeout`，一旦这个依赖缺失，
> 异常会被 `try/catch` 静默吞掉，表现为「lives 解析出 0 条」——
> 校验器会自动补齐依赖并复查，避免这种假通过。

## 导入（两种方式）

**方式 A · 写进配置文件（已自动备份，可随时回滚）**

```bash
python scripts/winbox_import.py config/tvbox.json "自建源(29站)"
```

会做这些事：
1. 备份 `user-config.json` → `user-config.json.bak-<时间戳>`
2. 新增一个 profile（原样保留你之前的所有订阅，不删任何东西）
3. 切到新 profile，重建 `sources` / `lives` / `parses` / `global`

回滚：

```bash
python scripts/winbox_import.py --restore "<备份文件路径>"
```

**方式 B · GUI 手动导入**

Win-Box →「配置」页 → 粘贴 JSON 文本 / 从地址导入。
地址填本地服务的话先跑：

```bash
python scripts/serve.py
```

然后填 `http://<你的电脑IP>:8000/tvbox.json`。

## 手动测试清单

启动 Win-Box 后按这个顺序验：

1. **源列表**：首页应出现 29 个源，名字形如 `非凡资源网·直连`（带「直连」标记的是已验证能直接出 m3u8 的）
2. **搜索**：随便搜一部片子（如「流浪地球」），几个源应能出结果
3. **播放**：点进详情 → 选集 → 播放，确认进度条在走
4. **直播**：切到直播页，27 条线路应有节目单
5. **换源**：播放页点「换源」，同一部片在不同源之间切换是否都可用

## 两个已知点

- **豆瓣元数据 403**：日志里常见 `meta:豆瓣 搜索失败 status=403`，
  是豆瓣对非浏览器 UA 的风控，10 分钟后自动恢复。不影响看片，只是详情页的评分/简介可能缺失。
- **自动更新检查失败**：日志里一串 GitHub 镜像 404/403，
  是应用的更新检查走了一批失效镜像。不影响主功能。
- **订阅抓取的 UA 阶梯**：应用订阅时会依次尝试「默认 UA → okhttp UA → okhttp UA + Referer」，
  日志里默认 UA 拿到 HTML 页、okhttp UA 才拿到 JSON。
  我们的本地服务返回标准 JSON，任何 UA 都能命中。

## 安全提醒

- 本工具生成的配置**全部 type=1**，不加载任何 JAR，播放器端不执行第三方代码。
- `common.py` 里的 `is_private_host` 会剔除指向内网/环回/占位域名的地址，
  防止解析接口把请求打到你的局域网。
- 探活时部分站点证书不规范，工具会在证书校验失败后降级重试一次。
- 自制源请只接入你有权访问的内容；接口可能随时失效，流水线靠每日巡检维持。
