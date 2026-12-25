import base64
import copy
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import tempfile
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(ROOT, 'public')
UPLOADS_DIR = os.path.join(ROOT, 'uploads')
DATA_FILE = os.path.join(ROOT, 'data.json')
SESSIONS_FILE = os.path.join(ROOT, 'sessions.json')

os.makedirs(UPLOADS_DIR, exist_ok=True)

COMPANY_NAME = 'DOSO Robotics'
SYSTEM_NAME = '事项进展看板'
BOSS_EMP_NO = '001'
DEFAULT_PASSWORD = os.environ.get('DEFAULT_PASSWORD', '123456')
REGISTER_SECRET = os.environ.get('REGISTER_SECRET', 'QPKJyyds')
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB

ROLE_LABELS = {
    'boss': 'Boss',
    'manager': '管理层',
    'worker': '普通员工',
}

ROLE_PERMISSIONS = {
    'boss': ['publish', 'edit_task', 'delete_task', 'annotate', 'manage_users', 'manage_roles', 'update_own', 'comment'],
    'manager': ['publish', 'edit_own_task', 'delete_own_task', 'annotate', 'update_own', 'comment'],
    'worker': ['update_own', 'comment'],
}

PRIORITIES = ('urgent', 'high', 'normal')
ITEM_STATUSES = ('todo', 'doing', 'blocked', 'done')
ITEM_STATUS_LABELS = {
    'todo': '未开始',
    'doing': '推进中',
    'blocked': '有卡点',
    'done': '已完成',
}
LEGACY_STATUS_MAP = {
    'open': 'todo',
    'doing': 'doing',
    'submitted': 'doing',
    'returned': 'doing',
    'approved': 'done',
    'todo': 'todo',
    'blocked': 'blocked',
    'done': 'done',
}
ANNOTATION_TYPES = ('guidance', 'risk', 'revision', 'praise')
ANNOTATION_TYPE_LABELS = {
    'guidance': '指导建议',
    'risk': '风险提醒',
    'revision': '整改要求',
    'praise': '审阅认可',
}
EMP_NO_RE = re.compile(r'^[A-Za-z0-9_-]{2,20}$')

lock = threading.RLock()
listeners = []
revision = 0
operation_results = {}
state = {'users': [], 'tasks': [], 'events': []}
sessions = {}


def now():
    return datetime.now(timezone.utc).isoformat()


def uid(prefix):
    return f'{prefix}_{uuid.uuid4().hex[:10]}'


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 120000).hex()
    return salt, digest


def verify_password(password, salt, expected_hash):
    if not salt or not expected_hash:
        return False
    _, digest = hash_password(password, salt)
    return hmac.compare_digest(digest, expected_hash)


def role_permissions(role):
    return ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS['worker']).copy()


def sanitize_user(user):
    if not user:
        return None
    return {
        'id': user['id'],
        'empNo': user['empNo'],
        'name': user['name'],
        'department': user.get('department', ''),
        'skills': user.get('skills', ''),
        'contact': user.get('contact', ''),
        'role': user['role'],
        'permissions': role_permissions(user['role']),
        'active': user.get('active', True),
        'createdAt': user.get('createdAt', ''),
        'updatedAt': user.get('updatedAt', ''),
    }


def normalize_checklist(raw_items):
    result = []
    if not isinstance(raw_items, list):
        return result
    for item in raw_items:
        if isinstance(item, str):
            text = item.strip()
            if text:
                result.append({'id': uid('cl'), 'text': text, 'done': False, 'doneBy': '', 'doneAt': ''})
        elif isinstance(item, dict):
            text = str(item.get('text', '')).strip()
            if text:
                result.append({
                    'id': str(item.get('id') or uid('cl')),
                    'text': text,
                    'done': bool(item.get('done', False)),
                    'doneBy': str(item.get('doneBy', '')),
                    'doneAt': str(item.get('doneAt', '')),
                })
    return result


def clean_attachments_list(raw):
    if not isinstance(raw, list):
        return []
    return [
        {
            'id': str(a.get('id', '')),
            'name': str(a.get('name', '附件')),
            'type': str(a.get('type', '')),
            'size': int(a.get('size', 0) or 0),
            'url': str(a.get('url', '')),
            'section': str(a.get('section', '')),
        }
        for a in raw
        if isinstance(a, dict) and str(a.get('url', '')).startswith('/uploads/')
    ]


def atomic_write_json(path, payload):
    fd, temp_path = tempfile.mkstemp(prefix='tmp-', suffix='.json', dir=ROOT)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)


def save_state():
    atomic_write_json(DATA_FILE, state)


def save_sessions():
    atomic_write_json(SESSIONS_FILE, sessions)


def event_actor_role(ev):
    role = ev.get('actorRole', '')
    if role in ('boss', 'manager', 'worker'):
        return role
    emp_no = ev.get('empNo', '')
    if emp_no == BOSS_EMP_NO:
        return 'boss'
    u = find_user(emp_no)
    return u.get('role', 'worker') if u else 'worker'


def filter_events_for_user(events, viewer):
    if not viewer:
        return []
    v_role = viewer.get('role', 'worker')
    if v_role == 'boss':
        return copy.deepcopy(events)
    if v_role == 'manager':
        return [copy.deepcopy(e) for e in events if event_actor_role(e) != 'boss']
    return [copy.deepcopy(e) for e in events if event_actor_role(e) == 'worker']


