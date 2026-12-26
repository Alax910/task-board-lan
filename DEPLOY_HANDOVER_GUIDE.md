# DOSO Robotics 事项进展看板 · 全流程复现与多平台交接手册

本文档记录了从零部署 **Web 看板 + 原生微信小程序 + 微信云托管 + 阿里云域名解析 + 企业微信个人弹窗推送** 的完整实操步骤与踩坑总结。后续接手开发或优化的同学，按本文档顺序操作即可 100% 复现整套生产环境。

---

## 1. 系统整体架构

```mermaid
flowchart LR
  subgraph Client["客户端（24 小时公网可用）"]
    MP["微信小程序<br/>(miniprogram/)"]
    WEB["PC / 手机浏览器<br/>(http://board.inovaxio.com)"]
    WX["员工个人微信<br/>(接收企业微信插件卡片弹窗)"]
  end

  subgraph Cloud["腾讯云 / 微信云托管 (CloudBase Run)"]
    DNS["阿里云 DNS<br/>(board.inovaxio.com CNAME)"]
    SRV["Python 容器服务<br/>(server.py :8787)"]
  end

  subgraph WeCom["企业微信后台"]
    APP["自建应用<br/>DOSO 事项看板"]
    PLUGIN["微信插件<br/>(员工扫码关注一次)"]
  end

  MP -- "wx.cloud.callContainer<br/>(自动注入 X-WX-OPENID)" --> SRV
  WEB -- "HTTP/HTTPS" --> DNS --> SRV
  SRV -- "HTTPS API (带企业可信IP)" --> APP --> PLUGIN --> WX
```

**当前线上已部署的关键标识（交接参考，切勿泄露任何 Secret）**：
- 微信小程序 AppID：`wxe0a6ad0cb0c0c13b`
- 微信云托管环境 ID：`prod-d5g8tb7p71a0f2384`，服务名：`flask-vm5x`
- 绑定自定义域名：`board.inovaxio.com`（归属已备案域名 `inovaxio.com`，阿里云原装 DNS）
- 企业微信企业名称：`穹沛科技`，自建应用：`DOSO 事项看板`（AgentId：`1000002`）

---

## 2. 本地开发与调试（零依赖）

1. **后端启动**：
   ```bash
   cp .env.local.example .env.local
   # 按需在 .env.local 中填入测试用的企业微信参数（该文件已加入 .gitignore）
   python3 -u server.py
   ```
   - 健康检查：`GET http://127.0.0.1:8787/health` → 返回 `{"ok": true, "service": "事项进展看板"}`
   - 默认 Boss 账号：工号 `001`，密码 `123456`
2. **数据目录**：首次运行自动生成 `data.json`（员工、事项、动态）、`sessions.json`（带 5 天过期时间的会话）、`uploads/`（上传的图片与文件附件）。

---

## 3. 微信开发者工具与微信小程序操作说明

### 3.1 导入与本地/云端联调
1. 打开 **微信开发者工具** → **导入项目**，目录选择仓库中的 `miniprogram/` 文件夹。
2. 确认 `miniprogram/project.config.json` 中的 `appid` 为当前小程序 AppID（`wxe0a6ad0cb0c0c13b`）。
3. 连接模式在 `miniprogram/utils/config.js` 中统一控制：
   - **生产/云托管模式（默认）**：`mode: 'cloud'`，自动通过 `wx.cloud.callContainer` 调用云托管服务，无需域名备案即可发起 API 请求。
   - **本地调试模式**：在小程序登录页底部点击 **「连接设置 → 切换」**，可临时切为 `HTTP` 并填写 `http://localhost:8787`（需在开发者工具右上角「详情 → 本地设置」勾选「不校验合法域名」）。
   - **附件图片与文档下载域名**：`config.js` 中的 `assetBaseUrl` 用于拼接 `/uploads/...` 完整地址，需在微信小程序后台 **「开发管理 → 开发设置 → 服务器域名 → downloadFile 合法域名」** 中配置对应 HTTPS 域名，真机点击附件才能正常打开 PDF/Word/PPT/Excel。

### 3.2 小程序体验版、提审与备案避坑指南
- **体验版**：在微信开发者工具点右上角 **「上传」** 后，登录 https://mp.weixin.qq.com/ → **「管理 → 版本管理」** 将该版本设为体验版，在「成员管理」中添加体验成员（最多 15 人）即可在审核前真机使用。
- **小程序备案（强制）**：中国大陆小程序正式发布前必须在后台完成「小程序备案」（免费、个人身份证即可，非域名备案）。
  - *避坑 1*：若通讯地址与身份证户籍省市不一致，系统会要求上传「居住/暂住证明」；在校生可传学生证/学籍证明，或将备案省市改回户籍省市即可免传。
  - *避坑 2*：初审通过后手机会收到工信部 **`12381`** 核验短信，**必须在 24 小时内**点击短信链接核验，否则退回。
