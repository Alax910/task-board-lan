const api = require('../../utils/api');
const fmt = require('../../utils/format');

Page({
  data: {
    user: null,
    canPublish: false,
    loading: true,
    keyword: '',
    activeStatus: 'all',
    statusFilters: [
      { key: 'all', label: '全部', count: 0 },
      { key: 'doing', label: '推进中', count: 0 },
      { key: 'blocked', label: '有卡点', count: 0 },
      { key: 'todo', label: '未开始', count: 0 },
      { key: 'done', label: '已完成', count: 0 },
    ],
    rawTasks: [],
    usersMap: {},
    groups: [],
  },

  pollTimer: null,

  onShow() {
    const app = getApp();
    if (!app.globalData.token) {
      wx.reLaunch({ url: '/pages/login/login' });
      return;
    }
    this.fetchData(false);
    this.startPolling();
  },

  onHide() {
    this.stopPolling();
  },

  onUnload() {
    this.stopPolling();
  },

  onPullDownRefresh() {
    this.fetchData(true);
  },

  startPolling() {
    this.stopPolling();
    this.pollTimer = setInterval(() => {
      this.fetchData(false, true);
    }, 8000);
  },

  stopPolling() {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  },

  async fetchData(fromPullDown = false, silent = false) {
    if (!silent) {
      this.setData({ loading: true });
    }
    try {
      const [meRes, stateRes] = await Promise.all([api.getMe(), api.getState()]);
      const app = getApp();
      const user = meRes.user;
      app.setSession(app.globalData.token, user);
      app.globalData.stateCache = stateRes;

      const usersMap = fmt.userMapByEmpNo(stateRes.users || []);
      this.setData({
        user,
        canPublish: fmt.hasPerm(user, 'publish'),
        rawTasks: stateRes.tasks || [],
        usersMap,
        loading: false,
      });
      this.rebuildView();
    } catch (err) {
      this.setData({ loading: false });
      if (!silent) {
        wx.showToast({ title: err.message || '加载失败', icon: 'none' });
      }
    } finally {
      if (fromPullDown) {
        wx.stopPullDownRefresh();
      }
    }
  },

  rebuildView() {
    const { rawTasks, usersMap, keyword, activeStatus } = this.data;
    const counts = { all: rawTasks.length, doing: 0, blocked: 0, todo: 0, done: 0 };
    rawTasks.forEach((t) => {
      if (counts[t.status] !== undefined) counts[t.status] += 1;
    });

    const kw = (keyword || '').trim().toLowerCase();
    const filtered = rawTasks.filter((t) => {
      if (activeStatus !== 'all' && t.status !== activeStatus) return false;
      if (!kw) return true;
      const hay = `${t.title || ''} ${t.project || ''} ${t.content || ''} ${t.currentSummary || ''}`.toLowerCase();
      return hay.indexOf(kw) !== -1;
    });

    const map = {};
    const order = [];
    filtered.forEach((t) => {
      const proj = t.project || '通用事项';
      if (!map[proj]) {
        map[proj] = [];
        order.push(proj);
      }
      const st = fmt.statusInfo(t.status);
      const pr = fmt.priorityInfo(t.priority);
      const cl = Array.isArray(t.checklist) ? t.checklist : [];
      const doneCnt = cl.filter((c) => c.done).length;
      const assigneeNames = (t.assigneeIds || [])
        .map((id) => (usersMap[id] ? usersMap[id].name : id))
        .join('、');

      map[proj].push({
        id: t.id,
        title: t.title,
        content: t.content || '',
        currentSummary: t.currentSummary || '',
        status: t.status,
        statusLabel: st.label,
        statusCls: st.cls,
        priority: t.priority || 'normal',
        priorityLabel: pr.label,
        priorityCls: pr.cls,
        checklistTotal: cl.length,
        checklistDone: doneCnt,
        checklistPercent: cl.length ? Math.round((doneCnt / cl.length) * 100) : 0,
        assigneeNames,
        deadlineText: fmt.formatDateShort(t.deadlineAt),
        updatedText: fmt.formatTime(t.updatedAt),
      });
    });

    const groups = order.map((project, idx) => ({
      project,
      indexLabel: idx + 1 < 10 ? `0${idx + 1}` : `${idx + 1}`,
      tasks: map[project],
    }));

    this.setData({
      groups,
      statusFilters: [
        { key: 'all', label: '全部', count: counts.all },
        { key: 'doing', label: '推进中', count: counts.doing },
        { key: 'blocked', label: '有卡点', count: counts.blocked },
        { key: 'todo', label: '未开始', count: counts.todo },
        { key: 'done', label: '已完成', count: counts.done },
      ],
    });
  },

  onSearchInput(e) {
    this.setData({ keyword: e.detail.value });
    this.rebuildView();
  },

  onClearSearch() {
    this.setData({ keyword: '' });
    this.rebuildView();
  },

  onSelectStatus(e) {
    this.setData({ activeStatus: e.currentTarget.dataset.key });
    this.rebuildView();
  },

  onOpenDetail(e) {
    const id = e.currentTarget.dataset.id;
    wx.navigateTo({ url: `/pages/detail/detail?id=${id}` });
  },

  onCreateTask() {
    wx.navigateTo({ url: '/pages/task-form/task-form' });
  },

  goMine() {
    wx.switchTab({ url: '/pages/mine/mine' });
  },
});
