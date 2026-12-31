# -*- coding: utf-8 -*-
"""Minimal Chrome DevTools Protocol client (standard library only)."""
import base64, json, os, socket, struct, subprocess, time, urllib.request, urllib.error


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def find_chrome():
    env_exe = os.environ.get('CHROME_BIN') or os.environ.get('CHROME_PATH')
    if env_exe and os.path.exists(env_exe):
        return env_exe
    for c in ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
              '/Applications/Chromium.app/Contents/MacOS/Chromium'):
        if os.path.exists(c):
            return c
    for n in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome'):
        p = None
        for d in os.environ.get('PATH', '').split(os.pathsep):
            cand = os.path.join(d, n)
            if os.path.exists(cand):
                p = cand
                break
        if p:
            return p
    raise RuntimeError('Chrome/Chromium not found')


def _get_json(url, timeout=5):
    req = urllib.request.Request(url)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


class Chrome:
    def __init__(self, profile_dir, width=1280, height=900):
        self.port = free_port()
        self.profile = profile_dir
        self.exe = find_chrome()
        self.proc = subprocess.Popen(
            [self.exe, '--headless=new', '--no-proxy-server', '--disable-gpu', '--no-first-run',
             '--disable-dev-shm-usage', *(['--no-sandbox'] if (os.environ.get('CHROME_NO_SANDBOX') or (hasattr(os, 'geteuid') and os.geteuid() == 0)) else []),
             '--no-default-browser-check', '--disable-background-networking', '--disable-sync',
             '--remote-debugging-port=%d' % self.port, '--user-data-dir=' + profile_dir,
             '--window-size=%d,%d' % (width, height), 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 25
        while True:
            try:
                _get_json('http://127.0.0.1:%d/json/version' % self.port)
                break
            except Exception:
                if time.time() > deadline:
                    raise RuntimeError('Chrome did not start')
                time.sleep(0.3)

    def new_tab(self, url='about:blank'):
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request('http://127.0.0.1:%d/json/new?%s' % (self.port, url), method='PUT')
        with op.open(req, timeout=10) as r:
            info = json.loads(r.read().decode('utf-8'))
        t = Tab(info['webSocketDebuggerUrl'])
        t.send('Page.enable')
        t.send('Runtime.enable')
        t.send('Network.enable')
        return t

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


class Tab:
    def __init__(self, ws_url):
        rest = ws_url.split('://', 1)[1]
        hostport, path = rest.split('/', 1)
        self.host, port = hostport.rsplit(':', 1)
        self.port = int(port)
        self.s = socket.create_connection((self.host, self.port), timeout=30)
        self.s.settimeout(60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(('GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                        'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (path, hostport, key)).encode())
        buf = b''
        while b'\r\n\r\n' not in buf:
            chunk = self.s.recv(1)
            if not chunk:
                raise RuntimeError('websocket handshake failed')
            buf += chunk
        self.id = 0
        self.buf = b''

    # ---- frame io ----
    def _send_frame(self, payload: bytes):
        head = bytearray([0x81])
        n = len(payload)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack('>H', n)
        else:
            head.append(0x80 | 127)
            head += struct.pack('>Q', n)
        mask = os.urandom(4)
        head += mask
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.s.sendall(bytes(head) + body)

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(max(4096, n - len(self.buf)))
            if not chunk:
                raise RuntimeError('socket closed')
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv_message(self):
        frags = []
        while True:
            b1, b2 = self._read(2)
            fin = b1 & 0x80
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack('>H', self._read(2))[0]
            elif ln == 127:
                ln = struct.unpack('>Q', self._read(8))[0]
            mask = self._read(4) if masked else None
            data = self._read(ln) if ln else b''
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 9:  # ping
                self.s.sendall(b'\x8a' + bytes([0x80 | 0]) + os.urandom(4)[:0])
                continue
            if opcode == 8:
                raise RuntimeError('websocket closed by peer')
            if opcode in (1, 2):
                frags = [data]
            elif opcode == 0:
                frags.append(data)
            if fin:
                return b''.join(frags)

    def send(self, method, **params):
        self.id += 1
        msg = json.dumps({'id': self.id, 'method': method, 'params': params}).encode('utf-8')
        self._send_frame(msg)
        while True:
            raw = self._recv_message()
            try:
                j = json.loads(raw.decode('utf-8'))
            except Exception:
                continue
            if j.get('id') == self.id:
                if 'error' in j:
                    raise RuntimeError('%s: %s' % (method, j['error']))
                return j.get('result', {})

    def ev(self, expr, await_promise=False):
        r = self.send('Runtime.evaluate', expression=expr, returnByValue=True, awaitPromise=await_promise)
        res = r.get('result', {})
        if r.get('exceptionDetails'):
            raise RuntimeError('JS error: %s' % json.dumps(r.get('exceptionDetails'))[:400])
        return res.get('value')

    def goto(self, url, wait=0.8):
        self.send('Page.navigate', url=url)
        time.sleep(wait)

    def type_text(self, text):
        self.send('Input.insertText', text=text)

    def set_viewport(self, width, height, mobile=False):
        self.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=mobile)
        self.send('Emulation.setTouchEmulationEnabled', enabled=mobile)

    def offline(self, flag):
        if flag:
            self.send('Network.emulateNetworkConditions', offline=True, latency=0, downloadThroughput=-1, uploadThroughput=-1)
        else:
            self.send('Network.emulateNetworkConditions', offline=False, latency=0, downloadThroughput=-1, uploadThroughput=-1)
