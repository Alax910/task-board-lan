const STATUS_MAP = {
  todo: { label: '未开始', cls: 'badge-todo' },
  doing: { label: '推进中', cls: 'badge-doing' },
  blocked: { label: '有卡点', cls: 'badge-blocked' },
  done: { label: '已完成', cls: 'badge-done' },
};

const PRIORITY_MAP = {
  urgent: { label: '紧急', cls: 'badge-urgent' },
  high: { label: '高优', cls: 'badge-high' },
  normal: { label: '常规', cls: 'badge-normal' },
};

const ROLE_MAP = {
  boss: { label: 'Boss', cls: 'badge-boss' },
  manager: { label: '管理层', cls: 'badge-manager' },
  worker: { label: '员工', cls: 'badge-worker' },
};

const ANNOTATION_MAP = {
  guidance: '指导建议',
  risk: '风险提醒',
  revision: '整改要求',
  praise: '审阅认可',
};

function statusInfo(status) {
  return STATUS_MAP[status] || STATUS_MAP.todo;
}

function priorityInfo(priority) {
  return PRIORITY_MAP[priority] || PRIORITY_MAP.normal;
}

function roleInfo(role) {
  return ROLE_MAP[role] || ROLE_MAP.worker;
}

function annotationLabel(type) {
  return ANNOTATION_MAP[type] || '补充提醒';
}

function formatTime(isoStr) {
  if (!isoStr) return '';
  const d = new Date(isoStr);
  if (isNaN(d.getTime())) return String(isoStr).slice(0, 16);
  const pad = (n) => (n < 10 ? '0' + n : '' + n);
  const now = new Date();
  const sameYear = d.getFullYear() === now.getFullYear();
  const datePart = sameYear
    ? `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
    : `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  return `${datePart} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatDateShort(str) {
  if (!str) return '';
  if (/^\d{4}-\d{2}-\d{2}/.test(str)) {
    return str.slice(0, 10);
  }
  return formatTime(str).slice(0, 10);
}

function hasPerm(user, perm) {
  if (!user) return false;
  return Array.isArray(user.permissions) && user.permissions.indexOf(perm) !== -1;
}

function isImageAttachment(att) {
  if (!att) return false;
  const t = (att.type || '').toLowerCase();
  const n = (att.name || att.url || '').toLowerCase();
  return t.startsWith('image/') || /\.(png|jpe?g|gif|webp|bmp|heic)$/i.test(n);
}

function userMapByEmpNo(users) {
  const map = {};
  (users || []).forEach((u) => {
    map[u.empNo] = u;
  });
  return map;
}

module.exports = {
  STATUS_MAP,
  PRIORITY_MAP,
  ROLE_MAP,
  ANNOTATION_MAP,
  statusInfo,
  priorityInfo,
  roleInfo,
  annotationLabel,
  formatTime,
  formatDateShort,
  hasPerm,
  isImageAttachment,
  userMapByEmpNo,
};
