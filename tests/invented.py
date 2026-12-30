"""Invented records for the tests: sessions of Claude Code as files, written step by step."""
import base64, json, os, struct, sys, time, uuid, zlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from agentview.sources import process_start

os.environ.setdefault('AGENTVIEW_OPEN_LOG', os.devnull)   # a test never opens the real browser of the person who runs it
NOW = int(time.time() * 1000); MIN = 60_000
def iso(t): return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t / 1000)) + f'.{t % 1000:03d}Z'

def png(w, h, shade):
    """A picture in one grey."""
    part = lambda k, b: struct.pack('>I', len(b)) + k + b + struct.pack('>I', zlib.crc32(k + b)); return b'\x89PNG\r\n\x1a\n' + part(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0)) + part(b'IDAT', zlib.compress((b'\0' + bytes([shade]) * w) * h)) + part(b'IEND', b'')
class Session:
    def __init__(self, root, folder, entry='cli'):
        self.id = str(uuid.uuid4()); self.head = dict(sessionId=self.id, cwd=folder, entrypoint=entry, version='2.1.326', isSidechain=False); d = root + '/projects/' + folder.replace('/', '-'); os.makedirs(d, exist_ok=True); self.f = open(f'{d}/{self.id}.jsonl', 'a'); self.sdk = entry != 'cli'
    def w(self, t, type, **k): self.f.write(json.dumps(dict(self.head, type=type, uuid=str(uuid.uuid4()), timestamp=iso(t), **k)) + '\n'); self.f.flush()
    def ask(self, t, text): self.w(t, 'user', message=dict(role='user', content=text), **({'promptSource': 'sdk'} if self.sdk else {'origin': {'kind': 'human'}}))
    def say(self, t, text): self.w(t, 'assistant', message=dict(role='assistant', model='claude-opus-5-6', stop_reason='end_turn', content=[dict(type='text', text=text)]))
    def tool(self, t, end, name, out='ok', data=None, **i):
        k = self.k = 'toolu_' + uuid.uuid4().hex[:12]; self.w(t, 'assistant', message=dict(role='assistant', model='claude-opus-5-6', stop_reason='tool_use', content=[dict(type='tool_use', id=k, name=name, input=i)]))
        if end: self.w(end, 'user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=k, content=out)]), toolUseResult=data or {})
    def look(self, t, file, body, kind='image/png'): self.tool(t, t + 50, 'Read', [dict(type='image', source=dict(type='base64', media_type=kind, data=base64.b64encode(body).decode()))], file_path=file)   # an agent opens a picture
    def title(self, kind, text): self.f.write(json.dumps({'type': kind, 'sessionId': self.id, {'ai-title': 'aiTitle', 'custom-title': 'customTitle'}[kind]: text}) + '\n'); self.f.flush()

def live(root, s, status='idle', name='BRIEF.md task', source='auto', pid=None, **more):
    os.makedirs(root + '/sessions', exist_ok=True); pid = pid or os.getpid()
    json.dump(dict(pid=pid, procStart=process_start(pid), sessionId=s.id, cwd=s.head['cwd'], name=name, nameSource=source, kind='interactive', entrypoint=s.head['entrypoint'], status=status, statusUpdatedAt=NOW - 3 * MIN, startedAt=NOW - 200 * MIN, **more), open(f'{root}/sessions/{s.id[:8]}.json', 'w'))

