const config = require('./config');

let redirectingToLogin = false;

function getAppSafe() {
  return getApp();
}

function resolveAssetUrl(url) {
  if (!url) return '';
  if (/^https?:\/\//i.test(url) || url.startsWith('data:')) {
    return url;
  }
  const cfg = config.getRuntimeConfig();
  const baseRaw = cfg.mode === 'cloud' ? (cfg.assetBaseUrl || cfg.apiBaseUrl || '') : (cfg.apiBaseUrl || '');
  const base = baseRaw.replace(/\/+$/, '');
  return base ? base + url : url;
}

function handleUnauthorized() {
  const app = getAppSafe();
  if (app && app.clearSession) {
    app.clearSession();
  }
  if (redirectingToLogin) return;
  const pages = getCurrentPages();
  const current = pages[pages.length - 1];
  if (current && current.route === 'pages/login/login') return;
  redirectingToLogin = true;
  wx.reLaunch({
    url: '/pages/login/login',
    complete: () => {
      setTimeout(() => {
        redirectingToLogin = false;
      }, 600);
    },
  });
}

function request(path, options = {}) {
  const { method = 'GET', data, auth = true } = options;
  const cfg = config.getRuntimeConfig();
  const app = getAppSafe();
  const token = (app && app.globalData && app.globalData.token) || wx.getStorageSync('doso_token') || '';

  const headers = {
    'Content-Type': 'application/json',
  };
  if (auth && token) {
    headers.Authorization = `Bearer ${token}`;
  }

  return new Promise((resolve, reject) => {
    const onResponse = (statusCode, respData) => {
      if (statusCode === 401) {
        if (auth) handleUnauthorized();
        const msg = (respData && respData.error) || '登录已失效，请重新登录';
        reject(new Error(msg));
        return;
      }
      if (statusCode >= 200 && statusCode < 300) {
        resolve(respData);
        return;
      }
      const errMsg = (respData && respData.error) || `请求失败 (${statusCode})`;
      reject(new Error(errMsg));
    };

    if (cfg.mode === 'cloud' && wx.cloud && wx.cloud.callContainer) {
      if (!cfg.cloudEnv || !cfg.cloudService) {
        reject(new Error('请先在配置中填写微信云托管环境 ID 与服务名'));
        return;
      }
      wx.cloud.callContainer({
        config: { env: cfg.cloudEnv },
        path,
        method,
        header: Object.assign({ 'X-WX-SERVICE': cfg.cloudService }, headers),
        data,
        success: (res) => onResponse(res.statusCode, res.data),
        fail: (err) => reject(new Error(err.errMsg || '云托管请求失败')),
      });
      return;
    }

    const baseUrl = (cfg.apiBaseUrl || 'http://localhost:8787').replace(/\/+$/, '');
    wx.request({
      url: baseUrl + path,
      method,
      header: headers,
      data,
      timeout: 15000,
      success: (res) => onResponse(res.statusCode, res.data),
      fail: () => reject(new Error(`无法连接服务（${baseUrl}），请确认后端已启动`)),
    });
  });
}

function guessMimeByExt(ext) {
  const map = {
    png: 'image/png',
    jpg: 'image/jpeg',
    jpeg: 'image/jpeg',
    gif: 'image/gif',
    webp: 'image/webp',
    pdf: 'application/pdf',
    doc: 'application/msword',
    docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    xls: 'application/vnd.ms-excel',
    xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    ppt: 'application/vnd.ms-powerpoint',
    pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    txt: 'text/plain',
    md: 'text/markdown',
    zip: 'application/zip',
    mp4: 'video/mp4',
  };
  return map[ext] || 'application/octet-stream';
}

function uploadLocalFile(filePath, fileName, mimeType) {
  return new Promise((resolve, reject) => {
    const fs = wx.getFileSystemManager();
    fs.readFile({
      filePath,
      encoding: 'base64',
      success: (res) => {
        const rawName = fileName || filePath.split('/').pop() || `upload_${Date.now()}`;
        const ext = (rawName.split('.').pop() || 'bin').toLowerCase();
        const mime = mimeType || guessMimeByExt(ext);
        request('/api/uploads', {
          method: 'POST',
          data: {
            name: rawName,
            type: mime,
            data: `data:${mime};base64,${res.data}`,
          },
        })
          .then(resolve)
          .catch(reject);
      },
      fail: () => reject(new Error('读取本地文件失败（单文件需小于 20MB）')),
    });
  });
}

module.exports = {
  request,
  resolveAssetUrl,
  uploadLocalFile,
  // 认证与账号
  login: (empNo, password) => request('/api/auth/login', { method: 'POST', data: { empNo, password }, auth: false }),
  wxAutoLogin: () => request('/api/auth/wx-auto-login', { method: 'POST', data: {}, auth: false }),
  logout: () => request('/api/auth/logout', { method: 'POST', data: {} }),
  getMe: () => request('/api/auth/me'),
  changePassword: (oldPassword, newPassword) => request('/api/auth/password', { method: 'POST', data: { oldPassword, newPassword } }),
  updateProfile: (payload) => request('/api/auth/profile', { method: 'POST', data: payload }),
  // 全局数据与审计
  getState: () => request('/api/state'),
  getAudit: () => request('/api/audit'),
  // 事项操作
  createTask: (payload) => request('/api/tasks', { method: 'POST', data: payload }),
  editTask: (taskId, payload) => request(`/api/tasks/${taskId}/edit`, { method: 'POST', data: payload }),
  deleteTask: (taskId) => request(`/api/tasks/${taskId}/delete`, { method: 'POST', data: {} }),
  toggleChecklist: (taskId, itemId, done) => request(`/api/tasks/${taskId}/checklist`, { method: 'POST', data: { itemId, done } }),
  addChecklist: (taskId, text) => request(`/api/tasks/${taskId}/checklist-add`, { method: 'POST', data: { text } }),
  deleteChecklist: (taskId, itemId) => request(`/api/tasks/${taskId}/checklist-delete`, { method: 'POST', data: { itemId } }),
  postUpdate: (taskId, payload) => request(`/api/tasks/${taskId}/update`, { method: 'POST', data: payload }),
  postAnnotation: (taskId, type, text) => request(`/api/tasks/${taskId}/annotate`, { method: 'POST', data: { type, text } }),
  postComment: (taskId, text) => request(`/api/tasks/${taskId}/comment`, { method: 'POST', data: { text } }),
  // 员工管理（Boss）
  createUser: (payload) => request('/api/users', { method: 'POST', data: payload }),
  setUserRole: (empNo, role) => request(`/api/users/${empNo}/role`, { method: 'POST', data: { role } }),
  updateUser: (empNo, payload) => request(`/api/users/${empNo}/update`, { method: 'POST', data: payload }),
  resetUserPassword: (empNo, password) => request(`/api/users/${empNo}/reset-password`, { method: 'POST', data: { password } }),
  // 企业微信推送状态与测试
  getWecomStatus: () => request('/api/wecom/status'),
  testWecomPush: (empNo) => request('/api/wecom/test', { method: 'POST', data: { empNo } }),
};
