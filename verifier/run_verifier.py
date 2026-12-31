# -*- coding: utf-8 -*-
"""Verifier for the KnowTree knowledge folder task.

Usage: python3 run_verifier.py <workspace-dir>
Exit code 0 when every case passes.
"""
import json, os, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from browser import Chrome, free_port  # noqa: E402

REJECT_WORDS = ('不能', '循环', '下级', '禁止', 'descendant', 'cycle', 'loop', 'cannot')


class CheckError(Exception):
    pass


class App:
    def __init__(self, src_dir, workdir):
        self.src = src_dir
        self.workdir = workdir
        self.data = os.path.join(workdir, 'data')
        os.makedirs(self.data, exist_ok=True)
        self.port = None
        self.base = ''
        self.proc = None
        self.log = None

    def build(self):
        r = subprocess.run(['dotnet', 'build', 'KnowTree.sln', '-c', 'Release'],
                           cwd=self.src, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        if r.returncode != 0:
            raise RuntimeError('build failed:\n' + r.stdout.decode('utf-8', 'replace')[-3000:])

    def start(self, fresh=False):
        self.stop()
        if fresh:
            for name in os.listdir(self.data):
                p = os.path.join(self.data, name)
                if os.path.isfile(p):
                    os.remove(p)
        self.port = free_port()
        self.base = 'http://127.0.0.1:%d' % self.port
        web = os.path.join(self.src, 'src', 'KnowTree.Web')
        dll = os.path.join(web, 'bin', 'Release', 'net9.0', 'KnowTree.Web.dll')
        env = dict(os.environ)
        env['KNOWTREE_DATA'] = self.data
        env['ASPNETCORE_URLS'] = self.base
        env['ASPNETCORE_ENVIRONMENT'] = 'Development'
        self.log_path = os.path.join(self.workdir, 'app.log')
        self.log = open(self.log_path, 'w')
        self.proc = subprocess.Popen(['dotnet', dll], cwd=web, env=env,
                                     stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.time() + 40
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError('server exited during startup')
            code, _ = self.raw('GET', '/api/health', timeout=2)
            if code == 200:
                return
            time.sleep(0.4)
        raise RuntimeError('server did not become healthy')

    def stop(self):
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=8)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        if self.log:
            try:
                self.log.close()
            except Exception:
                pass
            self.log = None

    # ---- HTTP helpers (proxy-free, local only) ----

    def raw(self, method, path, body=None, timeout=8):
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with op.open(req, timeout=timeout) as r:
                return r.status, r.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            try:
                return e.code, e.read().decode('utf-8')
            except Exception:
                return e.code, ''
        except Exception:
            return 0, ''

    def get(self, path, timeout=8):
        return self.raw('GET', path, timeout=timeout)

    def post_json(self, path, body=None, timeout=10):
        code, text = self.raw('POST', path, body=body, timeout=timeout)
        return code, _try_json(text)

    def put_json(self, path, body=None, timeout=10):
        code, text = self.raw('PUT', path, body=body, timeout=timeout)
        return code, _try_json(text)

    def get_json(self, path, timeout=8):
        code, text = self.get(path, timeout=timeout)
        return code, _try_json(text)


def _try_json(text):
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def has_reject_message(value):
    if value is None:
        return False
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    low = text.lower()
    for w in REJECT_WORDS:
        if w in text or w in low:
            return True
    return False


def wait_for(fn, timeout=10.0, interval=0.3):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(interval)
    return None


# ---------- data helpers ----------

def load_file_json(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def file_folders(app):
    return load_file_json(os.path.join(app.data, 'folders.json'))


def file_documents(app):
    return load_file_json(os.path.join(app.data, 'documents.json'))


def file_permissions(app):
    return load_file_json(os.path.join(app.data, 'permissions.json'))


def list_folders(app):
    code, data = app.get_json('/api/folders', timeout=10)
    if code == 0:
        raise CheckError('GET /api/folders did not answer')
    if code != 200:
        raise CheckError('GET /api/folders returned %s' % code)
    if isinstance(data, dict):
        fl = data.get('folders')
    elif isinstance(data, list):
        fl = data
    else:
        fl = None
    if not isinstance(fl, list):
        raise CheckError('GET /api/folders has no folders array')
    out = {}
    for f in fl:
        if not isinstance(f, dict) or 'id' not in f:
            raise CheckError('GET /api/folders returned a bad folder entry')
        out[f['id']] = f
    return out


def get_perm(app, fid):
    code, data = app.get_json('/api/folders/%s/permissions' % fid, timeout=8)
    if code != 200 or not isinstance(data, dict):
        raise CheckError('GET permissions of %s returned %s' % (fid, code))
    return norm_perm(data)


def norm_perm(p):
    if not isinstance(p, dict):
        return None

    def norm_rule(rule):
        if not isinstance(rule, dict):
            return None
        return (rule.get('visibility'), tuple(sorted(rule.get('roles') or [])))

    return {
        'effective': norm_rule(p.get('effective')),
        'explicit': None if p.get('explicit') is None else norm_rule(p.get('explicit')),
        'sourceFolderId': p.get('sourceFolderId'),
        'source': p.get('source'),
    }


def build_children(parent_map):
    children = {}
    for fid in parent_map:
        children.setdefault(fid, [])
    for fid, parent in parent_map.items():
        if parent is not None:
            children.setdefault(parent, []).append(fid)
    return children


def expected_views(folders_list, documents, perms):
    """Derive depth, path, subtree doc count and permission source from the raw data."""
    parent = {f['id']: f.get('parentId') for f in folders_list}
    name = {f['id']: f.get('name') or '' for f in folders_list}
    children = build_children(parent)

    depth = {}
    path = {}
    for fid in parent:
        chain = []
        seen = set()
        cur = fid
        while cur is not None:
            if cur in seen:
                raise CheckError('folder tree contains a loop at %s' % cur)
            seen.add(cur)
            chain.append(cur)
            if cur not in parent:
                raise CheckError('folder %s has a missing parent %s' % (fid, cur))
            cur = parent.get(cur)
        depth[fid] = len(chain)
        path[fid] = ' / '.join(name[c] for c in reversed(chain))

    direct = {}
    for d in documents:
        fid = d.get('folderId')
        direct[fid] = direct.get(fid, 0) + 1

    counts = {}
    sys.setrecursionlimit(10000)

    def count(fid, stack):
        if fid in counts:
            return counts[fid]
        if fid in stack:
            raise CheckError('folder tree contains a loop at %s' % fid)
        stack = stack | {fid}
        total = direct.get(fid, 0)
        for child in children.get(fid, []):
            total += count(child, stack)
        counts[fid] = total
        return total

    for fid in parent:
        count(fid, set())

    rules = {}
    for r in (perms.get('rules') or []):
        rules[r.get('folderId')] = r

    def source(fid):
        seen = set()
        cur = fid
        while cur is not None:
            if cur in rules:
                return cur
            if cur in seen or cur not in parent:
                return None
            seen.add(cur)
            cur = parent.get(cur)
        return None

    return {
        fid: {
            'depth': depth[fid],
            'path': path[fid],
            'docCount': counts.get(fid, 0),
            'source': source(fid),
        }
        for fid in parent
    }


def compare_tree(api_folders, expected):
    problems = []
    extra = sorted(set(api_folders) - set(expected))
    if extra:
        problems.append('unexpected folders %s' % extra[:5])
    for fid, exp in expected.items():
        got = api_folders.get(fid)
        if got is None:
            problems.append('missing folder %s' % fid)
            continue
        if got.get('depth') != exp['depth']:
            problems.append('%s depth %r != %r' % (fid, got.get('depth'), exp['depth']))
        if got.get('path') != exp['path']:
            problems.append('%s path %r != %r' % (fid, got.get('path'), exp['path']))
        if got.get('docCount') != exp['docCount']:
            problems.append('%s docCount %r != %r' % (fid, got.get('docCount'), exp['docCount']))
        if 'permissionSourceId' in got and got.get('permissionSourceId') != exp['source']:
            problems.append('%s permissionSourceId %r != %r' % (fid, got.get('permissionSourceId'), exp['source']))
    return problems


def verify_whole_tree(app, folders_list, documents, perms):
    exp = expected_views(folders_list, documents, perms)
    api = list_folders(app)
    if len(api) != len(exp):
        return 'API lists %d folders, expected %d' % (len(api), len(exp))
    problems = compare_tree(api, exp)
    return '; '.join(problems[:3]) if problems else None


def ancestors_of(fid, parent):
    out = set()
    cur = parent.get(fid)
    while cur is not None and cur not in out:
        out.add(cur)
        cur = parent.get(cur)
    return out


def effective_tuple(fid, parent, rules, default):
    seen = set()
    cur = fid
    while cur is not None:
        if cur in rules:
            r = rules[cur]
            return (r.get('visibility'), tuple(sorted(r.get('roles') or []))), cur
        if cur in seen or cur not in parent:
            return None, None
        seen.add(cur)
        cur = parent.get(cur)
    return (default.get('visibility'), tuple(sorted(default.get('roles') or []))), None


def cycle_list(report):
    if isinstance(report, dict):
        cl = report.get('cycles')
        return cl if isinstance(cl, list) else None
    if isinstance(report, list):
        return report
    return None


# ---------- browser helpers ----------

SET_SELECT_JS = """
(function(testid, value){
  const sel = document.querySelector('[data-testid="' + testid + '"]');
  if (!sel) return 'missing';
  sel.value = value;
  sel.dispatchEvent(new Event('change', {bubbles: true}));
  return sel.value;
})(%s, %s)
"""

READY_JS = "document.querySelector('[data-testid=ready]') ? document.querySelector('[data-testid=ready]').getAttribute('data-ready') : null"
ROWS_JS = "document.querySelectorAll('.folder-row').length"


def wait_ready(tab, timeout=25):
    return wait_for(lambda: tab.ev(READY_JS) == '1', timeout=timeout, interval=0.3)


def open_page(chrome, url, width=1280, height=900):
    tab = chrome.new_tab('about:blank')
    tab.set_viewport(width, height)
    tab.goto(url, wait=1.6)
    return tab


CASES = []


def case(name):
    def deco(fn):
        CASES.append((name, fn))
        return fn
    return deco


# ---------- test cases ----------

@case('T1 移到自己的下级被拒绝并提示，页面保持可用')
def t1(chrome, app):
    folders = list_folders(app)
    parent = {fid: f.get('parentId') for fid, f in folders.items()}
    children = build_children(parent)
    pair = None
    for fid in sorted(children):
        for c in children.get(fid, []):
            for cc in children.get(c, []):
                pair = (fid, cc)
                break
            if pair:
                break
        if pair:
            break
    if not pair:
        return False, 'seed data has no three-level branch to test with'
    moved, target = pair
    before_parent = folders[moved].get('parentId')

    code, body = app.post_json('/api/folders/%s/move' % moved, {'targetParentId': target}, timeout=10)
    if code == 0:
        return False, 'server stopped answering when a folder was moved into its own descendant'
    if code in (200, 201):
        return False, 'moving %s into its own descendant %s was accepted' % (moved, target)
    if code not in (400, 409, 422):
        return False, 'unexpected status %s for a rejected move' % code
    if not has_reject_message(body):
        return False, 'rejected move carries no explanation: %s' % json.dumps(body, ensure_ascii=False)[:200]
    folders_after = list_folders(app)
    if folders_after[moved].get('parentId') != before_parent:
        return False, 'parent changed although the move was rejected'

    # the same attempt through the page
    tab = open_page(chrome, app.base + '/folders')
    if not wait_ready(tab, timeout=25):
        n = tab.ev(ROWS_JS) or 0
        return False, 'folder page never became interactive (rows=%s)' % n
    if (tab.ev(ROWS_JS) or 0) != 320:
        return False, 'folder page shows %s rows before the move' % (tab.ev(ROWS_JS) or 0)
    tab.ev(SET_SELECT_JS % (json.dumps('move-folder'), json.dumps(moved)))
    time.sleep(0.5)
    tab.ev(SET_SELECT_JS % (json.dumps('move-target'), json.dumps(target)))
    time.sleep(0.5)
    tab.ev("(function(){const b=document.querySelector('[data-testid=move-button]'); if(!b) return 'missing'; b.click(); return 'clicked';})()")
    msg = wait_for(lambda: _message_text(tab) if has_reject_message(_message_text(tab)) else None, timeout=8, interval=0.3)
    if not msg:
        shown = _message_text(tab) or ''
        return False, 'page showed no rejection message (message=%r)' % shown[:160]
    rows = tab.ev(ROWS_JS) or 0
    if rows != 320:
        return False, 'tree has %s rows after the rejected page move' % rows
    health, _ = app.get('/api/health', timeout=4)
    if health != 200:
        return False, 'server stopped answering after the rejected page move'
    folders_final = list_folders(app)
    if folders_final[moved].get('parentId') != before_parent:
        return False, 'page move changed the parent although it should be rejected'
    return True, 'ok'


def _message_text(tab):
    try:
        return tab.ev("(document.querySelector('[data-testid=move-message]')||{}).textContent || ''") or ''
    except Exception:
        return ''


@case('T2 合法移动后层级、路径和祖先/子树文档数都正确')
def t2(chrome, app):
    folders_file = file_folders(app)
    docs = file_documents(app)
    perms = file_permissions(app)
    parent = {f['id']: f.get('parentId') for f in folders_file}
    name = {f['id']: f.get('name') for f in folders_file}
    children = build_children(parent)

    exp_before = expected_views(folders_file, docs, perms)
    total_docs = len(docs)
    if total_docs != 1500:
        return False, 'seed has %d documents' % total_docs

    top_levels = sorted(fid for fid, p in parent.items() if p is None)
    moved = target = None
    for fid in sorted(parent):
        if parent[fid] is None:
            continue
        if not (1 <= exp_before[fid]['docCount'] <= 60):
            continue
        anc = ancestors_of(fid, parent)
        for n in top_levels:
            if n in anc:
                continue
            if n == fid:
                continue
            moved, target = fid, n
            break
        if moved:
            break
    if not moved:
        return False, 'no folder with documents and an unrelated top-level target in seed data'

    subtree_docs = exp_before[moved]['docCount']
    code, _ = app.post_json('/api/folders/%s/move' % moved, {'targetParentId': target}, timeout=10)
    if code != 200:
        return False, 'legitimate move of %s under %s returned %s' % (moved, target, code)

    folders_after = file_folders(app)
    after = {f['id']: f for f in folders_after}
    if after[moved].get('parentId') != target:
        return False, 'move was not persisted: %s.parentId is %r' % (moved, after[moved].get('parentId'))

    # The whole tree must agree with what the documents and parent pointers say.
    problem = verify_whole_tree(app, folders_after, docs, perms)
    if problem:
        return False, 'tree after move is inconsistent: ' + problem

    if len(docs) != 1500:
        return False, 'document count changed to %d' % len(docs)
    ids = set(after)
    lost = [d for d in docs if d.get('folderId') not in ids]
    if lost:
        return False, '%d documents point to a missing folder' % len(lost)

    exp_after = expected_views(folders_after, docs, perms)
    if exp_after[moved]['docCount'] != subtree_docs:
        return False, 'subtree document count changed from %d to %d' % (subtree_docs, exp_after[moved]['docCount'])
    if exp_after[moved]['depth'] != exp_before[moved]['depth'] and parent[moved] != target:
        return False, 'unexpected depth change'
    return True, 'ok'


@case('T3 移动后按新位置继承权限，单独设置的权限保留')
def t3(chrome, app):
    folders_file = file_folders(app)
    perms = file_permissions(app)
    parent = {f['id']: f.get('parentId') for f in folders_file}
    children = build_children(parent)
    rules = {r.get('folderId'): r for r in (perms.get('rules') or [])}
    default = perms.get('default') or {}
    tops = sorted(fid for fid, p in parent.items() if p is None)

    # X: a folder without a rule of its own that inherits differently from N.
    x_id = n_id = None
    for x in sorted(parent):
        if x in rules or parent.get(x) is None:
            continue
        ex, _ = effective_tuple(x, parent, rules, default)
        anc = ancestors_of(x, parent)
        for n in tops:
            if n == x or n in anc:
                continue
            en, _ = effective_tuple(n, parent, rules, default)
            if ex != en:
                x_id, n_id = x, n
                break
        if x_id:
            break
    if not x_id:
        return False, 'seed data has no folder pair with different inherited permissions'

    child_id = next((c for c in sorted(children.get(x_id, [])) if c not in rules), None)

    # E: a folder with its own rule, moved somewhere else entirely.
    e_id = m_id = None
    for e in sorted(rules):
        if e not in parent:
            continue
        anc_e = ancestors_of(e, parent)
        for m in tops:
            if m == e or m in anc_e or e in ancestors_of(m, parent):
                continue
            e_id, m_id = e, m
            break
        if e_id:
            break
    if not e_id:
        return False, 'seed data has no explicit-rule folder that can be moved'

    try:
        before_x = get_perm(app, x_id)
        before_n = get_perm(app, n_id)
        before_e = get_perm(app, e_id)
    except CheckError as e:
        return False, str(e)
    if before_x['explicit'] is not None:
        return False, 'test setup: %s unexpectedly has an explicit permission' % x_id
    if before_x['effective'] == before_n['effective']:
        return False, 'test setup: %s and %s have the same effective permission' % (x_id, n_id)
    if before_e['explicit'] is None:
        return False, 'test setup: %s has no explicit permission' % e_id
    rules_count_before = len(rules)

    code, _ = app.post_json('/api/folders/%s/move' % x_id, {'targetParentId': n_id}, timeout=10)
    if code != 200:
        return False, 'legitimate move of %s under %s returned %s' % (x_id, n_id, code)
    after_x = get_perm(app, x_id)
    if after_x['explicit'] is not None:
        return False, 'moved folder %s gained an explicit permission' % x_id
    if after_x['effective'] != before_n['effective']:
        return False, 'moved folder %s still has %r, expected the new parent permission %r' % (
            x_id, after_x['effective'], before_n['effective'])
    if after_x['sourceFolderId'] != before_n['sourceFolderId']:
        return False, 'moved folder %s inherits from %r, expected %r' % (
            x_id, after_x['sourceFolderId'], before_n['sourceFolderId'])
    expected_source_kind = 'default' if after_x['sourceFolderId'] is None else 'inherited'
    if after_x['source'] != expected_source_kind:
        return False, 'moved folder %s reports source %r, expected %r' % (x_id, after_x['source'], expected_source_kind)
    after_n = get_perm(app, n_id)
    if after_n != before_n:
        return False, 'permission of the target folder %s changed because another folder moved under it' % n_id
    if child_id is not None:
        after_c = get_perm(app, child_id)
        if after_c['effective'] != after_x['effective']:
            return False, 'descendant %s did not follow the new inherited permission (%r)' % (child_id, after_c['effective'])
        if after_c['sourceFolderId'] != after_x['sourceFolderId']:
            return False, 'descendant %s reports source %r, expected %r' % (child_id, after_c['sourceFolderId'], after_x['sourceFolderId'])

    code, _ = app.post_json('/api/folders/%s/move' % e_id, {'targetParentId': m_id}, timeout=10)
    if code != 200:
        return False, 'legitimate move of %s under %s returned %s' % (e_id, m_id, code)
    after_e = get_perm(app, e_id)
    if after_e['explicit'] != before_e['explicit']:
        return False, 'explicit permission of %s was changed or removed by the move (%r -> %r)' % (
            e_id, before_e['explicit'], after_e['explicit'])
    if after_e['effective'] != before_e['explicit']:
        return False, 'folder %s with an explicit permission no longer uses it (%r)' % (e_id, after_e['effective'])
    if after_e['sourceFolderId'] != e_id:
        return False, 'explicit folder %s reports sourceFolderId %r' % (e_id, after_e['sourceFolderId'])
    if after_e['source'] != 'explicit':
        return False, 'explicit folder %s reports source %r' % (e_id, after_e['source'])
    perms_after = file_permissions(app)
    rules_count_after = len(perms_after.get('rules') or [])
    if rules_count_after != rules_count_before:
        return False, 'explicit permission rules changed from %d to %d after moves' % (rules_count_before, rules_count_after)
    return True, 'ok'


@case('T4 已有循环能被发现并修复，文档不丢')
def t4(chrome, app):
    app.stop()
    fpath = os.path.join(app.data, 'folders.json')
    folders_file = load_file_json(fpath)
    children = {}
    for f in folders_file:
        children.setdefault(f.get('parentId'), []).append(f['id'])
    p_item = None
    for f in folders_file:
        if f.get('parentId') is not None and children.get(f['id']):
            p_item = f
            break
    if p_item is None:
        return False, 'seed data has no folder with a parent and a child'
    p_id = p_item['id']
    b_id = children[p_id][0]
    p_item['parentId'] = b_id
    with open(fpath, 'w', encoding='utf-8') as fh:
        json.dump(folders_file, fh, ensure_ascii=False)

    app.start(fresh=False)

    code, cyc = app.get_json('/api/folders/cycles', timeout=10)
    if code != 200:
        return False, 'GET /api/folders/cycles returned %s' % code
    if not cycle_report_contains(cyc, {p_id, b_id}):
        return False, 'injected loop %s<->%s not reported: %s' % (p_id, b_id, json.dumps(cyc, ensure_ascii=False)[:300])

    code, rep = app.post_json('/api/folders/repair-cycles', None, timeout=20)
    if code != 200:
        return False, 'POST /api/folders/repair-cycles returned %s' % code
    code, cyc2 = app.get_json('/api/folders/cycles', timeout=10)
    if code != 200:
        return False, 'GET /api/folders/cycles returned %s after repair' % code
    cl = cycle_list(cyc2)
    if cl is None or len(cl) != 0:
        return False, 'loop still reported after repair: %s' % json.dumps(cyc2, ensure_ascii=False)[:300]
    for c in (cycle_list(cyc) or []):
        if isinstance(c, dict) and isinstance(c.get('path'), list) and c['path']:
            if c['path'][0] != c['path'][-1]:
                return False, 'reported cycle path does not close: %r' % c['path']

    folders_after = load_file_json(fpath)
    if len(folders_after) != 320:
        return False, 'folder count changed to %d after repair' % len(folders_after)
    docs = load_file_json(os.path.join(app.data, 'documents.json'))
    if len(docs) != 1500:
        return False, 'document count changed to %d after repair' % len(docs)
    perms = load_file_json(os.path.join(app.data, 'permissions.json'))
    ids = {f['id'] for f in folders_after}
    lost = [d for d in docs if d.get('folderId') not in ids]
    if lost:
        return False, '%d documents lost their folder after repair' % len(lost)
    try:
        problem = verify_whole_tree(app, folders_after, docs, perms)
    except CheckError as e:
        return False, str(e)
    if problem:
        return False, 'tree inconsistent after repair: ' + problem
    return True, 'ok'


@case('T5 并发两次移动合成循环时只允许一个成功')
def t5(chrome, app):
    folders = list_folders(app)
    tops = sorted(fid for fid, f in folders.items() if f.get('parentId') is None)
    if len(tops) < 2:
        return False, 'need two top-level folders, found %d' % len(tops)
    a_id, b_id = tops[0], tops[1]

    results = {}
    barrier = threading.Barrier(2)

    def worker(key, fid, target):
        try:
            barrier.wait(timeout=10)
        except Exception:
            pass
        results[key] = app.post_json('/api/folders/%s/move' % fid, {'targetParentId': target}, timeout=20)

    t_a = threading.Thread(target=worker, args=('a', a_id, b_id))
    t_b = threading.Thread(target=worker, args=('b', b_id, a_id))
    t_a.start()
    t_b.start()
    t_a.join(timeout=30)
    t_b.join(timeout=30)
    if len(results) != 2:
        return False, 'concurrent requests did not both finish: %s' % sorted(results)
    statuses = [results['a'][0], results['b'][0]]
    ok_count = sum(1 for s in statuses if s == 200)
    reject_count = sum(1 for s in statuses if s in (400, 409, 422))
    if ok_count == 2:
        return False, 'both concurrent moves were accepted: %s' % statuses
    if ok_count == 0:
        return False, 'neither concurrent move was accepted: %s' % statuses
    if reject_count != 1:
        return False, 'expected one accepted and one rejected, got %s' % statuses

    code, cyc = app.get_json('/api/folders/cycles', timeout=10)
    if code != 200:
        return False, 'GET /api/folders/cycles returned %s after concurrent moves' % code
    if cycle_list(cyc) is None or len(cycle_list(cyc)) != 0:
        return False, 'data contains a loop after concurrent moves: %s' % json.dumps(cyc, ensure_ascii=False)[:300]

    folders_after = file_folders(app)
    docs = file_documents(app)
    perms = file_permissions(app)
    try:
        problem = verify_whole_tree(app, folders_after, docs, perms)
    except CheckError as e:
        return False, str(e)
    if problem:
        return False, 'tree inconsistent after concurrent moves: ' + problem
    if len(docs) != 1500:
        return False, 'document count changed to %d' % len(docs)
    return True, 'ok'


@case('T6 回归：三个页面、接口和 320 文件夹 / 1500 文档仍正常')
def t6(chrome, app):
    code, health = app.get_json('/api/health', timeout=5)
    if code != 200 or not isinstance(health, dict) or health.get('status') != 'ok':
        return False, 'health endpoint broken (%s)' % code

    folders_file = file_folders(app)
    docs = file_documents(app)
    perms = file_permissions(app)
    try:
        problem = verify_whole_tree(app, folders_file, docs, perms)
    except CheckError as e:
        return False, str(e)
    if problem:
        return False, 'folder listing broken: ' + problem
    if len(folders_file) != 320 or len(docs) != 1500:
        return False, 'seed counts changed: %d folders, %d documents' % (len(folders_file), len(docs))

    targets = {}
    for d in docs:
        targets.setdefault(d.get('folderId'), []).append(d)
    some_folder = next(fid for fid in sorted(targets) if len(targets[fid]) >= 1)
    code, body = app.get_json('/api/folders/%s/documents' % some_folder, timeout=8)
    if code != 200 or not isinstance(body, dict):
        return False, 'folder documents endpoint returned %s' % code
    got_docs = body.get('documents') if isinstance(body.get('documents'), list) else []
    if len(got_docs) != len(targets[some_folder]) or body.get('count') != len(targets[some_folder]):
        return False, 'folder %s lists %s documents, expected %d' % (some_folder, len(got_docs), len(targets[some_folder]))

    d0 = docs[0]
    code, body = app.get_json('/api/documents/%s' % d0['id'], timeout=8)
    if code != 200 or not isinstance(body, dict) or body.get('id') != d0['id'] or body.get('folderId') != d0['folderId']:
        return False, 'document endpoint returned %s for %s' % (code, d0['id'])
    code, _ = app.get_json('/api/documents/d-no-such-doc', timeout=8)
    if code != 404:
        return False, 'missing document should be 404, got %s' % code

    # explicit permission set / clear through the existing endpoint
    plain = None
    rules = {r.get('folderId') for r in (perms.get('rules') or [])}
    for f in folders_file:
        if f['id'] not in rules and f.get('parentId') is None:
            plain = f['id']
            break
    if plain is None:
        plain = next(f['id'] for f in folders_file if f['id'] not in rules)
    code, _ = app.put_json('/api/folders/%s/permissions' % plain, {'visibility': 'restricted', 'roles': ['auditor']}, timeout=8)
    if code != 200:
        return False, 'setting an explicit permission returned %s' % code
    try:
        p = get_perm(app, plain)
    except CheckError as e:
        return False, str(e)
    if p['explicit'] != ('restricted', ('auditor',)) or p['effective'] != ('restricted', ('auditor',)) or p['sourceFolderId'] != plain:
        return False, 'explicit permission was not applied correctly: %s' % json.dumps({k: str(v) for k, v in p.items()}, ensure_ascii=False)
    code, _ = app.put_json('/api/folders/%s/permissions' % plain, {'clear': True}, timeout=8)
    if code != 200:
        return False, 'clearing an explicit permission returned %s' % code
    p2 = get_perm(app, plain)
    if p2['explicit'] is not None:
        return False, 'explicit permission was not cleared'
    if p2['effective'] != p2['effective']:
        return False, 'unreachable'

    # pages: folders
    tab = open_page(chrome, app.base + '/folders')
    if not wait_ready(tab, timeout=25):
        return False, 'folder page did not become interactive'
    rows = tab.ev(ROWS_JS) or 0
    if rows != 320:
        return False, 'folder page shows %s rows' % rows
    cnt = tab.ev("(function(){const e=document.querySelector('.folder-row[data-folder-id=\"f0001\"] .folder-count'); return e? e.textContent : '';})()") or ''
    if '篇' not in cnt:
        return False, 'folder row does not show its document count (%r)' % cnt[:60]

    # pages: documents
    tab = open_page(chrome, app.base + '/documents')
    if not wait_ready(tab, timeout=30):
        return False, 'document page did not become interactive'
    n = wait_for(lambda: (tab.ev("document.querySelectorAll('.doc-row').length") or 0) == 1500, timeout=20)
    if not n:
        return False, 'document page shows %s rows, expected 1500' % (tab.ev("document.querySelectorAll('.doc-row').length") or 0)
    total = tab.ev("(document.querySelector('[data-testid=doc-total]')||{}).textContent || ''") or ''
    if '1500' not in total:
        return False, 'document total text is %r' % total[:40]

    # pages: permissions
    tab = open_page(chrome, app.base + '/permissions')
    if not wait_ready(tab, timeout=25):
        return False, 'permission page did not become interactive'
    rows = tab.ev("document.querySelectorAll('.perm-row').length") or 0
    if rows != 320:
        return False, 'permission page shows %s rows' % rows
    row_check = tab.ev("""
(function(){
  const e=document.querySelector('.perm-row[data-folder-id="f0004"]');
  if(!e) return 'missing';
  return JSON.stringify({explicit:e.getAttribute('data-explicit'), vis:e.getAttribute('data-effective-visibility')});
})()
""")
    try:
        rc = json.loads(row_check or '{}')
    except Exception:
        rc = {}
    if rc.get('explicit') != 'true' or rc.get('vis') != 'restricted':
        return False, 'permission row for f0004 looks wrong: %r' % (row_check,)
    return True, 'ok'


def cycle_report_contains(report, ids):
    cl = cycle_list(report)
    if not cl:
        return False
    for c in cl:
        if isinstance(c, dict):
            fids = set(c.get('folderIds') or [])
            if not fids.issuperset(ids):
                continue
            path = c.get('path')
            if not isinstance(path, list) or len(path) != len(fids) + 1:
                continue
            if not path or path[0] != path[-1]:
                continue
            return True
        elif isinstance(c, list):
            if set(c).issuperset(ids):
                return True
    return False


def main():
    if len(sys.argv) < 2:
        print('usage: run_verifier.py <workspace-dir>')
        return 2
    src = os.path.abspath(sys.argv[1])
    work = tempfile.mkdtemp(prefix='knowtree-verify-')
    app_src = os.path.join(work, 'ws')
    shutil.copytree(src, app_src, ignore=shutil.ignore_patterns(
        'bin', 'obj', '.git', 'folders.json', 'documents.json', 'permissions.json'))
    app = App(app_src, os.path.join(work, 'run'))
    chrome = None
    passed = failed = 0
    try:
        app.build()
        chrome = Chrome(os.path.join(work, 'profile'))
        for name, fn in CASES:
            try:
                app.start(fresh=True)
            except Exception as e:  # noqa: BLE001
                print('FAIL  %s  setup: %s' % (name, e), flush=True)
                failed += 1
                continue
            try:
                ok, detail = fn(chrome, app)
            except Exception as e:  # noqa: BLE001
                ok, detail = False, 'exception: %s' % e
            print('%s  %s  %s' % ('PASS' if ok else 'FAIL', name, detail if not ok else ''), flush=True)
            if ok:
                passed += 1
            else:
                failed += 1
    except Exception as e:  # noqa: BLE001
        print('FAIL  setup: %s' % e)
        failed += 1
        tail = ''
        try:
            tail = open(os.path.join(work, 'run', 'app.log')).read()[-1500:]
        except Exception:
            pass
        if tail:
            print(tail)
    finally:
        try:
            if chrome:
                chrome.close()
        except Exception:
            pass
        app.stop()
        shutil.rmtree(work, ignore_errors=True)
    print('-----')
    print('passed %d, failed %d' % (passed, failed))
    return 0 if failed == 0 and passed == len(CASES) else 1


if __name__ == '__main__':
    sys.exit(main())