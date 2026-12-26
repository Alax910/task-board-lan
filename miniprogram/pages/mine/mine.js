const api = require('../../utils/api');
const fmt = require('../../utils/format');

Page({
  data: {
    user: null,
    isBoss: false,
    roleLabel: '',
    roleCls: '',
    users: [],
    events: [],
    wecom: { enabled: false, miniappBound: false, pushAll: false },
    showProfileBox: false,
    editName: '',
    editDept: '',
    showPwdBox: false,
    oldPwd: '',
    newPwd: '',
    showAddUser: false,
    newUserEmpNo: '',
    newUserName: '',
    newUserDept: '',
    newUserPwd: '',
    testingPush: false,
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
    try {
      const [meRes, stateRes, auditRes, wecomRes] = await Promise.all([
        api.getMe(),
        api.getState(),
        api.getAudit(),
        api.getWecomStatus().catch(() => ({ enabled: false })),
      ]);
      const user = meRes.user;
      const rInfo = fmt.roleInfo(user.role);
      const users = (stateRes.users || []).map((u) => {
        const ri = fmt.roleInfo(u.role);
        return Object.assign({}, u, { roleLabel: ri.label, roleCls: ri.cls });
      });
      const events = (auditRes.events || []).slice(0, 15).map((ev) => ({
        id: ev.id,
        actorName: ev.actorName || ev.actorEmpNo || '系统',
        detail: ev.detail || '',
        timeText: fmt.formatTime(ev.time),
      }));
      this.setData({
        user,
        isBoss: user.role === 'boss',
        roleLabel: rInfo.label,
        roleCls: rInfo.cls,
        editName: user.name || '',
        editDept: user.department || '',
        users,
        events,
        wecom: wecomRes || { enabled: false },
      });
    } catch (err) {
      wx.showToast({ title: err.message || '加载失败', icon: 'none' });
    } finally {
      if (fromPullDown) wx.stopPullDownRefresh();
    }
  },

  onInput(e) {
    const key = e.currentTarget.dataset.key;
    this.setData({ [key]: e.detail.value });
  },

  toggleProfileBox() {
    this.setData({
      showProfileBox: !this.data.showProfileBox,
      showPwdBox: false,
      editName: (this.data.user && this.data.user.name) || '',
      editDept: (this.data.user && this.data.user.department) || '',
    });
  },

  async onSaveProfile() {
    const name = (this.data.editName || '').trim();
    if (!name) {
      wx.showToast({ title: '姓名不能为空', icon: 'none' });
      return;
    }
    try {
      const res = await api.updateProfile({
        name,
        department: (this.data.editDept || '').trim(),
      });
      if (res && res.user) {
        getApp().setSession(getApp().globalData.token, res.user);
      }
      wx.showToast({ title: '资料已更新', icon: 'success' });
      this.setData({ showProfileBox: false });
      this.loadData(false);
    } catch (err) {
      wx.showToast({ title: err.message || '保存失败', icon: 'none' });
    }
  },

  togglePwdBox() {
    this.setData({ showPwdBox: !this.data.showPwdBox, showProfileBox: false });
  },

  toggleAddUser() {
    this.setData({ showAddUser: !this.data.showAddUser });
  },

  async onChangePassword() {
    if (!this.data.oldPwd || this.data.newPwd.length < 4) {
      wx.showToast({ title: '请输入原密码及至少4位新密码', icon: 'none' });
      return;
    }
    try {
      await api.changePassword(this.data.oldPwd, this.data.newPwd);
      wx.showToast({ title: '密码已更新', icon: 'success' });
      this.setData({ showPwdBox: false, oldPwd: '', newPwd: '' });
    } catch (err) {
      wx.showToast({ title: err.message || '修改失败', icon: 'none' });
    }
  },

  async onCreateUser() {
    const empNo = this.data.newUserEmpNo.trim();
    const name = this.data.newUserName.trim();
    if (!empNo || !name) {
      wx.showToast({ title: '请填写工号和姓名', icon: 'none' });
      return;
    }
    try {
      await api.createUser({
        empNo,
        name,
        department: this.data.newUserDept.trim(),
        password: this.data.newUserPwd.trim() || '123456',
      });
      wx.showToast({ title: '员工已录入', icon: 'success' });
      this.setData({
        showAddUser: false,
        newUserEmpNo: '',
        newUserName: '',
        newUserDept: '',
        newUserPwd: '',
      });
      this.loadData(false);
    } catch (err) {
      wx.showToast({ title: err.message || '录入失败', icon: 'none' });
    }
  },

  async onToggleManager(e) {
    const { empno, role } = e.currentTarget.dataset;
    const nextRole = role === 'manager' ? 'worker' : 'manager';
    try {
      await api.setUserRole(empno, nextRole);
      wx.showToast({ title: '角色已更新', icon: 'success' });
      this.loadData(false);
    } catch (err) {
      wx.showToast({ title: err.message || '操作失败', icon: 'none' });
    }
  },

  onResetPwd(e) {
    const { empno, name } = e.currentTarget.dataset;
    wx.showModal({
      title: '重置密码',
      content: `确定将 ${name}（${empno}）的密码重置为 123456 吗？`,
      success: async (res) => {
        if (!res.confirm) return;
        try {
          await api.resetUserPassword(empno, '123456');
          wx.showToast({ title: '已重置为 123456', icon: 'success' });
        } catch (err) {
          wx.showToast({ title: err.message || '重置失败', icon: 'none' });
        }
      },
    });
  },

  async onTestWecomPush() {
    this.setData({ testingPush: true });
    try {
      const res = await api.testWecomPush(this.data.user.empNo);
      wx.showToast({ title: res.message || '测试消息已发送', icon: 'success' });
    } catch (err) {
      wx.showToast({ title: err.message || '测试失败', icon: 'none' });
    } finally {
      this.setData({ testingPush: false });
    }
  },

  onLogout() {
    wx.showModal({
      title: '退出登录',
      content: '确定要退出当前账号吗？',
      success: async (res) => {
        if (!res.confirm) return;
        try {
          await api.logout();
        } catch (e) {
          // 忽略网络异常，直接清本地会话
        }
        getApp().clearSession();
        wx.reLaunch({ url: '/pages/login/login' });
      },
    });
  },
});
