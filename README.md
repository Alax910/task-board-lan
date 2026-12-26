# DOSO Robotics · 事项进展看板（Web + 微信小程序 + 微信实时弹窗）

面向 **DOSO Robotics** 内部团队的事项进展协作看板。后端基于 **Python 3.8+ 标准库（零第三方依赖）**，支持 **本地局域网一键运行** 与 **微信云托管 24 小时容器部署**，提供 **PC/手机自适应网页端**、**原生微信小程序端**，并原生集成 **企业微信插件（个人微信免装 App 实时卡片弹窗）**。

> **完整复现与交接手册（强烈推荐接手开发者先看）**：请阅读 [DEPLOY_HANDOVER_GUIDE.md](./DEPLOY_HANDOVER_GUIDE.md)，涵盖 **阿里云 DNS、微信云托管、企业微信、微信小程序后台、微信开发者工具** 的全流程配置步骤、避坑经验与后续优化路线图。

---

## 核心特性

- **极简亮色瑞士工业风 UI（双端自适应）**：
  - **Web 网页端**（`public/index.html`）：桌面端宽屏看板 + 表格；手机窄屏（`<= 768px`）自动切换为竖向员工卡片与防横向滚动布局，支持 `Ctrl+V` 直接粘贴截图与拖拽上传文件。
  - **原生微信小程序端**（`miniprogram/`）：支持云托管免域名调用（`wx.cloud.callContainer`）、状态筛选、瑞士编号分组、待办一键勾选、拍照/选本地文件上传与微信原生文档预览、修改个人资料/密码、Boss 员工档案管理。
- **个人微信官方实时卡片弹窗（零费用、免装企业微信 App）**：
  - 通过企业微信自建应用 +「微信插件」推送富文本卡片，员工仅需用个人微信扫码关注一次即永久生效。
  - **7 类事件自动弹窗**：新增事项、编辑事项、删除事项、同步进展/卡点、勾选/取消待办子项、补充待办、管理层批注；卡片内完整展示项目、状态、负责人、截止日期、说明与进度，底部一键直达看板详情。
- **5 天免密自动登录 & 微信身份绑定**：
  - 网页端通过 `localStorage` 持久化登录态，小程序端自动利用云托管 `X-WX-OPENID` 绑定微信号与工号，默认 **5 天内免输密码自动登录**（可通过 `SESSION_TTL_DAYS` 调整）。
- **权限与账号体系**：
  - **唯一 Boss（默认工号 `001`，初始密码 `123456`）**：统一录入/批量录入/编辑/重置密码/停用/注销员工，任免管理层，管理任意事项。
  - **管理层 / 普通员工**：按权限分工，关闭自助注册，保护团队数据安全。

---

## 项目目录结构

```text
task-board-lan/
├── server.py                     # 零依赖 Python 后端（HTTP API / SSE / 企业微信卡片推送 / 5天会话控制）
├── public/
│   └── index.html                # PC + 手机自适应单页前端（含移动端零横向滚动员工卡片）
├── miniprogram/                  # 原生微信小程序完整工程（可直接导入微信开发者工具）
│   ├── app.json / app.js / app.wxss
│   ├── project.config.json       # 小程序工程配置
│   ├── utils/
│   │   ├── config.js             # 云托管模式 / 本地直连模式一键切换
│   │   ├── api.js                # 请求封装、文件上传、微信 OpenID 自动登录
│   │   └── format.js             # 状态/优先级/权限格式化工具
│   └── pages/
│       ├── login/                # 登录页（支持微信 OpenID 静默免登与服务器切换）
│       ├── board/                # 事项总览（瑞士编号分组、搜索筛选、8 秒轮询同步）
│       ├── checklist/            # 待完成清单（一键勾选、行内补充）
│       ├── detail/               # 事项详情（同步进展、图片/文件上传与预览、批注）
│       ├── task-form/            # 新增/编辑事项（说明框下紧贴图片与文件上传）
│       └── mine/                 # 团队与我的（改资料/改密码、员工管理、推送测试）
├── assets/                       # DOSO Robotics 官网原版色值 512x512 PNG 应用图标
├── Dockerfile                    # 微信云托管 / Docker 零依赖容器构建文件
├── .dockerignore                 # 容器打包排除规则
├── .env.local.example            # 环境变量配置模板（真实密钥请放 .env.local，严禁入库）
├── start.sh                      # macOS / Linux 启动脚本
├── 启动任务榜.bat                # Windows 一键启动脚本
├── DEPLOY_HANDOVER_GUIDE.md      # 【核心】全平台部署、复现与交接操作手册
└── MINIPROGRAM_GUIDE.md          # 微信小程序快速导入索引
```

---

## 快速本地复现

```bash
# 1. 克隆仓库
git clone https://github.com/Alax910/task-board-lan.git
cd task-board-lan

# 2. （可选）复制环境变量模板并按需填写推送参数
cp .env.local.example .env.local

# 3. 启动后端服务（仅需 Python 3.8+，无需 pip install）
python3 -u server.py
# 默认本机访问：http://localhost:8787
# 默认 Boss 账号：工号 001，密码 123456
```

### 微信云托管代码包一键打包命令

```bash
rm -f cloudrun-deploy.zip && zip -r cloudrun-deploy.zip Dockerfile server.py public
```

将生成的 `cloudrun-deploy.zip` 上传至微信云托管控制台（端口 `8787`），详细配置请见 [DEPLOY_HANDOVER_GUIDE.md](./DEPLOY_HANDOVER_GUIDE.md)。

---

## 核心环境变量说明

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `PORT` | `8787` | 服务监听端口 |
| `DATA_DIR` | 项目根目录 | 数据与附件存储目录（Docker 内默认 `/app/data`） |
| `DEFAULT_PASSWORD` | `123456` | 初始 Boss（`001`）及新建员工默认密码 |
| `SESSION_TTL_DAYS` | `5` | 网页与小程序免密自动登录有效天数 |
| `BOARD_PUBLIC_URL` | `http://board.inovaxio.com` | 微信推送卡片点击跳转的看板公网根地址 |
| `WECOM_CORP_ID` | 空 | 企业微信企业 ID（配置后启用官方弹窗推送） |
| `WECOM_AGENT_ID` | 空 | 企业微信自建应用 AgentId |
| `WECOM_SECRET` | 空 | 企业微信自建应用 Secret |
| `WECOM_PUSH_ALL` | `0` | 设为 `1` 推可见范围全员 `@all`；设为 `0` 按指派工号精准推送 |
| `WECOM_MINIAPP_ID` | 空 | 同主体企业认证后关联的小程序 AppID（开启直跳小程序卡片） |