def public_state(viewer=None):
    return {
        'company': COMPANY_NAME,
        'systemName': SYSTEM_NAME,
        'users': [sanitize_user(u) for u in state['users']],
        'tasks': copy.deepcopy(state['tasks']),
        'events': filter_events_for_user(state['events'], viewer),
        'revision': revision,
    }


def cleanup_unused_uploads(removed_task):
    """清理已删除事项独占的本地附件，避免长期运行产生孤立垃圾文件。"""
    if not isinstance(removed_task, dict):
        return
    candidates = set()
    for a in removed_task.get('attachments', []) or []:
        u = str(a.get('url', ''))
        if u.startswith('/uploads/'):
            candidates.add(os.path.basename(u))
    for upd in removed_task.get('updates', []) or []:
        for a in upd.get('attachments', []) or []:
            u = str(a.get('url', ''))
            if u.startswith('/uploads/'):
                candidates.add(os.path.basename(u))
    if not candidates:
        return
    in_use = set()
    for t in state['tasks']:
        for a in t.get('attachments', []) or []:
            u = str(a.get('url', ''))
            if u.startswith('/uploads/'):
                in_use.add(os.path.basename(u))
        for upd in t.get('updates', []) or []:
            for a in upd.get('attachments', []) or []:
                u = str(a.get('url', ''))
                if u.startswith('/uploads/'):
                    in_use.add(os.path.basename(u))
    for fname in candidates - in_use:
        fpath = os.path.join(UPLOADS_DIR, fname)
        try:
            if os.path.isfile(fpath):
                os.unlink(fpath)
        except OSError:
            pass


def broadcast():
    for entry in list(listeners):
        writer, emp_no, tok, wlock = entry
        viewer = find_user(emp_no)
        valid = bool(tok in sessions and viewer and viewer.get('active', True))
        try:
            with wlock:
                if not valid:
                    writer.write(b'event: revoked\ndata: {"reason":"session_revoked"}\n\n')
                    writer.flush()
                    raise ConnectionResetError('session revoked')
                payload = ('data: ' + json.dumps(public_state(viewer), ensure_ascii=False) + '\n\n').encode('utf-8')
                writer.write(payload)
                writer.flush()
        except Exception:
            try:
                listeners.remove(entry)
            except ValueError:
                pass


def changed():
    global revision
    revision += 1
    save_state()
    broadcast()


def add_event(kind, task_item=None, actor=None, detail=''):
    actor_label = f"{actor.get('name', '')} ({actor.get('empNo', '')})" if actor else ''
    state['events'].insert(0, {
        'id': uid('e'),
        'time': now(),
        'type': kind,
        'taskId': task_item.get('id', '') if task_item else '',
        'taskTitle': task_item.get('title', '') if task_item else '',
        'person': actor_label,
        'empNo': actor.get('empNo', '') if actor else '',
        'actorRole': actor.get('role', 'worker') if actor else 'system',
        'detail': detail,
    })
    state['events'] = state['events'][:1000]


def find_user(emp_no):
    target = str(emp_no or '').strip()
    return next((u for u in state['users'] if u['empNo'].lower() == target.lower()), None)


def find_task(task_id):
    return next((t for t in state['tasks'] if t['id'] == task_id), None)


def create_user_record(emp_no, name, role='worker', password=DEFAULT_PASSWORD, department='', skills='', contact=''):
    salt, pwd_hash = hash_password(password)
    ts = now()
    return {
        'id': emp_no,
        'empNo': emp_no,
        'name': name,
        'department': department,
        'skills': skills,
        'contact': contact,
        'role': role,
        'active': True,
        'passwordSalt': salt,
        'passwordHash': pwd_hash,
        'createdAt': ts,
        'updatedAt': ts,
    }


def sort_users():
    role_order = {'boss': 0, 'manager': 1, 'worker': 2}
    state['users'].sort(key=lambda u: (role_order.get(u.get('role'), 2), u.get('empNo', '')))


def sync_done_consistency(task_item, actor_emp_no='', prev_status=''):
    """保持事项状态与待办子项一致：标为已完成时全勾子项并清空卡点；从已完成改回未开始时自动取消勾选。"""
    changed_flag = False
    st = task_item.get('status')
    if st == 'done':
        ts = now()
        for c in task_item.get('checklist', []):
            if not c.get('done'):
                c['done'] = True
                if actor_emp_no:
                    c['doneBy'] = actor_emp_no
                c['doneAt'] = ts
                changed_flag = True
        if task_item.get('remainingNote'):
            task_item['remainingNote'] = ''
            changed_flag = True
    elif prev_status == 'done' and st == 'todo':
        for c in task_item.get('checklist', []):
            if c.get('done'):
                c['done'] = False
                c['doneBy'] = ''
                c['doneAt'] = ''
                changed_flag = True
    return changed_flag


