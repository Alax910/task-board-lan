/**
 * 连接模式配置
 * - mode: 'cloud' 微信云托管模式（已绑定正式环境 prod-d5g8tb7p71a0f2384，免域名备案即可上线）
 * - mode: 'http'  本地调试直连模式（可在登录页底部“连接设置”中临时切回 http://localhost:8787）
 */
const CONFIG_VERSION = 3;

const DEFAULT_CONFIG = {
  version: CONFIG_VERSION,
  mode: 'cloud',
  apiBaseUrl: 'http://localhost:8787',
  assetBaseUrl: 'https://flask-vm5x-373436-11-1581075426.sh.run.tcloudbase.com',
  cloudEnv: 'prod-d5g8tb7p71a0f2384',
  cloudService: 'flask-vm5x',
};

const STORAGE_KEY = 'doso_runtime_config';

function getRuntimeConfig() {
  try {
    const saved = wx.getStorageSync(STORAGE_KEY);
    if (saved && typeof saved === 'object' && saved.version === CONFIG_VERSION) {
      return Object.assign({}, DEFAULT_CONFIG, saved);
    }
  } catch (e) {
    // 忽略本地存储读取异常
  }
  return Object.assign({}, DEFAULT_CONFIG);
}

function saveRuntimeConfig(patch) {
  const next = Object.assign({}, getRuntimeConfig(), patch, { version: CONFIG_VERSION });
  if (next.apiBaseUrl) {
    next.apiBaseUrl = next.apiBaseUrl.replace(/\/+$/, '');
  }
  wx.setStorageSync(STORAGE_KEY, next);
  return next;
}

module.exports = {
  DEFAULT_CONFIG,
  getRuntimeConfig,
  saveRuntimeConfig,
};
