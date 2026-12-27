"""Made-up secrets only. Run: python3 tests/test_redact.py"""
import os, sys, random, string
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from agentview.redact import redact, reads_env
R = random.Random(7); w = lambda n, a=string.ascii_letters + string.digits: ''.join(R.choice(a) for _ in range(n))
GONE = [('sk-ant-api03-' + (x := w(40)), x), ('OPENAI_API_KEY=sk-proj-' + (x := w(40)), x), ('ghp_' + (x := w(36)), x), ('AKIA' + (x := w(16, string.ascii_uppercase + string.digits)), x),
        ('{"password": "' + (x := 'hunter2-' + w(6)) + '"}', x), ("db_password: '" + (x := w(12)) + "'", x), ('postgres://admin:' + (x := w(14)) + '@db.example.com/x', x), ('Authorization: Bearer ' + (x := w(30)), x),
        ('curl -H "x-api-key: ' + (x := w(24)) + '" https://a.b', x), ('mysql --password=' + (x := w(10)), x), ('-----BEGIN RSA PRIVATE KEY-----\n' + (x := w(64)) + '\n-----END RSA PRIVATE KEY-----', x),
        ('-----BEGIN OPENSSH PRIVATE KEY-----\n' + (x := w(64)) + '\ncut off here', x), ('eyJhbGciOiJI.' + (x := w(40)) + '.' + w(20), x), ('export GITHUB_TOKEN=' + (x := w(24)), x), ('AWS_SECRET_ACCESS_KEY = ' + (x := w(40)), x),
        ('client_secret=' + (x := w(20) + '1'), x), ('https://hooks.slack.com/services/T0/B0/' + (x := w(24)), x), ('token: ' + (x := w(20) + '9'), x), ('xoxb-123456-' + (x := w(24)), x), ('Set-Cookie: session=' + (x := w(30)) + '; Path=/', x),
        # options of commands, YAML, .netrc, a sentence, and names whose value has no digit
        ('curl -u admin:' + (x := w(12)) + ' https://a.b', x), ('curl -s https://a.b/x \\\n  --user "admin:' + (x := w(12)) + '"', x), ('mysql -u root -p' + (x := w(12)) + ' shop', x), ("mysqldump -uroot -p'" + (x := w(12)) + "' shop > a.sql", x), ('redis-cli -h db -a ' + (x := w(12)) + ' ping', x),
        ("sshpass -p '" + (x := 'Ssh ' + w(9)) + "' ssh a@b", x), ('docker login -u me -p ' + (x := w(12)) + ' ghcr.io', x), ('machine a.b\n  login me\n  password ' + (x := w(12)), x), ('db:\n  user: me\n  password: ' + (x := 'summertimeblues') + '\n  port: 5', x), ('The password is ' + (x := 'Say' + w(6) + '7') + '!', x),
        ('DB_PASSWORD=' + (x := 'correcthorsebattery'), x), ('export SIGNING_KEY=' + (x := 'EncKeyEncKeyEncKey'), x), ('ENCRYPTION_KEY=' + (x := 'EncKeyEncKeyEncKey'), x), ('SECRET_KEY_BASE=' + (x := w(64)), x), ('signing_key: "' + (x := w(20)) + '"', x), ('AccountName=a;AccountKey=' + (x := w(60)) + '==;End', x),
        (x := '123456789:AA' + w(33), x), (x := 'gsk_' + w(40), x), (x := 'xai-' + w(40), x), (x := 'ntn_' + w(40), x), (x := 'secret_' + w(43), x),
        # everyday forms: in their own line, also with the number or the sign that a tool puts before it
        *[(before + (x := 'correcthorse' + w(8, string.ascii_lowercase)) + after, x) for before, after in [('      POSTGRES_PASSWORD: ', ''), ('API_TOKEN: ', ' # new'), ('Password: ', ''), ('DB Password: ', '\r\nuser: a'), ('password=', ''), ('spring.datasource.password=', '\n'), ('     3\t  password: ', ''), ('     3\t  DB_PASSWORD: ', '\n     4\t'), ('+password=', ''), ('a/b.yml:12:  DB_PASSWORD: ', '')]],
        ('mysql -p' + (x := w(12)) + ' shop', x), ('mysqldump -p' + (x := w(12)) + ' shop > a.sql', x), ('The password for admin is ' + (x := 'k' + w(8) + '4') + '!', x)]
