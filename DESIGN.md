# 阶段 1 设计系统

## 视觉方向

克制、清爽、偏 Linear、Notion、Figma 的现代工具感。任务信息优先，使用侧边面板承载详情，减少阻塞式弹窗。

## 布局

- 8pt 网格
- 常用间距 4、8、12、16、24、32
- 桌面内容最大宽度 1440px
- 375、768、1440 宽度响应式检查
- 桌面五列任务看板
- 窄屏横向滚动看板，保留完整列宽
- 触控目标至少 44px

## Token

```css
--bg: #f7f8fa;
--surface: #ffffff;
--surface-muted: #f1f3f5;
--border: #e3e7eb;
--primary: #2563eb;
--primary-hover: #1d4ed8;
--success: #16a34a;
--warning: #d97706;
--danger: #dc2626;
--text: #17202a;
--muted: #667085;
--disabled: #98a2b3;
--r-sm: 8px;
--r-md: 12px;
--shadow-sm: 0 1px 2px rgb(16 24 40 / 6%);
--shadow-md: 0 8px 24px rgb(16 24 40 / 10%);
--motion-fast: 150ms ease-out;
--motion-normal: 220ms ease-out;
```

## 状态清单

页面、按钮、输入框、任务卡片和网络选择项都预留了默认、hover、focus-visible、active、disabled、loading、error、empty、success 状态。

阶段 1 保留 Python 静态服务和局域网入口，方便公司内网直接使用。阶段 2 再接入实时协作内核。

## 阶段 3

- 任务详情包含评论区和操作记录。
- 权限管理按负责人、发布人、老板 / 审核人三类角色展示。
- 同一局域网登记用户可以修改角色，服务端写入审计日志。
- 审计日志以时间倒序展示进入、任务和权限变化。

## 时间与角色增强

- 发布任务默认使用当前系统时间作为固定截止时间的初始值。
- 截止时间可切换为固定时刻或持续时长。
- 老板、发布人和审核人共享审核权限，负责人负责认领和反馈。