- **个人主体代码审核避坑**：
  - 严禁出现自由社区/评论互动区（当前 `pages/detail/detail.wxml` 已隐藏评论区）。
  - 服务类目选 **「工具 → 备忘录」** 或 **「工具 → 效率」**。
  - 提交审核时，「测试账号」务必选 **「需登录账号才可使用」** 并填写测试编号 `001` / 密码 `123456`。
  - 因调用了图片/文件上传接口，须在后台完善 **「用户隐私保护指引」**，声明收集「选中的照片或视频信息」用于上传进展成果图片。
- **WXSS 样式避坑**：在 `app.json` 开启 `"style": "v2"` 时，微信原生 `<button>` 默认宽度为 `184px`，已在 `app.wxss` 中通过 `width: auto !important;` 全局覆盖，全宽按钮统一追加 `.btn-block`。

---

## 4. 微信云托管（CloudBase Run）部署与运维

### 4.1 打包与发布
每次修改 `server.py` 或 `public/index.html` 后，在项目根目录执行：
```bash
rm -f cloudrun-deploy.zip && zip -r cloudrun-deploy.zip Dockerfile server.py public
```
1. 登录微信云托管控制台：https://cloud.weixin.qq.com/
2. 左侧 **「服务管理 → 服务列表」** → 进入服务 `flask-vm5x` → **「部署发布」** → 点击绿色 **「发布」**。
3. 选择方式选 **「上传代码包」**，上传刚生成的 `cloudrun-deploy.zip`，端口填 **`8787`**，点击发布（约 1～2 分钟生效）。
4. 新版本成为「线上版本」后，**务必删除历史旧版本**，避免多个旧实例空跑产生额外费用。

### 4.2 服务设置（规格、副本与环境变量）
进入 **「服务设置」**：
- **容器规格**：`CPU 0.25 核` / `内存 0.5 G`（纯 Python 标准库极轻，最省钱）。
- **实例副本数**：`最小 1` / `最大 1`（当前使用容器本地 `data.json` 存储，锁死单实例可防止休眠重置与多实例数据不一致）。
- **环境变量**（在控制台保密填入，**严禁写入 Git 代码库**）：
  - `WECOM_CORP_ID`
  - `WECOM_AGENT_ID`
  - `WECOM_SECRET`
  - `WECOM_PUSH_ALL=1`（需要按指派人精准推送时改为 `0`）
  - `SESSION_TTL_DAYS=5`
  - `BOARD_PUBLIC_URL=http://board.inovaxio.com`

---

## 5. 阿里云域名解析与自定义域名绑定

**核心前提**：微信云托管绑定自定义域名，以及企业微信配置「可信域名」，均要求该域名：
1. **已完成工信部 ICP 备案**（可在阿里云右上角「备案」查看）；
2. **不是腾讯云公共测试域名**（`*.tcloudbase.com` 会被企业微信直接拦截为第三方服务商域名）；
3. **DNS 服务器位于当前可操作的控制台**（可通过 `dig +short NS 你的域名 @223.5.5.5` 确认，`hichina.com` 表示阿里云原装 DNS）。

**绑定操作步骤（以 `board.inovaxio.com` 为例）**：
1. 在微信云托管左侧 **「自定义域名 → 添加域名」** 输入 `board.inovaxio.com`，复制页面给出的 **TXT 归属权校验记录**：
   - 主机记录：`_cloudbase-challenge.board`
   - 记录类型：`TXT`
   - 记录值：云托管环境 ID（`prod-d5g8tb7p71a0f2384`）
2. 在 **阿里云控制台 → 域名与网站 → 域名列表 → `inovaxio.com` → 解析** 添加上述 `TXT` 记录，等 10 秒回到云托管点 **「重新验证」**。
3. 校验通过后关联服务 `flask-vm5x`，点确定获取云托管分配的 **CNAME 地址**（如 `board.inovaxio.com.tcbaccess.tencentcloudbase.com`）。
4. 回到阿里云 `inovaxio.com` 解析，新增一条 **`CNAME`** 记录（主机记录 `board`，记录值为上一步的 CNAME 地址）。
5. 终端验证解析与连通性：
   ```bash
   dig +short CNAME board.inovaxio.com @223.5.5.5
   curl -i http://board.inovaxio.com/health
   ```

---

## 6. 企业微信与「个人微信实时弹窗」配置

