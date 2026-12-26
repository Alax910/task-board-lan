const api = require('../../utils/api');
const fmt = require('../../utils/format');

Page({
  data: {
    taskId: '',
    title: '',
    project: '',
    priority: 'normal',
    status: 'todo',
    deadlineAt: '',
    content: '',
    checklist: [],
    draftChecklist: '',
    attachments: [],
    uploading: false,
    users: [],
    assigneeMap: {},
    submitting: false,
    priorityOptions: [
      { key: 'normal', label: '常规' },
      { key: 'high', label: '高优' },
      { key: 'urgent', label: '紧急' },
    ],
    statusOptions: [
      { key: 'todo', label: '未开始' },
      { key: 'doing', label: '推进中' },
      { key: 'blocked', label: '有卡点' },
      { key: 'done', label: '已完成' },
    ],
  },

  async onLoad(options) {
    const taskId = options.id || '';
    if (taskId) {
      wx.setNavigationBarTitle({ title: '编辑事项' });
      this.setData({ taskId });
    }
    try {
      const stateRes = await api.getState();
      const users = (stateRes.users || []).filter((u) => u.active !== false);
      this.setData({ users });
      if (taskId) {
        const existing = (stateRes.tasks || []).find((t) => t.id === taskId);
        if (existing) {
          const assigneeMap = {};
          (existing.assigneeIds || []).forEach((id) => {
            assigneeMap[id] = true;
          });
          this.setData({
            title: existing.title || '',
            project: existing.project || '',
            priority: existing.priority || 'normal',
            status: existing.status || 'todo',
            deadlineAt: (existing.deadlineAt || '').slice(0, 10),
            content: existing.content || '',
            checklist: (existing.checklist || []).map((c) => ({
              id: c.id,
              text: c.text,
              done: !!c.done,
            })),
            attachments: (existing.attachments || []).map((a) =>
              Object.assign({}, a, {
                isImage: fmt.isImageAttachment(a),
                fullUrl: api.resolveAssetUrl(a.url),
              })
            ),
            assigneeMap,
          });
        }
      }
    } catch (err) {
      wx.showToast({ title: err.message || '加载失败', icon: 'none' });
    }
  },

  onInput(e) {
    const key = e.currentTarget.dataset.key;
    this.setData({ [key]: e.detail.value });
  },

  onPickPriority(e) {
    this.setData({ priority: e.currentTarget.dataset.key });
  },

  onPickStatus(e) {
    this.setData({ status: e.currentTarget.dataset.key });
  },

  onDeadlineChange(e) {
    this.setData({ deadlineAt: e.detail.value });
  },

  onToggleAssignee(e) {
    const empNo = e.currentTarget.dataset.empno;
    const next = Object.assign({}, this.data.assigneeMap);
    if (next[empNo]) {
      delete next[empNo];
    } else {
      next[empNo] = true;
    }
    this.setData({ assigneeMap: next });
  },

  onAddChecklist() {
    const text = this.data.draftChecklist.trim();
    if (!text) return;
    const next = this.data.checklist.concat([{ text, done: false }]);
    this.setData({ checklist: next, draftChecklist: '' });
  },

  onRemoveChecklist(e) {
    const idx = e.currentTarget.dataset.idx;
    const next = this.data.checklist.slice();
    next.splice(idx, 1);
    this.setData({ checklist: next });
  },

  onChooseImages() {
    wx.chooseMedia({
      count: 6,
      mediaType: ['image'],
      sizeType: ['compressed'],
      sourceType: ['album', 'camera'],
      success: async (res) => {
        this.setData({ uploading: true });
        try {
          const added = [];
          for (const f of res.tempFiles) {
            const att = await api.uploadLocalFile(f.tempFilePath);
            added.push(
              Object.assign({}, att, {
                isImage: true,
                fullUrl: api.resolveAssetUrl(att.url),
              })
            );
          }
          this.setData({ attachments: this.data.attachments.concat(added) });
          wx.showToast({ title: `已上传 ${added.length} 张图片`, icon: 'success' });
        } catch (err) {
          wx.showToast({ title: err.message || '图片上传失败', icon: 'none' });
        } finally {
          this.setData({ uploading: false });
        }
      },
    });
  },

  onChooseFiles() {
    wx.chooseMessageFile({
      count: 5,
      type: 'all',
      success: async (res) => {
        this.setData({ uploading: true });
        try {
          const added = [];
          for (const f of res.tempFiles) {
            const att = await api.uploadLocalFile(f.path, f.name);
            added.push(
              Object.assign({}, att, {
                isImage: fmt.isImageAttachment(att),
                fullUrl: api.resolveAssetUrl(att.url),
              })
            );
          }
          this.setData({ attachments: this.data.attachments.concat(added) });
          wx.showToast({ title: `已上传 ${added.length} 个文件`, icon: 'success' });
        } catch (err) {
          wx.showToast({ title: err.message || '文件上传失败', icon: 'none' });
        } finally {
          this.setData({ uploading: false });
        }
      },
    });
  },

  onRemoveAttachment(e) {
    const idx = e.currentTarget.dataset.idx;
    const next = this.data.attachments.slice();
    next.splice(idx, 1);
    this.setData({ attachments: next });
  },

  onPreviewAtt(e) {
    const url = e.currentTarget.dataset.url;
    if (url) wx.previewImage({ current: url, urls: [url] });
  },

  async onSubmit() {
    const title = this.data.title.trim();
    if (!title) {
      wx.showToast({ title: '请输入事项名称', icon: 'none' });
      return;
    }
    const assigneeIds = Object.keys(this.data.assigneeMap);
    const payload = {
      title,
      project: this.data.project.trim() || '通用事项',
      priority: this.data.priority,
      status: this.data.status,
      deadlineAt: this.data.deadlineAt,
      content: this.data.content.trim(),
      assigneeIds,
      checklist: this.data.checklist,
      attachments: this.data.attachments.map((a) => ({
        id: a.id,
        name: a.name,
        type: a.type,
        size: a.size,
        url: a.url,
      })),
    };
    this.setData({ submitting: true });
    try {
      if (this.data.taskId) {
        await api.editTask(this.data.taskId, payload);
        wx.showToast({ title: '修改已保存', icon: 'success' });
      } else {
        await api.createTask(payload);
        wx.showToast({ title: '事项已发布', icon: 'success' });
      }
      setTimeout(() => wx.navigateBack(), 450);
    } catch (err) {
      wx.showToast({ title: err.message || '保存失败', icon: 'none' });
    } finally {
      this.setData({ submitting: false });
    }
  },
});
