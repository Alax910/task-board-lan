const api = require('../../utils/api');
const config = require('../../utils/config');

Page({
  data: {
    empNo: '',
    password: '',
    submitting: false,
    errorMsg: '',
    showServerConfig: false,
    mode: 'http',
    apiBaseUrl: 'http://localhost:8787',
    cloudEnv: '',
    cloudService: 'task-board',
  },

  onLoad() {
    const cfg = config.getRuntimeConfig();
    this.setData({
      mode: cfg.mode,
      apiBaseUrl: cfg.apiBaseUrl,
      cloudEnv: cfg.cloudEnv,
      cloudService: cfg.cloudService,
    });
    if (cfg.mode === 'cloud') {
      this.tryWxAutoLogin();
    }
  },

  async tryWxAutoLogin() {
    try {
      const res = await api.wxAutoLogin();
      if (res && res.token && res.user) {
        getApp().setSession(res.token, res.user);
        wx.switchTab({ url: '/pages/board/board' });
      }
    } catch (e) {
      // 未绑定微信或首次登录，保持在登录页等待输入工号密码
    }
  },

  onEmpNoInput(e) {
    this.setData({ empNo: e.detail.value.trim(), errorMsg: '' });
  },

  onPasswordInput(e) {
    this.setData({ password: e.detail.value, errorMsg: '' });
  },

  toggleServerConfig() {
    this.setData({ showServerConfig: !this.data.showServerConfig });
  },

  onSelectMode(e) {
    this.setData({ mode: e.currentTarget.dataset.mode });
  },

  onBaseUrlInput(e) {
    this.setData({ apiBaseUrl: e.detail.value.trim() });
  },

  onCloudEnvInput(e) {
    this.setData({ cloudEnv: e.detail.value.trim() });
  },

  onCloudServiceInput(e) {
    this.setData({ cloudService: e.detail.value.trim() });
  },

  onSaveServerConfig() {
    const next = config.saveRuntimeConfig({
      mode: this.data.mode,
      apiBaseUrl: this.data.apiBaseUrl,
      cloudEnv: this.data.cloudEnv,
      cloudService: this.data.cloudService,
    });
    if (next.mode === 'cloud' && wx.cloud && next.cloudEnv) {
      try {
        wx.cloud.init({ env: next.cloudEnv, traceUser: true });
      } catch (err) {
        // 忽略重复初始化
      }
    }
    wx.showToast({ title: '连接配置已保存', icon: 'success' });
    this.setData({ showServerConfig: false });
  },

  async onSubmit() {
    const { empNo, password } = this.data;
    if (!empNo || !password) {
      this.setData({ errorMsg: '请输入工号和密码' });
      return;
    }
    this.setData({ submitting: true, errorMsg: '' });
    try {
      const res = await api.login(empNo, password);
      const app = getApp();
      app.setSession(res.token, res.user);
      wx.switchTab({ url: '/pages/board/board' });
    } catch (err) {
      this.setData({ errorMsg: err.message || '登录失败，请重试' });
    } finally {
      this.setData({ submitting: false });
    }
  },
});