def init_storage():
    global state, sessions
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                state = loaded
        except Exception:
            state = {'users': [], 'tasks': [], 'events': []}

    state.setdefault('users', [])
    state.setdefault('tasks', [])
    state.setdefault('events', [])

    dirty = False
    boss_user = find_user(BOSS_EMP_NO)
    if not boss_user:
        state['users'].append(
            create_user_record(BOSS_EMP_NO, 'Boss 001', role='boss', password=DEFAULT_PASSWORD, department='管理层', skills='项目统筹 / 审阅批注')
        )
        dirty = True
    else:
        if boss_user.get('role') != 'boss':
            boss_user['role'] = 'boss'
            dirty = True
        if not boss_user.get('passwordHash'):
            salt, pwd_hash = hash_password(DEFAULT_PASSWORD)
            boss_user['passwordSalt'] = salt
            boss_user['passwordHash'] = pwd_hash
            dirty = True

    for u in state['users']:
        u.setdefault('id', u.get('empNo', ''))
        u.setdefault('department', '')
        u.setdefault('skills', '')
        u.setdefault('contact', '')
        u.setdefault('active', True)
        if u.get('empNo') == BOSS_EMP_NO:
            u['role'] = 'boss'
        elif u.get('role') == 'boss':
            u['role'] = 'worker'
            dirty = True
        elif u.get('role') not in ('manager', 'worker'):
            u['role'] = 'worker'
            dirty = True

    for t in state['tasks']:
        t.setdefault('project', '通用事项')
        t.setdefault('priority', 'normal')
        t.setdefault('planStartAt', '')
        t.setdefault('deadlineAt', '')
        t.setdefault('checklist', [])
        t.setdefault('attachments', [])
        t.setdefault('annotations', [])
        t.setdefault('assigneeIds', [])
        t.setdefault('claims', [])
        t.setdefault('updates', [])
        t.setdefault('comments', [])
        t.setdefault('progress', 0)
        t.setdefault('currentSummary', '')
        t.setdefault('remainingNote', '')
        raw_st = t.get('status', 'todo')
        mapped = LEGACY_STATUS_MAP.get(raw_st, 'todo')
        if mapped != raw_st:
            t['status'] = mapped
            dirty = True
        if sync_done_consistency(t):
            dirty = True

    sort_users()

    if dirty or not os.path.exists(DATA_FILE):
        save_state()

    if os.path.exists(SESSIONS_FILE):
        try:
            with open(SESSIONS_FILE, encoding='utf-8') as f:
                loaded_sessions = json.load(f)
            if isinstance(loaded_sessions, dict):
                sessions = loaded_sessions
        except Exception:
            sessions = {}


def issue_token(user):
    token = secrets.token_urlsafe(32)
    sessions[token] = {'empNo': user['empNo'], 'createdAt': now()}
    save_sessions()
    return token


def revoke_user_sessions(emp_no):
    removed = False
    for tok in list(sessions.keys()):
        if sessions[tok].get('empNo') == emp_no:
            del sessions[tok]
            removed = True
    if removed:
        save_sessions()


