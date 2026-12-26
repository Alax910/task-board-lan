const config = require('./utils/config');

App({
  globalData: {
    user: null,
    token: '',
    stateCache: null,
  },

  onLaunch() {
    const token = wx.getStorageSync('doso_token') || '';
    const user = wx.getStorageSync('doso_user') || null;
    this.globalData.token = token;
    this.globalData.user = user;

    const runtimeCfg = config.getRuntimeConfig();
    if (runtimeCfg.mode === 'cloud' && wx.cloud) {
      try {
        wx.cloud.init({
          env: runtimeCfg.cloudEnv,
          traceUser: true,
        });
      } catch (err) {
        console.warn('微信云托管初始化失败:', err);
      }
    }
  },

  setSession(token, user) {
    this.globalData.token = token || '';
    this.globalData.user = user || null;
    if (token) {
      wx.setStorageSync('doso_token', token);
    } else {
      wx.removeStorageSync('doso_token');
    }
    if (user) {
      wx.setStorageSync('doso_user', user);
    } else {
      wx.removeStorageSync('doso_user');
    }
  },

  clearSession() {
    this.setSession('', null);
    this.globalData.stateCache = null;
  },
});
