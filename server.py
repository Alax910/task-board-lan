import copy, json, os, socket, subprocess, tempfile, threading, uuid
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data.json')
state = {'people': [], 'tasks': [], 'events': []}
lock = threading.RLock()
listeners = []
revision = 0
operation_results = {}
ROLE_LABELS = {'worker': '负责人', 'publisher': '发布人', 'reviewer': '审核人', 'boss': '老板'}
ROLE_PERMISSIONS = {
    'worker': ['claim', 'comment', 'update_own'],
    'publisher': ['publish', 'claim', 'comment', 'update_own', 'review'],
    'reviewer': ['claim', 'comment', 'update_own', 'review'],
    'boss': ['claim', 'comment', 'update_own', 'review'],
}

if os.path.exists(DATA):
    try:
        with open(DATA, encoding='utf-8') as f:
            state = json.load(f)
    except Exception:
        pass
state.setdefault('people', [])
state.setdefault('tasks', [])
state.setdefault('events', [])
for member in state['people']:
    member.setdefault('role', 'worker')
    member.setdefault('permissions', ROLE_PERMISSIONS.get(member['role'], ROLE_PERMISSIONS['worker']).copy())
for task_item in state['tasks']:
    task_item.setdefault('assigneeIds', [])
    task_item.setdefault('claims', [])
    task_item.setdefault('updates', [])
    task_item.setdefault('comments', [])
    task_item.setdefault('progress', 0)
    task_item.setdefault('status', 'open')


def uid(prefix):
    return prefix + '_' + uuid.uuid4().hex[:10]


def now():
    return datetime.now(timezone.utc).isoformat()


def public_state():
    result = copy.deepcopy(state)
    result['revision'] = revision
    return result


def save():
    fd, temp_path = tempfile.mkstemp(prefix='data-', suffix='.json', dir=ROOT)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, DATA)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)


def changed():
    global revision
    revision += 1
    save()
    broadcast()


def broadcast():
    payload = ('data: ' + json.dumps(public_state(), ensure_ascii=False) + '\n\n').encode()
    for writer in list(listeners):
        try:
            writer.write(payload)
            writer.flush()
        except Exception:
            try:
                listeners.remove(writer)
            except ValueError:
                pass


def event(kind, task_item=None, person_item=None, detail=''):
    state['events'].insert(0, {
        'id': uid('e'), 'time': now(), 'type': kind,
        'taskId': task_item.get('id', '') if task_item else '',
        'person': person_item.get('name', '') if person_item else '',
        'detail': detail,
    })
    state['events'] = state['events'][:1000]


def person(person_id):
    return next((item for item in state['people'] if item['id'] == person_id), None)


def task(task_id):
    return next((item for item in state['tasks'] if item['id'] == task_id), None)


def role_permissions(role):
    return ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS['worker']).copy()