D = w(6) + '7' + w(9)
GONE += [(a + D + b, D) for a, b in (('os.environ["DB_PASSWORD"] = "', '"'), ("config['password'] = '", "'"), ('auth = HTTPBasicAuth("admin", "', '")'), ("requests.get(u, auth=('admin', '", "'))"), ('pw: ', ''), ('  Pass: ', '\nuser: a'), ('credentials: admin:', ''), ("ALTER USER shop WITH PASSWORD '", "';"),
    ("create user shop identified by '", "';"), ('https://a.b/x.zip?sig=' + 'a' * 8, '&se=5'), ('https://a.b/x?X-Amz-Date=1&X-Amz-Signature=' + 'b' * 9, ''), ('gpg --batch --passphrase ', ' -c a.txt'), ('<add key="password" value="', '"/>'))]
GONE += [(p + (x := w(48)), x) for p in ('GOCSPX-', 'dckr_pat_', 'lin_api_', 'sntrys_', 'pplx-', 'r8_', 'figd_')] + [('sbp_' + (x := w(40, 'abcdef0123456789')), x), ('AGE-SECRET-KEY-1' + (x := w(58, string.ascii_uppercase + string.digits)), x)]
STAY = ['auth=("admin", password)', 'auth = (user, "")', 'identified by its name', 'WITH PASSWORD $1', 'Pass: 12', 'pass: tests/test_a1.py', 'credentials: see the vault', 'credentials: file:notes', '<add key="colour" value="orange"/>', 'a?sig=short', 'lin_api_key', 'r8_and_r9', 'names["token"] = names["word"]', 'int token = row_id * num_cakes + step;', '  token = tray_ids[q] + 1', '12 pass: tests/test_a1.py', 'if ok: pass', 'pass=0 fail=2', 'max_tokens: 128000', 'the token count is 5', 'api_key = os.environ["API_KEY"]', 'password=$DB_PASSWORD', 'token = get_token(user)', 'TOKEN = re.compile(rf"(?P<url>https?://[^1-9]+)")', 'def f(authorization: str, x)', 'the password field was empty', 'subagent_tokens: 100000', 'def check_password(self):', 'tokens passed 12 of 14', 'sort -k 2', 'task-id sk-12', 'input_tokens=2, output_tokens=108',
        '  password: string', '  password: string;', 'password: str = Form()', '  password: form.password', 'key = row_key', 'SORT_KEY=created_at', 'API_KEY=$(cat key)', 'curl -u "$USER:$PASS" https://a.b', 'curl -u user:<password> https://a.b', 'mysql -u root -p shop', 'docker run -p 3306:3306 mysql',
        'docker run --name mysql -p3306:3306 mysql:8', 'The password is wrong!', 'the password is base64-encoded', 'The password is case-sensitive.', 'login and password fields', 'password is 12-characters long', 'mkdir -p out && mysql -u root', 'curl -u admin: https://a.b', 'secret_key_that_is_a_name_and_no_value_at_all', 'time 12:30:45, 10:AA',
        'Password: required', 'Password: incorrect!', 'PASSWORD: ${DB_PASSWORD}', 'SECRET: see the vault', 'DB_PASSWORD: process.env.PW', 'password=request.form', 'MAX_TOKEN: something', 'mysql -p shop', 'The password for the login is wrong!', '     3\t  password: form.password', '+  password: string']
bad = 0
for text, secret in GONE:
    if secret in redact(text): bad += 1; print('LEAK', text[:60], '->', redact(text)[:80])
for text, secret in [('AbCd' * 16 + '\n' + (x := w(64)) + '\n-----END OPENSSH PRIVATE KEY-----\nafter', x), ('export DB_PW=' + (x := 'k' + w(8) + '4'), x), ('smtp_pass: "' + (x := 'k' + w(8) + '4') + '"', x), ('<password>' + (x := w(12)) + '</password>', x)]:
    if secret in redact(text): bad += 1; print('LEAK', text[:60])
key = 'a = 1\n-----BEGIN PRIVATE KEY-----\n' + w(64) + '\n' + w(20) + '\n-----END PRIVATE KEY-----\nb = 2'
if redact(key).split('\n')[5] != 'b = 2': bad += 1; print('THE LINES MOVED', redact(key))
for text in STAY:
    if redact(text) != text: bad += 1; print('TOO MUCH', text, '->', redact(text))
env = redact('PORT=80\nMY_SETTING=abc def\n# note', True)
if 'abc' in env or '80' in env: bad += 1; print('ENV LEAK', env)
for c, want in [('cat .env', 1), ('cat /a/.env.local', 1), ('cat .env.example', 0), ('source .venv/bin/activate', 0), ('process.env.X', 0), ('node -e process.env', 0), ('cat prod/secrets.env', 1), ('.envrc', 1)]:
    if reads_env(c) != bool(want): bad += 1; print('ENV FILE', c)
print('redact:', len(GONE) + len(STAY) + 6 - bad, 'ok,', bad, 'wrong'); sys.exit(bool(bad))