def network_info():
    port = int(os.environ.get('PORT', '8787'))
    result = []
    try:
        command = (
            "Get-NetIPAddress -AddressFamily IPv4 | "
            "Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*'} | "
            "Select-Object InterfaceAlias,IPAddress | ConvertTo-Json -Compress"
        )
        raw = subprocess.check_output(
            ['powershell', '-NoProfile', '-Command', command],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        rows = json.loads(raw) if raw else []
        if isinstance(rows, dict):
            rows = [rows]
        for row in rows:
            ip = row.get('IPAddress', '')
            if ip:
                alias = row.get('InterfaceAlias', '网络连接')
                result.append({
                    'name': alias,
                    'ip': ip,
                    'url': f'http://{ip}:{port}',
                    'selected': alias.lower() in ('wlan', 'wi-fi', 'wifi', '以太网', 'ethernet'),
                })
    except Exception:
        pass
    if not result:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith(('127.', '169.254.')):
                result.append({'name': '当前网络', 'ip': ip, 'url': f'http://{ip}:{port}', 'selected': False})
    if result and not any(x['selected'] for x in result):
        result[0]['selected'] = True
    return result


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PUBLIC_DIR, **kwargs)

    def handle(self):
        try:
            super().handle()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def log_message(self, *_args):
        pass

    def send_json(self, code, data):
        payload = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self):
        length = int(self.headers.get('Content-Length', '0'))
        if length > 32 * 1024 * 1024:
            raise ValueError('请求体过大')
        raw = self.rfile.read(length) if length > 0 else b'{}'
        return json.loads(raw.decode('utf-8') or '{}')

    def get_token(self):
        auth = self.headers.get('Authorization', '')
        if auth.startswith('Bearer '):
            return auth[7:].strip()
        qs = parse_qs(urlparse(self.path).query)
        return (qs.get('token') or [''])[0].strip()

    def current_user(self):
        token = self.get_token()
        if not token:
            return None
        sess = sessions.get(token)
        if not sess:
            return None
        user = find_user(sess.get('empNo'))
        if not user or not user.get('active', True):
            return None
        return user

    def result(self, code, data, operation_id=''):
        if operation_id:
            operation_results[operation_id] = (code, copy.deepcopy(data))
            if len(operation_results) > 1000:
                operation_results.pop(next(iter(operation_results)))
        self.send_json(code, data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == '/api/network':
            self.send_json(200, network_info())
            return

        if path == '/api/auth/me':
            with lock:
                user = self.current_user()
                if not user:
                    return self.send_json(401, {'error': '未登录或登录已失效'})
                return self.send_json(200, {'user': sanitize_user(user)})

        if path == '/api/state':
            with lock:
                user = self.current_user()
                if not user:
                    return self.send_json(401, {'error': '请先使用工号登录'})
                return self.send_json(200, public_state(user))

        if path == '/api/audit':
            with lock:
                user = self.current_user()
                if not user:
                    return self.send_json(401, {'error': '请先使用工号登录'})
                return self.send_json(200, {'events': filter_events_for_user(state['events'], user), 'revision': revision})

        if path == '/api/events':
            with lock:
                user = self.current_user()
                if not user:
                    return self.send_json(401, {'error': '请先使用工号登录'})
                emp_no = user['empNo']
                tok = self.get_token()
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            self.end_headers()
            wlock = threading.Lock()
            entry = (self.wfile, emp_no, tok, wlock)
            with lock:
                listeners.append(entry)
                viewer = find_user(emp_no)
                init_payload = ('data: ' + json.dumps(public_state(viewer), ensure_ascii=False) + '\n\n').encode('utf-8')
            try:
                with wlock:
                    self.wfile.write(init_payload)
                    self.wfile.flush()
                while True:
                    threading.Event().wait(20)
                    with lock:
                        still_alive = (entry in listeners) and (tok in sessions)
                    if not still_alive:
                        break
                    with wlock:
                        self.wfile.write(b': ping\n\n')
                        self.wfile.flush()
            except Exception:
                pass
            finally:
                with lock:
                    if entry in listeners:
                        listeners.remove(entry)
            return

        if path.startswith('/uploads/'):
            filename = os.path.basename(unquote(path[len('/uploads/'):]))
            full_path = os.path.join(UPLOADS_DIR, filename)
            if not filename or not os.path.isfile(full_path):
                return self.send_json(404, {'error': '附件不存在'})
            ctype, _ = mimetypes.guess_type(full_path)
            with open(full_path, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', ctype or 'application/octet-stream')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'private, max-age=3600')
            self.end_headers()
            self.wfile.write(data)
            return

        if path == '/':
            self.path = '/index.html'
        if self.path in ('/index.html', '/'):
            full_html = os.path.join(PUBLIC_DIR, 'index.html')
            with open(full_html, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        operation_id = self.headers.get('X-Operation-Id', '').strip()
        if operation_id and operation_id in operation_results:
            code, data = operation_results[operation_id]
            self.send_json(code, data)
            return

        try:
            payload = self.read_json()
        except Exception as exc:
            self.send_json(400, {'error': f'请求数据格式错误：{exc}'})
            return

        with lock:
            # --- 认证接口 ---
            if path == '/api/auth/login':
                emp_no = str(payload.get('empNo', '')).strip()
                password = str(payload.get('password', ''))
                if not emp_no or not password:
                    return self.send_json(400, {'error': '请输入工号和密码'})
                user = find_user(emp_no)
                if not user or not verify_password(password, user.get('passwordSalt'), user.get('passwordHash')):
                    return self.send_json(401, {'error': '工号或密码错误'})
                if not user.get('active', True):
                    return self.send_json(403, {'error': '该工号已被停用，请联系管理层'})
                token = issue_token(user)
                add_event('login', None, user, '登录系统')
                save_state()
                return self.send_json(200, {'token': token, 'user': sanitize_user(user)})

            if path == '/api/auth/register':
                return self.send_json(403, {'error': '系统不开放自助注册，请由 Boss 统一录入新员工'})

            # --- 需登录接口 ---
            actor = self.current_user()
            if not actor:
                return self.send_json(401, {'error': '登录已失效，请重新登录'})
            actor_perms = role_permissions(actor['role'])

            if path == '/api/auth/logout':
                tok = self.get_token()
                if tok in sessions:
                    del sessions[tok]
                    save_sessions()
                return self.send_json(200, {'ok': True})

            if path == '/api/auth/password':
                old_pwd = str(payload.get('oldPassword', ''))
                new_pwd = str(payload.get('newPassword', ''))
                if not verify_password(old_pwd, actor.get('passwordSalt'), actor.get('passwordHash')):
                    return self.send_json(400, {'error': '原密码不正确'})
                if len(new_pwd) < 4:
                    return self.send_json(400, {'error': '新密码长度至少为 4 位'})
                salt, pwd_hash = hash_password(new_pwd)
                actor['passwordSalt'] = salt
                actor['passwordHash'] = pwd_hash
                actor['updatedAt'] = now()
                add_event('password_changed', None, actor, '修改了个人登录密码')
                changed()
                return self.send_json(200, {'user': sanitize_user(actor)})

            if path == '/api/auth/profile':
                name = str(payload.get('name', '')).strip()
                if not name:
                    return self.send_json(400, {'error': '姓名不能为空'})
                actor['name'] = name
                actor['department'] = str(payload.get('department', '')).strip()
                actor['skills'] = str(payload.get('skills', '')).strip()
                actor['contact'] = str(payload.get('contact', '')).strip()
                actor['updatedAt'] = now()
                add_event('profile_updated', None, actor, f'更新个人资料：{name}')
                changed()
                return self.send_json(200, {'user': sanitize_user(actor)})

            # --- 附件上传 ---
            if path == '/api/uploads':
                orig_name = os.path.basename(str(payload.get('name', 'file')).strip()) or 'file'
                data_url = str(payload.get('data', ''))
                if ',' in data_url:
                    data_url = data_url.split(',', 1)[1]
                try:
                    raw_bytes = base64.b64decode(data_url)
                except Exception:
                    return self.send_json(400, {'error': '附件内容解码失败'})
                if len(raw_bytes) > MAX_UPLOAD_BYTES:
                    return self.send_json(400, {'error': '单个附件不能超过 20 MB'})
                ext = os.path.splitext(orig_name)[1][:12]
                safe_ext = re.sub(r'[^A-Za-z0-9.]', '', ext)
                stored_name = f'{uuid.uuid4().hex}{safe_ext}'
                with open(os.path.join(UPLOADS_DIR, stored_name), 'wb') as f:
                    f.write(raw_bytes)
                return self.send_json(201, {
                    'id': uid('f'),
                    'name': orig_name,
                    'type': str(payload.get('type', '')),
                    'size': len(raw_bytes),
                    'url': f'/uploads/{stored_name}',
                })

            # --- 员工档案管理（仅 Boss 统一录入与管理） ---
            if path == '/api/users':
                if 'manage_users' not in actor_perms:
                    return self.result(403, {'error': '仅 Boss（001）可录入新员工'}, operation_id)
                emp_no = str(payload.get('empNo', '')).strip()
                name = str(payload.get('name', '')).strip()
                department = str(payload.get('department', '')).strip()
                skills = str(payload.get('skills', '')).strip()
                contact = str(payload.get('contact', '')).strip()
                password = str(payload.get('password', '') or DEFAULT_PASSWORD)
                req_role = payload.get('role', 'worker')
                if not EMP_NO_RE.match(emp_no):
                    return self.result(400, {'error': '工号格式不正确（2-20位字母、数字、下划线或短横线）'}, operation_id)
                if find_user(emp_no):
                    return self.result(409, {'error': f'工号 {emp_no} 已存在'}, operation_id)
                if not name:
                    return self.result(400, {'error': '请输入员工姓名'}, operation_id)
                if len(password) < 4:
                    return self.result(400, {'error': '初始密码至少 4 位'}, operation_id)
                if req_role == 'manager' and 'manage_roles' not in actor_perms:
                    return self.result(403, {'error': '仅 Boss（001）可设置管理层角色'}, operation_id)
                role = 'manager' if (req_role == 'manager' and 'manage_roles' in actor_perms) else 'worker'
                user = create_user_record(emp_no, name, role=role, password=password, department=department, skills=skills, contact=contact)
                state['users'].append(user)
                sort_users()
                add_event('user_created', None, actor, f'录入{ROLE_LABELS[role]} {emp_no}（{name}）')
                changed()
                return self.result(201, {'user': sanitize_user(user)}, operation_id)

            if path == '/api/users/batch':
                if 'manage_users' not in actor_perms:
                    return self.result(403, {'error': '仅 Boss（001）可批量录入员工'}, operation_id)
                rows = payload.get('users', [])
                if not isinstance(rows, list) or not rows:
                    return self.result(400, {'error': '请提供至少一条员工记录'}, operation_id)
                created = []
                skipped = []
                for row in rows:
                    emp_no = str(row.get('empNo', '')).strip()
                    name = str(row.get('name', '')).strip()
                    department = str(row.get('department', '')).strip()
                    skills = str(row.get('skills', '')).strip()
                    contact = str(row.get('contact', '')).strip()
                    password = str(row.get('password', '') or DEFAULT_PASSWORD)
                    if not EMP_NO_RE.match(emp_no) or not name or find_user(emp_no) or emp_no == BOSS_EMP_NO:
                        skipped.append(emp_no or name or '无效行')
                        continue
                    user = create_user_record(emp_no, name, role='worker', password=password, department=department, skills=skills, contact=contact)
                    state['users'].append(user)
                    created.append(emp_no)
                if created:
                    sort_users()
                    add_event('user_batch_created', None, actor, f'批量录入 {len(created)} 名员工：{", ".join(created)}')
                    changed()
                return self.result(200, {'created': created, 'skipped': skipped}, operation_id)

            bits = path.split('/')
            if len(bits) == 5 and bits[1:3] == ['api', 'users']:
                if 'manage_users' not in actor_perms:
                    return self.result(403, {'error': '仅 Boss 或管理层可管理员工档案'}, operation_id)
                target = find_user(bits[3])
                action = bits[4]
                if not target:
                    return self.result(404, {'error': '工号不存在'}, operation_id)
                if action == 'role':
                    if 'manage_roles' not in actor_perms:
                        return self.result(403, {'error': '仅 Boss（001）可设置或取消管理层'}, operation_id)
                    if target['empNo'] == BOSS_EMP_NO:
                        return self.result(400, {'error': 'Boss（001）角色不可更改'}, operation_id)
                    new_role = payload.get('role')
                    if new_role not in ('manager', 'worker'):
                        return self.result(400, {'error': '仅支持设置为管理层（manager）或普通员工（worker）'}, operation_id)
                    target['role'] = new_role
                    target['updatedAt'] = now()
                    sort_users()
                    desc = f'将 {target["empNo"]}（{target["name"]}）设为管理层' if new_role == 'manager' else f'取消 {target["empNo"]}（{target["name"]}）的管理层权限，恢复为普通员工'
                    add_event('role_changed', None, actor, desc)
                    changed()
                    return self.result(200, {'user': sanitize_user(target)}, operation_id)
                if action == 'update':
                    if actor['role'] != 'boss' and target['role'] != 'worker':
                        return self.result(403, {'error': '管理层仅可编辑普通员工档案'}, operation_id)
                    name = str(payload.get('name', target['name'])).strip()
                    active = payload.get('active', target.get('active', True))
                    if not name:
                        return self.result(400, {'error': '姓名不能为空'}, operation_id)
                    if target['empNo'] == BOSS_EMP_NO and not bool(active):
                        return self.result(400, {'error': '唯一 Boss（001）不可停用'}, operation_id)
                    target['name'] = name
                    target['department'] = str(payload.get('department', target.get('department', ''))).strip()
                    target['skills'] = str(payload.get('skills', target.get('skills', ''))).strip()
                    target['contact'] = str(payload.get('contact', target.get('contact', ''))).strip()
                    target['active'] = bool(active)
                    if 'role' in payload and 'manage_roles' in actor_perms and target['empNo'] != BOSS_EMP_NO and payload['role'] in ('manager', 'worker'):
                        target['role'] = payload['role']
                    target['updatedAt'] = now()
                    if not target['active']:
                        revoke_user_sessions(target['empNo'])
                    sort_users()
                    add_event('user_updated', None, actor, f'更新员工 {target["empNo"]}（{name}）档案')
                    changed()
                    return self.result(200, {'user': sanitize_user(target)}, operation_id)
                if action == 'reset-password':
                    if actor['role'] != 'boss' and target['role'] != 'worker':
                        return self.result(403, {'error': '管理层仅可重置普通员工密码'}, operation_id)
                    new_pwd = str(payload.get('password', '') or DEFAULT_PASSWORD)
                    if len(new_pwd) < 4:
                        return self.result(400, {'error': '重置密码至少 4 位'}, operation_id)
                    salt, pwd_hash = hash_password(new_pwd)
                    target['passwordSalt'] = salt
                    target['passwordHash'] = pwd_hash
                    target['updatedAt'] = now()
                    revoke_user_sessions(target['empNo'])
                    add_event('password_reset', None, actor, f'重置了工号 {target["empNo"]}（{target["name"]}）的登录密码')
                    changed()
                    return self.result(200, {'ok': True, 'empNo': target['empNo']}, operation_id)
                if action == 'delete':
                    if target['empNo'] == BOSS_EMP_NO:
                        return self.result(400, {'error': '唯一 Boss（001）不可注销'}, operation_id)
                    if actor['role'] != 'boss' and target['role'] != 'worker':
                        return self.result(403, {'error': '管理层仅可注销普通员工账户'}, operation_id)
                    emp_no_del = target['empNo']
                    emp_name_del = target['name']
                    state['users'] = [u for u in state['users'] if u['empNo'] != emp_no_del]
                    revoke_user_sessions(emp_no_del)
                    for t in state['tasks']:
                        if emp_no_del in t.get('assigneeIds', []):
                            t['assigneeIds'] = [eid for eid in t['assigneeIds'] if eid != emp_no_del]
                        if t.get('claims'):
                            t['claims'] = [c for c in t.get('claims', []) if c.get('empNo') != emp_no_del]
                    add_event('user_deleted', None, actor, f'注销了员工账户 {emp_no_del}（{emp_name_del}）')
                    changed()
                    return self.result(200, {'ok': True, 'empNo': emp_no_del}, operation_id)

            # --- 新增事项（Boss 与管理层） ---
            if path == '/api/tasks':
                if 'publish' not in actor_perms:
                    return self.result(403, {'error': '仅 Boss 或管理层可新增事项'}, operation_id)
                title = str(payload.get('title', '')).strip()
                if not title:
                    return self.result(400, {'error': '请输入事项名称'}, operation_id)
                project = str(payload.get('project', '')).strip() or '通用事项'
                priority = payload.get('priority', 'normal')
                if priority not in PRIORITIES:
                    priority = 'normal'
                item_status = LEGACY_STATUS_MAP.get(str(payload.get('status', 'todo')), 'todo')
                if item_status not in ITEM_STATUSES:
                    item_status = 'todo'
                plan_start_at = str(payload.get('planStartAt', '')).strip()
                deadline_at = str(payload.get('deadlineAt', '')).strip()
                checklist = normalize_checklist(payload.get('checklist', []))
                task_attachments = clean_attachments_list(payload.get('attachments', []))
                current_summary = str(payload.get('currentSummary', '')).strip()
                remaining_note = str(payload.get('remainingNote', '')).strip()
                raw_assignees = payload.get('assigneeIds', [])
                assignee_ids = []
                if isinstance(raw_assignees, list):
                    for eid in raw_assignees:
                        s = str(eid).strip()
                        if s and find_user(s) and s not in assignee_ids:
                            assignee_ids.append(s)

                task_item = {
                    'id': uid('t'),
                    'title': title,
                    'project': project,
                    'content': str(payload.get('content', '')).strip(),
                    'currentSummary': current_summary,
                    'remainingNote': remaining_note,
                    'checklist': checklist,
                    'attachments': task_attachments,
                    'priority': priority,
                    'planStartAt': plan_start_at,
                    'deadlineAt': deadline_at,
                    'publisherId': actor['empNo'],
                    'assigneeIds': assignee_ids,
                    'claims': [],
                    'updates': [],
                    'annotations': [],
                    'comments': [],
                    'status': item_status,
                    'createdAt': now(),
                    'updatedAt': now(),
                }
                sync_done_consistency(task_item, actor['empNo'])
                state['tasks'].insert(0, task_item)
                add_event('created', task_item, actor, f'新增事项【{project}】（{ITEM_STATUS_LABELS.get(item_status, "")}，{len(checklist)} 项待办）')
                changed()
                return self.result(201, task_item, operation_id)

            # --- 事项操作 ---
            if len(bits) == 5 and bits[1:3] == ['api', 'tasks']:
                task_item = find_task(bits[3])
                action = bits[4]
                if not task_item:
                    return self.result(404, {'error': '事项不存在'}, operation_id)

                if action == 'edit':
                    can_edit = ('edit_task' in actor_perms) or ('edit_own_task' in actor_perms and task_item.get('publisherId') == actor['empNo'])
                    if not can_edit:
                        return self.result(403, {'error': '仅 Boss 或该事项创建者可编辑'}, operation_id)
                    title = str(payload.get('title', task_item['title'])).strip()
                    if not title:
                        return self.result(400, {'error': '事项名称不能为空'}, operation_id)
                    task_item['title'] = title
                    task_item['project'] = str(payload.get('project', task_item.get('project', '通用事项'))).strip() or '通用事项'
                    task_item['content'] = str(payload.get('content', task_item.get('content', ''))).strip()
                    if 'currentSummary' in payload:
                        task_item['currentSummary'] = str(payload.get('currentSummary', '')).strip()
                    if 'remainingNote' in payload:
                        task_item['remainingNote'] = str(payload.get('remainingNote', '')).strip()
                    if 'checklist' in payload:
                        task_item['checklist'] = normalize_checklist(payload.get('checklist', []))
                    if 'attachments' in payload:
                        task_item['attachments'] = clean_attachments_list(payload.get('attachments', []))
                    if 'assigneeIds' in payload and isinstance(payload['assigneeIds'], list):
                        clean_ids = []
                        for eid in payload['assigneeIds']:
                            s = str(eid).strip()
                            if s and find_user(s) and s not in clean_ids:
                                clean_ids.append(s)
                        task_item['assigneeIds'] = clean_ids
                    priority = payload.get('priority', task_item.get('priority', 'normal'))
                    if priority in PRIORITIES:
                        task_item['priority'] = priority
                    prev_status = task_item.get('status', '')
                    if 'status' in payload:
                        st = LEGACY_STATUS_MAP.get(str(payload.get('status', '')), '')
                        if st in ITEM_STATUSES:
                            task_item['status'] = st
                    if 'planStartAt' in payload:
                        task_item['planStartAt'] = str(payload.get('planStartAt', '')).strip()
                    if 'deadlineAt' in payload:
                        task_item['deadlineAt'] = str(payload.get('deadlineAt', '')).strip()
                    sync_done_consistency(task_item, actor['empNo'], prev_status)
                    task_item['updatedAt'] = now()
                    add_event('edited', task_item, actor, f'更新了事项信息（当前状态：{ITEM_STATUS_LABELS.get(task_item["status"], "")}）')
                    changed()
                    return self.result(200, task_item, operation_id)

                if action == 'delete':
                    can_del = ('delete_task' in actor_perms) or ('delete_own_task' in actor_perms and task_item.get('publisherId') == actor['empNo'])
                    if not can_del:
                        return self.result(403, {'error': '仅 Boss 或该事项创建者可删除'}, operation_id)
                    state['tasks'] = [t for t in state['tasks'] if t['id'] != task_item['id']]
                    cleanup_unused_uploads(task_item)
                    add_event('deleted', task_item, actor, f'删除了事项「{task_item["title"]}」')
                    changed()
                    return self.result(200, {'ok': True, 'id': task_item['id']}, operation_id)

                if action == 'checklist':
                    item_id = str(payload.get('itemId', ''))
                    done = bool(payload.get('done', False))
                    target_item = next((c for c in task_item.get('checklist', []) if c['id'] == item_id), None)
                    if not target_item:
                        return self.result(404, {'error': '子项不存在'}, operation_id)
                    target_item['done'] = done
                    target_item['doneBy'] = actor['empNo'] if done else ''
                    target_item['doneAt'] = now() if done else ''
                    if actor['empNo'] not in task_item['assigneeIds']:
                        task_item['assigneeIds'].append(actor['empNo'])
                    cl = task_item.get('checklist', [])
                    if cl:
                        done_cnt = sum(1 for c in cl if c.get('done'))
                        if done_cnt == len(cl):
                            task_item['status'] = 'done'
                            task_item['remainingNote'] = ''
                        elif done_cnt > 0 and task_item['status'] in ('todo', 'done'):
                            task_item['status'] = 'doing'
                        elif done_cnt == 0 and task_item['status'] == 'done':
                            task_item['status'] = 'todo'
                    task_item['updatedAt'] = now()
                    verb = '完成子项' if done else '标为未完成'
                    st_label = ITEM_STATUS_LABELS.get(task_item['status'], '')
                    add_event('checklist', task_item, actor, f'{verb}：{target_item["text"]}（状态：{st_label}）')
                    changed()
                    return self.result(200, task_item, operation_id)

                if action == 'checklist-add':
                    text = str(payload.get('text', '')).strip()
                    if not text:
                        return self.result(400, {'error': '请输入待办子项内容'}, operation_id)
                    new_item = {'id': uid('cl'), 'text': text, 'done': False, 'doneBy': '', 'doneAt': ''}
                    task_item.setdefault('checklist', []).append(new_item)
                    if task_item['status'] == 'done':
                        task_item['status'] = 'doing'
                    task_item['updatedAt'] = now()
                    add_event('checklist', task_item, actor, f'补充未完成项：{text}')
                    changed()
                    return self.result(201, task_item, operation_id)

                if action == 'checklist-delete':
                    item_id = str(payload.get('itemId', ''))
                    cl = task_item.get('checklist', [])
                    before = len(cl)
                    task_item['checklist'] = [c for c in cl if c['id'] != item_id]
                    if len(task_item['checklist']) == before:
                        return self.result(404, {'error': '子项不存在'}, operation_id)
                    if task_item['checklist'] and all(c.get('done') for c in task_item['checklist']):
                        task_item['status'] = 'done'
                        task_item['remainingNote'] = ''
                    task_item['updatedAt'] = now()
                    add_event('checklist', task_item, actor, '移除了 1 条待办子项')
                    changed()
                    return self.result(200, task_item, operation_id)

                if action == 'update':
                    text = str(payload.get('text', '')).strip()
                    remaining_note = payload.get('remainingNote', None)
                    clean_attachments = clean_attachments_list(payload.get('attachments', []))
                    req_status = LEGACY_STATUS_MAP.get(str(payload.get('status', '')).strip(), '')
                    if not text and not clean_attachments and remaining_note is None and req_status not in ITEM_STATUSES:
                        return self.result(400, {'error': '请选择状态、填写进展或上传成果文件'}, operation_id)
                    prev_status = task_item.get('status', '')
                    final_status = req_status if req_status in ITEM_STATUSES else LEGACY_STATUS_MAP.get(prev_status, 'doing')
                    task_item['status'] = final_status
                    if text:
                        task_item['currentSummary'] = text
                    if final_status == 'done':
                        sync_done_consistency(task_item, actor['empNo'], prev_status)
                        rec_remaining = ''
                    else:
                        sync_done_consistency(task_item, actor['empNo'], prev_status)
                        if remaining_note is not None:
                            task_item['remainingNote'] = str(remaining_note).strip()
                        rec_remaining = str(remaining_note).strip() if remaining_note is not None else ''
                    update_rec = {
                        'id': uid('u'),
                        'empNo': actor['empNo'],
                        'status': final_status,
                        'text': text,
                        'remainingNote': rec_remaining,
                        'attachments': clean_attachments,
                        'time': now(),
                    }
                    if actor['empNo'] not in task_item['assigneeIds']:
                        task_item['assigneeIds'].append(actor['empNo'])
                    task_item['updates'].append(update_rec)
                    task_item['updatedAt'] = now()
                    st_label = ITEM_STATUS_LABELS.get(final_status, '')
                    summary_msg = f'状态更新为「{st_label}」' + (f'：{text}' if text else '')
                    add_event('update', task_item, actor, summary_msg)
                    changed()
                    return self.result(200, task_item, operation_id)

                if action == 'annotate':
                    if 'annotate' not in actor_perms:
                        return self.result(403, {'error': '仅 Boss 或管理层可发表审阅批注'}, operation_id)
                    text = str(payload.get('text', '')).strip()
                    if not text:
                        return self.result(400, {'error': '批注内容不能为空'}, operation_id)
                    if len(text) > 2000:
                        return self.result(400, {'error': '批注最多 2000 字'}, operation_id)
                    ann_type = payload.get('type', 'guidance')
                    if ann_type not in ANNOTATION_TYPES:
                        ann_type = 'guidance'
                    ann = {
                        'id': uid('an'),
                        'empNo': actor['empNo'],
                        'type': ann_type,
                        'text': text,
                        'time': now(),
                    }
                    task_item.setdefault('annotations', []).insert(0, ann)
                    task_item['updatedAt'] = now()
                    add_event('annotated', task_item, actor, f'管理层批注【{ANNOTATION_TYPE_LABELS[ann_type]}】：{text}')
                    changed()
                    return self.result(201, task_item, operation_id)

                if action == 'comment':
                    text = str(payload.get('text', '')).strip()
                    if not text:
                        return self.result(400, {'error': '评论内容不能为空'}, operation_id)
                    if len(text) > 2000:
                        return self.result(400, {'error': '评论最多 2000 字'}, operation_id)
                    comment = {'id': uid('c'), 'empNo': actor['empNo'], 'text': text, 'time': now()}
                    task_item.setdefault('comments', []).append(comment)
                    task_item['updatedAt'] = now()
                    add_event('comment', task_item, actor, f'评论：{text}')
                    changed()
                    return self.result(201, comment, operation_id)

            # --- 动态审计删除 ---
            if path == '/api/audit/clear':
                if actor['role'] != 'boss':
                    return self.result(403, {'error': '仅 Boss（001）可清空全部动态审计'}, operation_id)
                removed = len(state['events'])
                state['events'] = []
                changed()
                return self.result(200, {'ok': True, 'removed': removed}, operation_id)

            if len(bits) == 5 and bits[1:3] == ['api', 'audit'] and bits[4] == 'delete':
                if actor['role'] not in ('boss', 'manager'):
                    return self.result(403, {'error': '仅 Boss 或管理层可删除动态审计记录'}, operation_id)
                ev_id = bits[3]
                target_ev = next((e for e in state['events'] if e.get('id') == ev_id), None)
                if not target_ev:
                    return self.result(404, {'error': '动态记录不存在'}, operation_id)
                if actor['role'] == 'manager' and event_actor_role(target_ev) == 'boss':
                    return self.result(403, {'error': '管理层不可删除 Boss 的动态审计记录'}, operation_id)
                state['events'] = [e for e in state['events'] if e.get('id') != ev_id]
                changed()
                return self.result(200, {'ok': True, 'id': ev_id}, operation_id)

        self.send_json(404, {'error': '接口不存在'})


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        import sys
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def main():
    init_storage()
    port = int(os.environ.get('PORT', '8787'))
    server = QuietThreadingHTTPServer(('0.0.0.0', port), Handler)
    print(f'{COMPANY_NAME} {SYSTEM_NAME} started http://localhost:{port}', flush=True)
    for info in network_info():
        print(f'LAN access {info["url"]} ({info["name"]})', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