def network_info():
    result = []
    try:
        command = "Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*'} | Select-Object InterfaceAlias,IPAddress | ConvertTo-Json -Compress"
        raw = subprocess.check_output(['powershell', '-NoProfile', '-Command', command], text=True, stderr=subprocess.DEVNULL).strip()
        rows = json.loads(raw) if raw else []
        if isinstance(rows, dict):
            rows = [rows]
        for row in rows:
            ip = row.get('IPAddress', '')
            if ip:
                alias = row.get('InterfaceAlias', '网络连接')
                result.append({'name': alias, 'ip': ip, 'url': f'http://{ip}:8787', 'selected': alias.lower() in ('wlan', 'wi-fi', 'wifi')})
    except Exception:
        pass
    if not result:
        result = [{'name': '当前网络', 'ip': ip, 'url': f'http://{ip}:8787', 'selected': False} for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith(('127.', '169.254.'))]
    return result


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=os.path.join(ROOT, 'public'), **kwargs)

    def log_message(self, *_args):
        pass

    def send_json(self, code, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self):
        length = int(self.headers.get('Content-Length', '0'))
        return json.loads(self.rfile.read(length) or b'{}')

    def result(self, code, data, operation_id=''):
        if operation_id:
            operation_results[operation_id] = (code, copy.deepcopy(data))
            if len(operation_results) > 1000:
                operation_results.pop(next(iter(operation_results)))
        self.send_json(code, data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/api/state':
            with lock:
                self.send_json(200, public_state())
            return
        if path == '/api/audit':
            with lock:
                self.send_json(200, {'events': copy.deepcopy(state['events']), 'revision': revision})
            return
        if path == '/api/network':
            self.send_json(200, network_info())
            return
        if path == '/api/events':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            self.end_headers()
            with lock:
                listeners.append(self.wfile)
                self.wfile.write(('data: ' + json.dumps(public_state(), ensure_ascii=False) + '\n\n').encode())
                self.wfile.flush()
            try:
                while True:
                    threading.Event().wait(20)
                    self.wfile.write(b': ping\n\n')
                    self.wfile.flush()
            except Exception:
                with lock:
                    if self.wfile in listeners:
                        listeners.remove(self.wfile)
            return
        if path == '/':
            self.path = '/index.html'
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        operation_id = self.headers.get('X-Operation-Id', '') or self.headers.get('X-Client-Operation', '')
        if operation_id and operation_id in operation_results:
            code, data = operation_results[operation_id]
            self.send_json(code, data)
            return
        try:
            payload = self.read_json()
        except Exception:
            self.send_json(400, {'error': '请求数据格式错误'})
            return
        with lock:
            if path == '/api/people':
                name = str(payload.get('name', '')).strip()
                if not name:
                    return self.result(400, {'error': '请输入名字'}, operation_id)
                role = payload.get('role', 'worker')
                if role not in ROLE_LABELS:
                    role = 'worker'
                member = {'id': uid('p'), 'name': name, 'role': role, 'permissions': role_permissions(role), 'createdAt': now()}
                state['people'].append(member)
                event('join', None, member, '进入任务榜')
                changed()
                return self.result(201, member, operation_id)

            bits = path.split('/')
            if len(bits) == 5 and bits[1:3] == ['api', 'people'] and bits[4] == 'role':
                target = person(bits[3])
                actor = person(payload.get('actorId'))
                role = payload.get('role')
                if not actor:
                    return self.result(400, {'error': '请先登记名字'}, operation_id)
                if not target:
                    return self.result(404, {'error': '成员不存在'}, operation_id)
                if role not in ROLE_LABELS:
                    return self.result(400, {'error': '无效角色'}, operation_id)
                old_role = target.get('role', 'worker')
                target['role'] = role
                target['permissions'] = role_permissions(role)
                target['updatedAt'] = now()
                event('role_changed', None, actor, f'{actor["name"]} 将 {target["name"]} 的角色从 {ROLE_LABELS.get(old_role, old_role)} 调整为 {ROLE_LABELS[role]}')
                changed()
                return self.result(200, target, operation_id)

            if path == '/api/tasks':
                title = str(payload.get('title', '')).strip()
                publisher = person(payload.get('publisherId'))
                if not publisher:
                    return self.result(403, {'error': '请先登记名字'}, operation_id)
                if 'publish' not in publisher.get('permissions', []):
                    return self.result(403, {'error': '当前角色没有发布任务权限'}, operation_id)
                if not title:
                    return self.result(400, {'error': '请输入任务标题'}, operation_id)
                try:
                    duration_minutes = max(0, int(payload.get('durationMinutes', 0) or 0))
                except (TypeError, ValueError):
                    duration_minutes = 0
                deadline_mode = payload.get('deadlineMode', 'none') if payload.get('deadlineMode') in ('none', 'at', 'duration') else 'none'
                deadline_at = str(payload.get('deadlineAt', '')).strip()
                if deadline_mode == 'duration' and duration_minutes > 0:
                    deadline_at = (datetime.now(timezone.utc) + timedelta(minutes=duration_minutes)).isoformat()
                task_item = {
                    'id': uid('t'), 'title': title, 'content': str(payload.get('content', '')).strip(),
                    'deadline': str(payload.get('deadline', '')).strip(),
                    'deadlineMode': deadline_mode,
                    'deadlineAt': deadline_at,
                    'durationMinutes': duration_minutes,
                    'publisherId': publisher['id'],
                    'assigneeIds': [], 'claims': [], 'updates': [], 'comments': [], 'progress': 0,
                    'status': 'open', 'createdAt': now(), 'updatedAt': now(),
                }
                state['tasks'].insert(0, task_item)
                event('created', task_item, publisher, '发布任务')
                changed()
                return self.result(201, task_item, operation_id)

            if len(bits) >= 5 and bits[1:3] == ['api', 'tasks']:
                task_item = task(bits[3])
                actor = person(payload.get('personId'))
                action = bits[4]
                if not task_item:
                    return self.result(404, {'error': '任务不存在'}, operation_id)
                if not actor:
                    return self.result(400, {'error': '请先登记名字'}, operation_id)
                if action == 'claim':
                    if task_item['status'] not in ('open', 'returned'):
                        return self.result(400, {'error': '当前任务不能认领'}, operation_id)
                    if actor['id'] in task_item['assigneeIds']:
                        return self.result(400, {'error': '你已经认领过了'}, operation_id)
                    task_item['claims'].append({'personId': actor['id'], 'claimedAt': now()})
                    task_item['assigneeIds'].append(actor['id'])
                    task_item['status'] = 'doing'
                    task_item['updatedAt'] = now()
                    event('claimed', task_item, actor, actor['name'] + ' 认领任务')
                elif action == 'update':
                    if actor['id'] not in task_item['assigneeIds']:
                        return self.result(403, {'error': '只有认领人可以反馈'}, operation_id)
                    try:
                        percent = max(0, min(100, int(payload.get('percent', 0))))
                    except (TypeError, ValueError):
                        percent = 0
                    update = {'id': uid('u'), 'personId': actor['id'], 'percent': percent, 'text': str(payload.get('text', '')).strip(), 'attachments': payload.get('attachments', []), 'time': now()}
                    task_item['progress'] = percent
                    task_item['updates'].append(update)
                    task_item['status'] = 'submitted' if percent >= 100 else 'doing'
                    task_item['updatedAt'] = now()
                    event('update', task_item, actor, f'{percent}% {update["text"]}')
                elif action == 'review':
                    if 'review' not in actor.get('permissions', []):
                        return self.result(403, {'error': '当前角色没有审核权限'}, operation_id)
                    if task_item['status'] != 'submitted':
                        return self.result(400, {'error': '当前任务不在待审核状态'}, operation_id)
                    approved = bool(payload.get('approved'))
                    task_item['status'] = 'approved' if approved else 'returned'
                    task_item['review'] = {'approved': approved, 'personId': actor['id'], 'time': now(), 'reason': str(payload.get('reason', '')).strip()}
                    task_item['updatedAt'] = now()
                    event('approved' if approved else 'returned', task_item, actor, '审核通过' if approved else task_item['review']['reason'])
                elif action == 'comment':
                    text = str(payload.get('text', '')).strip()
                    if not text:
                        return self.result(400, {'error': '评论不能为空'}, operation_id)
                    if len(text) > 2000:
                        return self.result(400, {'error': '评论最多 2000 字'}, operation_id)
                    comment = {'id': uid('c'), 'personId': actor['id'], 'text': text, 'time': now()}
                    task_item.setdefault('comments', []).append(comment)
                    task_item['updatedAt'] = now()
                    event('comment', task_item, actor, '发表评论：' + text)
                    changed()
                    return self.result(201, comment, operation_id)
                else:
                    return self.result(404, {'error': '未知操作'}, operation_id)
                changed()
                return self.result(200, task_item, operation_id)

        self.send_json(404, {'error': '接口不存在'})


def main():
    port = int(os.environ.get('PORT', '8787'))
    server = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    print('Task Board started http://localhost:' + str(port), flush=True)
    for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
        if not ip.startswith('127.'):
            print('LAN access http://' + ip + ':' + str(port), flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
