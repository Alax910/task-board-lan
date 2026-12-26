const api = require('../../utils/api');
const fmt = require('../../utils/format');

Page({
  data: {
    loading: true,
    items: [],
    pendingTaskCount: 0,
    drafts: {},
  },

  onShow() {
    const app = getApp();
    if (!app.globalData.token) {
      wx.reLaunch({ url: '/pages/login/login' });
      return;
    }
    this.loadData(false);
  },

  onPullDownRefresh() {
    this.loadData(true);
  },

  async loadData(fromPullDown = false) {
    this.setData({ loading: true });
    try {
      const stateRes = await api.getState();
      const tasks = (stateRes.tasks || []).filter((t) => t.status !== 'done');
      const items = tasks.map((t) => {
        const st = fmt.statusInfo(t.status);
        return {
          id: t.id,
          project: t.project || '通用事项',
          title: t.title,
          status: t.status,
          statusLabel: st.label,
          statusCls: st.cls,
          remainingNote: t.remainingNote || '',
          checklist: Array.isArray(t.checklist) ? t.checklist : [],
        };
      });
      this.setData({
        items,
        pendingTaskCount: items.length,
        loading: false,
      });
    } catch (err) {
      this.setData({ loading: false });
      wx.showToast({ title: err.message || '加载失败', icon: 'none' });
    } finally {
      if (fromPullDown) wx.stopPullDownRefresh();
    }
  },

  async onToggleSub(e) {
    const { taskid, itemid, done } = e.currentTarget.dataset;
    try {
      await api.toggleChecklist(taskid, itemid, !done);
      await this.loadData(false);
    } catch (err) {
      wx.showToast({ title: err.message || '操作失败', icon: 'none' });
    }
  },

  onDraftInput(e) {
    const taskid = e.currentTarget.dataset.taskid;
    this.setData({ [`drafts.${taskid}`]: e.detail.value });
  },

  async onAddSub(e) {
    const taskid = e.currentTarget.dataset.taskid;
    const text = (this.data.drafts[taskid] || '').trim();
    if (!text) {
      wx.showToast({ title: '请输入待办内容', icon: 'none' });
      return;
    }
    try {
      await api.addChecklist(taskid, text);
      this.setData({ [`drafts.${taskid}`]: '' });
      await this.loadData(false);
    } catch (err) {
      wx.showToast({ title: err.message || '添加失败', icon: 'none' });
    }
  },

  onOpenDetail(e) {
    const id = e.currentTarget.dataset.id;
    wx.navigateTo({ url: `/pages/detail/detail?id=${id}` });
  },
});
