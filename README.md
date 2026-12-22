# PC HOT

## 本地双版本预演

在项目根目录用 Python 3.12 或更新版本执行 `python -m venv .venv` 和 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` 完成首次准备。

双击 `scripts\weekly_build.bat`，只读取本机已有的历史数据。1.0 预览输出到 `.local-weekly/index.html`，2.0 入口为 `v2/index.html`。正式首页和历史文件不改写。不会拉取、提交、推送、调用 AI、查询股价或发送邮件。若本地历史已过期，先核对数据日期，预演失败时不要把旧预览当成新结果。

线上每周任务仍以 GitHub 上的工作流为准。本地预演不会更新线上网站。避免再运行另一份带发信和推送功能的旧批处理，以免重复通知。

PC 行业动态聚合 · 每日精选与硬件日报  
风格参考 [AIHOT](https://aihot.virxact.com/)

## 功能

- 每天自动从公开 RSS 源抓取 PC / 硬件相关新闻
- 生成带热榜 + 时间线的静态页面
- 通过 GitHub Actions 定时更新并推送到 GitHub Pages

## 快速开始（一次性设置）

### 1. 创建 GitHub 仓库

1. 打开 https://github.com/new
2. 仓库名建议：`pc-hot`（或任意名称）
3. 选择 Public
4. **不要**勾选 “Add a README”
5. 点击 Create repository

### 2. 上传本项目代码

在本地打开终端，进入本文件夹，执行（把 `你的用户名` 换成你的 GitHub 用户名）：

```bash
git init
git add .
git commit -m "init: PC HOT"
git branch -M main
git remote add origin https://github.com/你的用户名/pc-hot.git
git push -u origin main
```

### 3. 开启 GitHub Pages

1. 进入仓库 → **Settings** → 左侧 **Pages**
2. Source 选择 **Deploy from a branch**
3. Branch 选 `main`，文件夹选 `/ (root)`
4. 点击 Save

几分钟后，你的网站地址会是：

```
https://你的用户名.github.io/pc-hot/
```

### 4. 开启 Actions 权限（重要）

1. 仓库 → **Settings** → **Actions** → **General**
2. 找到 **Workflow permissions**
3. 选择 **Read and write permissions**
4. 勾选 **Allow GitHub Actions to create and approve pull requests**（可选）
5. 保存

### 5. 手动触发一次更新（测试）

1. 仓库 → **Actions** 标签
2. 左侧选择 **Update PC HOT Daily**
3. 右侧点击 **Run workflow** → Run workflow

运行成功后，`index.html` 会自动更新，网站内容也会刷新。

北京时间每天 01:17 计划采集，每周一 03:37 计划构建两版网站。实际启动可能延迟。两个任务串行访问历史库，按北京时间记录成功采集日期。周构建发现当天尚未采集时先补采，采集失败则停止发布。云端不发邮件。

## 本地手动生成

```bash
pip install feedparser requests beautifulsoup4
python scripts/generate_news.py
```

然后用浏览器打开 `index.html` 预览。

## 自定义

- 修改 `scripts/generate_news.py` 里的 `RSS_SOURCES` 可以增减新闻源
- 修改 `KEYWORDS` 可以调整过滤规则
- 调整 `.github/workflows/daily-collect.yml` 和 `.github/workflows/weekly-build.yml` 中的 UTC 定时表达式可以改变更新频率。

## 说明

- 当前热度是简单模拟数值，不是真实传播热度
- 「推荐理由」目前是固定模板，后续可接入大模型生成更好的总结
- 部分 RSS 源可能偶尔失效或被限制，脚本会尽量容错

## 后续可改进方向

1. 接入更多高质量源（IT之家、快科技、DIGITIMES 等）
2. 用 LLM 生成真正的「推荐理由」
3. 增加搜索、分类标签、历史归档
4. 真实热度计算（结合多源提及频次）

有问题欢迎提 Issue。