### 6.1 建团队与创建应用
1. 登录企业微信管理后台：https://work.weixin.qq.com/（支持免营业执照免费创建 200 人以内团队；注意新创建企业 7 天内不可转让创建者身份）。
2. **获取 CorpID**：左侧 **「我的企业 → 企业信息」** 最底部复制「企业 ID」。
3. **创建自建应用**：左侧 **「应用管理 → 自建 → 创建应用」**（Logo 可直接使用本仓库 `assets/doso-icon-logo.png` 或 `assets/doso-icon-D.png`）：
   - 记录 **`AgentId`**；
   - 点击 **`Secret` → 查看**（注意：须在企业微信 App 或电脑客户端中点击「前往查看」，个人微信内链接不可点击）；
   - **可见范围**：务必把所有需要接收弹窗的同事或整个部门勾选进去！新拉进通讯录的同事若不在可见范围内，将收不到任何推送。

### 6.2 解锁可信域名与企业可信 IP（关键！）
企业微信强制要求先验证「可信域名」后才能配置「企业可信 IP」，否则调用发消息接口会报 `60020: not allow to access from your ip`：
1. 在应用详情页点 **「设置可信域名」** → 第一行填入 `board.inovaxio.com` → 点 **「申请校验域名」** 下载 `WW_verify_xxxx.txt`。
2. 将该 `.txt` 文件放入本仓库 `public/` 目录，重新打包 `cloudrun-deploy.zip` 发布至微信云托管，确认 `http://board.inovaxio.com/WW_verify_xxxx.txt` 返回 `200 OK` 后，回企业微信点 **「确定」** 通过校验。
3. 点应用详情页 **「企业可信 IP → 配置」**，填入微信云托管服务的公网出口 IP（可通过调用 `POST /api/wecom/test` 从报错信息 `from ip: x.x.x.x` 中精确获取，当前为 `150.158.145.2`）。

### 6.3 员工个人微信免装 App 接收弹窗
- 左侧 **「我的企业 → 微信插件」**：
  - 确保 **「允许成员在微信插件中接收和回复聊天消息」** 保持勾选；
  - 确保 **「成员使用微信插件时需要使用企业微信客户端」** 保持**不勾选**；
  - 将「邀请关注二维码」发给员工，**每人用个人微信扫一次并关注即可永久生效**（注意提醒员工不要在个人微信中把该插件设为消息免打扰）。

### 6.4 当前 7 类卡片弹窗触发逻辑
后端 `server.py` 已通过异步线程发送企业微信 `textcard` 富文本卡片（含完整细节与底部「查看详情」链接）：
1. 新增事项（`POST /api/tasks`）
2. 编辑事项（`POST /api/tasks/:id/edit`）
3. 删除事项（`POST /api/tasks/:id/delete`）
4. 同步最新进展 / 变更状态（`POST /api/tasks/:id/update`）
5. 勾选或取消待办子项（`POST /api/tasks/:id/checklist`）
6. 新增待办子项（`POST /api/tasks/:id/checklist-add`）
7. 管理层发表批注（`POST /api/tasks/:id/annotate`）

---

## 7. 给后续接手开发者的优化建议（Roadmap）

1. **【最高优先级】接入云托管自带 MySQL 持久化**：
   - 目前 `data.json`、`sessions.json` 与 `uploads/` 存在容器本地磁盘中，**每次重新部署新版本容器会导致本地文件重置**。
   - 建议将 `state`、`sessions` 迁入云托管已开通的 MySQL（环境变量中已自动注入 `MYSQL_ADDRESS` / `MYSQL_USERNAME` / `MYSQL_PASSWORD`），并将上传附件迁入自带的对象存储（`COS_BUCKET` / `COS_REGION`）。完成后即可将云托管「最小副本数」改回 `0`，既永久不丢数据又进一步降低云托管费用。
2. **【体验升级】企业认证后开启直跳小程序卡片**：
   - 待公司营业执照办理完毕、小程序与企业微信完成同主体认证并互相绑定后，只需在云托管环境变量中配置 `WECOM_MINIAPP_ID=你的小程序AppID`，后端已预留 `miniprogram_notice` 逻辑，卡片点击即可直接拉起微信小程序对应事项详情页（`pages/detail/detail?id=xxx`）。
3. **【通知降噪】按负责人精准推送**：
   - 当团队人数增多时，将企业微信通讯录成员账号（UserID）统一改为看板工号（`001`、`002`...），并将云托管环境变量 `WECOM_PUSH_ALL` 改为 `0`，即可实现“谁负责、谁被批注，只给谁弹微信”。
4. **【安全升级】自定义域名开启 HTTPS**：
   - 在阿里云免费申请 `board.inovaxio.com` 的 DV SSL 证书，上传至微信云托管「自定义域名 → 开启 HTTPS」，并将 `BOARD_PUBLIC_URL` 更新为 `https://board.inovaxio.com`。
