"""Remove secrets before any text goes to the model or to the browser."""
import re

MARK = '[secret removed]'
# The common spellings (token, TOKEN, Token) are written out: with "ignore case", Python tries every position of a long text and is ten times slower.
_WORD = '(?:' + '|'.join(f'{a}{rest}' for names, rest in (
    (('api', 'API', 'Api', 'access', 'ACCESS', 'Access', 'private', 'PRIVATE', 'Private'), '[_-]?(?:[kK]ey|KEY)(?:[_-]?(?:[iI][dD]))?'),
    (('secret', 'SECRET', 'Secret'), '(?:[_-]?(?:[aA]ccess|ACCESS))?(?:[_-]?(?:[kK]ey|KEY)(?:[_-]?(?:[bB]ase|BASE))?)?'),
    (('token', 'TOKEN', 'Token', 'passwd', 'PASSWD', 'Passwd', 'password', 'PASSWORD', 'Password', 'passWord', 'PassWord', 'passphrase', 'PASSPHRASE', 'Passphrase', 'pwd', 'PWD', 'Pwd',
      'credential', 'CREDENTIAL', 'Credential', 'dsn', 'DSN', 'cookie', 'COOKIE', 'Cookie'), ''),
    (('connection', 'CONNECTION', 'Connection'), '[_-]?(?:[sS]tring|STRING)'), (('database', 'DATABASE', 'Database'), '[_-]?(?:[uU]rl|URL)')) for a in names) + ')'
def _GONE(m): return MARK + '\n' * m[0].count('\n')   # the lines after it keep their numbers
class _Headless:
    """The last lines of a private key without its first one. Line by line upward, so that a long line costs nothing."""
    END, STUFF, TAIL = re.compile(r'-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----'), re.compile(r'\\[rn]|[\s"\'`,;>|]|^[\s+-]+|\+\s*$'), re.compile(r'(?:[A-Za-z0-9+/=]|\\[rn]){1,9000}$')
    def sub(self, _, text):
        out, at = [], 0
        for m in self.END.finditer(text):
            row = max(text.rfind('\n', 0, m.start()) + 1, at); near = self.TAIL.search(text[max(row, m.start() - 9000):m.start()]); a = m.start() - (len(near[0]) if near else 0); size = m.start() - a
            if not text[row:a].strip(' \t"\'`+->|,'):   # the mark stands alone in its line, so the lines above it can be the key
                first = True
                while row > at:
                    up = max(text.rfind('\n', 0, row - 1) + 1, at)
                    if row - up > 400: break
                    l = self.STUFF.sub('', text[up:row]); size += len(l)
                    if not re.fullmatch(r'[A-Za-z0-9+/=]+', l) or not first and len(l) < 20: size -= len(l); break
                    a = row = up; first = False
            if size < 24: continue
            out += [text[at:a], MARK, '\n' * text.count('\n', a, m.end())]; at = m.end()
        return ''.join(out) + text[at:] if out else text

_VALUE = r'''(?:"(?!\$)[^"\n]{3,}"|'(?!\$)[^'\n]{3,}'|(?!["'$<{(\[`])[^\s"'`|;&()]{3,})'''   # what follows an option of a command. A variable or a place to fill in stays readable
_LINE = r'(?:[^\n|;&]|\\\n){0,400}?\s'   # the same command, also when it goes on in the next line
_COMMANDS = '|'.join((   # the options that take a password without a long name
    r'\b(?:mysql|mysqldump|mysqladmin|mariadb|mariadb-dump)(?:[ \t]+|\s' + _LINE.replace('0,400', '0,300') + r')-p(?!\d+:\d)', r'\bredis-cli\s(?:' + _LINE + r')?(?:-a|--pass)\s+', r'\bsshpass\s+-p\s*',
    r'\b(?:docker|podman|helm|oras)\s+(?:registry\s+)?login\s(?:' + _LINE + r')?-p[ =]\s*', r'\b(?:machine\s+\S{1,200}|default)\s+login\s+\S{1,200}\s+password\s+'))
_EDGE = r'^(?:[\w./-]{1,200}:\d+[:-]|[ \t]*\d+[\t→:])?[+-]?[ \t]*'   # where a line begins, also with the number that Read, cat -n and grep -n put before it, or the sign of a diff
RULES = [
    # whole blocks
    (re.compile(r'-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)[A-Z ]*-----.*?(?:-----END [A-Z0-9 ]*-----|\Z)', re.S), _GONE),
    (_Headless(), None),   # a key whose first line is missing
    # well-known shapes
    (re.compile(r'\b(?:sk|pk|rk)[-_](?:ant|proj|live|test|or|svcacct|admin)?[-_A-Za-z0-9]{16,}'), MARK),
    (re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[\w-]{16,}|xox[abeoprs]-[\w-]{10,}|xapp-[\w-]{10,}|npm_[A-Za-z0-9]{30,}|pypi-[\w-]{30,}|hf_[A-Za-z0-9]{25,}|dop_v1_[a-f0-9]{40,}|shpat_[a-f0-9]{20,}|SG\.[\w-]{16,}\.[\w-]{16,}|AIza[\w-]{30,}|ya29\.[\w-]{20,}|(?:AKIA|ASIA|AROA|AIDA)[A-Z0-9]{12,}|tskey-[\w-]{16,}|whsec_[\w]{20,}|vc[a-z]_[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{20,}|xai-[A-Za-z0-9]{20,}|ntn_[A-Za-z0-9]{20,}|secret_[A-Za-z0-9]{30,})'), MARK),
    (re.compile(r'\b(?:GOCSPX-[\w-]{20,}|dckr_(?:pat|oat)_[\w-]{20,}|lin_(?:api|oauth)_[A-Za-z0-9]{30,}|sntry[su]_[\w=+/-]{30,}|pplx-[A-Za-z0-9]{30,}|r8_[A-Za-z0-9]{30,}|figd_[\w-]{30,}|sbp_[a-f0-9]{30,}|AGE-SECRET-KEY-1[A-Z0-9]{40,})'), MARK),
    (re.compile(r'([?&](?:X-(?:Amz|Goog)-(?:Signature|Security-Token)|sig|signature)=)[^\s&"\'<>]{16,}', re.I), r'\1' + MARK),   # an address that opens a file for everybody who has it
    (re.compile(r'\b\d{8,10}:AA[\w-]{30,}'), MARK),
    (re.compile(r'(\b(?:AccountKey|SharedAccessKey)=)[A-Za-z0-9+/]{20,}={0,2}'), r'\1' + MARK),
    (re.compile(r'\beyJ[\w-]{8,}\.[\w-]{8,}(?:\.[\w-]*)?'), MARK),
    (re.compile(r'https://hooks\.slack\.com/[^\s"\'<>]+|https://discord(?:app)?\.com/api/webhooks/[^\s"\'<>]+'), MARK),
    # user:password@host
    (re.compile(r'(\b[a-z][a-z0-9+.-]*://[^\s:/@"\']*:)[^\s@/"\']+(@)', re.I), r'\1' + MARK + r'\2'),
    # headers and command line options
    (re.compile(r'(\b(?:authorization|proxy-authorization|x-api-key|x-auth-token|cookie|set-cookie)\b["\']?\s*[:=]\s*(?!(?:str|bytes|string|any)\s*[,)])["\']?(?:bearer |basic |token )?)[^\s"\',;][^\n"\']*', re.I), r'\1' + MARK),
    (re.compile(r'(\bbearer\s+)[A-Za-z0-9._~+/=-]{12,}', re.I), r'\1' + MARK),
    (re.compile(r'(--(?:password|passwd|passphrase|token|secret|api-key|apikey|auth)(?:=|\s+))(?!["\']?\[secret|\$)["\']?[^\s"\']{4,}["\']?', re.I), r'\1' + MARK),
    (re.compile(r'(\bcurl\s(?:' + _LINE + r')?(?:-u|--user|--proxy-user)(?:\s+|=)?["\']?[^\s:"\'$<]{1,80}:)(?![$<\[])[^\s"\']{3,}'), r'\1' + MARK),
    (re.compile('(' + _COMMANDS + ')' + _VALUE), r'\1' + MARK),
    # NAME=value as a shell or an .env file has it, and a password alone in its line as in YAML: there a word without digits is a value too, and no code
    (re.compile(r'((?:PASSWORD|PASSWD|PASSPHRASE|SECRET|(?<!MAX_)TOKEN|(?:API|ACCESS|SECRET|PRIVATE|ENCRYPTION|SIGNING|MASTER|AUTH)_KEY(?:_BASE)?)=["\']?)(?!["\'$<{(\[`]|None\b|null\b|true\b|false\b)[^\s,;&"\'()`|]{8,}(?!\()'), r'\1' + MARK),
    (re.compile(r'(' + _EDGE + r'(?:- +)?["\']?(?:[a-z]+[_-])?(?:password|passwd)["\']?:[ \t]+)(?!(?:string|bytes|number|boolean|optional|required|unknown|undefined|missing|hidden|unchanged|disabled|enabled)\b|[\w.]*(?i:passw))[^\s,;(){}\[\]<>"\'$|&*!`]{6,}(?=[ \t\r]*(?:#[^\n]*)?$)', re.M), r'\1' + MARK),
    # the same with a capital letter or in capitals, as in a note or for docker compose, and "password=" at the edge, as in .properties and .ini
    (re.compile(r'((?:' + _EDGE + r'(?:- +)?["\']?(?:(?:[A-Z][A-Z0-9]*_)*(?:PASSWORD|PASSWD|PASSPHRASE|SECRET|(?<!MAX_)TOKEN)|(?:[A-Z][A-Za-z]+ )?Pass(?:word|wd|phrase))["\']?:[ \t]+|' + _EDGE + r'(?:[\w.-]{0,80}[._-])?(?:password|passwd|passphrase)=))(?!(?i:string|str|bytes|number|bool|boolean|optional|required|unknown|undefined|missing|hidden|unchanged|changed|disabled|enabled|incorrect|invalid|redacted|protected|encrypted|none|null|true|false|default)\b|(?:os|process|env|self|config|settings|secrets|args)\.|[\w.-]*(?i:passw)|[a-z_]+(?:\.[a-z_]+)+(?:\s|\Z))[^\s,;(){}\[\]<>"\'$|&*!`]{8,}(?=[!*&$]*[ \t\r]*(?:#[^\n]*)?$)', re.M), r'\1' + MARK),
    (re.compile(r'((?:encryption|signing)[_-]?key["\']?\s*(?:=|:|=>)\s*["\']?)(?=[^\s"\',;()]*\d)[^\s"\',;(){}$<\[]{16,}(?![(\[])', re.I), r'\1' + MARK),
    # said in a sentence. "The password is wrong" and "is base64" say no secret
    (re.compile(r'(\b[pP]ass(?:word|phrase)(?:\s+(?:for|of|to)\s[^\n.:;!?]{1,60}?)?\s+(?:is|was)(?:\s+now)?:?\s+["\'`]?)(?!base64|sha\d|md5|utf|bcrypt|argon|pbkdf|\d+-|[\[$<{(])(?=[^\s"\'`]*[A-Za-z])(?=[^\s"\'`]*(?:\d|[@#$%^&*!][^\s"\'`.,!?]))[^\s"\'`]{6,}'), r'\1' + MARK),
    # These two start at the name itself: a leading "any word characters" made long lines very slow.
    # name = value, name: value, "name": "value". Values that are code ($VAR, os.environ, a call) stay readable.
    (re.compile(r'(' + _WORD + r'["\']?\]?\s*(?:=|:|=>)\s*)(["\'])(?!\$|\{\{|<|\[secret)(?=[^"\'\n]{6,})[^"\'\n]+\2'), r'\1\2' + MARK + r'\2'),
    (re.compile(r'(' + _WORD + r'\s*[=:]\s*)(?!["\'$<{(\[]|os\.|process\.|env\.|self\.|None\b|null\b|true\b|false\b|str\b|string\b|\w+(?:\.\w+)*\()(?=\S{8,})(?=\S*[\d+/_-])(?!(?<=[=:]\s)\w+(?:\.\w+|\[\w+\])*\s+[-+*/%?&|<>]=?\s)[^\s,;&"\']+'), r'\1' + MARK),   # `token = row_id * width` is a sum and no secret
    # short names, only as a whole part of a name: DB_PW=..., smtp_pass = "..."
    (re.compile(r'((?<![A-Za-z])(?:pw|PW|Pw|pass|PASS|Pass)(?:["\']?\s*(?:=|:|=>)\s*["\']|=))(?!["\'$<{(\[]|os\.|process\.|env\.|self\.|None\b|null\b|true\b|false\b|\w+\()(?=[^\s"\']{6,})(?=[^\s"\']*\d)[^\s,;&"\']+'), r'\1' + MARK),
    (re.compile(r'(\b[A-Z][A-Z0-9_]*_(?:PASS|PW)\s*=\s*["\']?|\b[a-z]\w*_(?:pass|pw):\s+)(?!\$|\[secret|<|\{)[^\s,;&"\'()]{6,}'), r'\1' + MARK),
    (re.compile(r'(\b(?:WITH\s+(?:ENCRYPTED\s+)?PASSWORD|IDENTIFIED\s+BY(?:\s+PASSWORD)?)\s+)\'[^\'\n]{3,}\'', re.I), r"\1'" + MARK + "'"),
    (re.compile(r'(\b(?:HTTP(?:Basic|Digest|Proxy)Auth|auth\s*=\s*)\(\s*(?:"[^"\n]{0,80}"|\'[^\'\n]{0,80}\')\s*,\s*)(["\'])(?!\[secret)[^"\'\n]{3,}\2'), r'\1\2' + MARK + r'\2'),
    (re.compile(r'(\b[cC]redentials?["\']?\s*[:=]\s*["\']?[\w.@-]{1,60}:)(?=[^\s"\']*\d)(?!//)[^\s"\',;]{6,}'), r'\1' + MARK),
    (re.compile(r'(' + _EDGE + r'(?:pw|pass|PW|Pw|Pass):[ \t]+)(?=[^\s"\']*\d)(?=[^\s"\']*[A-Za-z])[^\s"\'/(){}<>]{6,}(?=[ \t\r]*$)', re.M), r'\1' + MARK),
    (re.compile(r'(<\w+\s+(?:key|name)="(?:[\w.-]*[._-])?' + _WORD + r'"\s+value=")(?!\$|\[secret|\{)[^"\n]{4,}(?=")'), r'\1' + MARK),
    (re.compile(r'(<(?:[\w.-]*[._-])?(?:' + _WORD + r'|pw|pass)>)(?!\$\{|\[secret)(?:<!\[CDATA\[[^\n]{1,400}?\]\]>|[^<\s]{4,})(?=</)'), r'\1' + MARK),
]
# A rule only runs when one of its words is in the text. This is much faster and changes no result.
_SHAPES = ('gh', 'glpat', 'xox', 'xapp', 'npm_', 'pypi-', 'hf_', 'dop_v1', 'shpat', 'sg.', 'aiza', 'ya29', 'akia', 'asia', 'aroa', 'aida', 'tskey', 'whsec', 'vc', 'gsk_', 'xai-', 'ntn_', 'secret_')
_NAMES = ('key', 'token', 'secret', 'passw', 'passphrase', 'pwd', 'credential', 'connection', 'database', 'dsn', 'cookie')
NEEDS = [('-----begin',), ('-----end',), ('sk-', 'sk_', 'pk-', 'pk_', 'rk-', 'rk_'), _SHAPES, ('gocspx-', 'dckr_', 'lin_', 'sntry', 'pplx-', 'r8_', 'figd_', 'sbp_', 'age-secret'), ('x-amz-', 'x-goog-', 'sig=', 'signature='), (':aa',), ('accountkey=', 'sharedaccesskey='), ('eyj',), ('hooks.slack', 'discord'), ('://',), ('authorization', 'x-api-key', 'x-auth-token', 'cookie'), ('bearer',),
         ('--password', '--passwd', '--passphrase', '--token', '--secret', '--api-key', '--apikey', '--auth'), ('curl',), ('mysql', 'mariadb', 'redis-cli', 'sshpass', ' login'), ('password=', 'passwd=', 'passphrase=', 'secret=', 'token=', '_key=', '_key_base='), ('password', 'passwd'), ('password', 'passwd', 'passphrase', 'secret', 'token'), ('encryption', 'signing'), ('password', 'passphrase'), _NAMES, _NAMES, ('pw', 'pass'), ('pw', 'pass'), ('password', 'identified'), ('auth',), ('credential',), ('pw', 'pass'), ('value="',), ('</',)]
assert len(NEEDS) == len(RULES)
SURE = 11   # the first rules know the shape of a secret, the others go by a name next to it
ENV_LINE = re.compile(r'^(\s*(?:export\s+)?[A-Z][A-Z0-9_]{2,}\s*=\s*)(?!["\']?[$<]).+$', re.M)
ENV_FILE = re.compile(r'(?:^|[/\s"\'=])(?:\.env(?:\.(?!example|sample|template)[\w-]+)?|\.envrc|(?!process\.|os\.)[\w-]+\.env)(?=$|[\s"\';|&)>])')

def redact(text, from_env=False, sure=False):
    """from_env: the text is the content of an .env file, so every value goes.
    sure: only what has the shape of a secret. The guesses from names, such as "cookie = ...", would break a program."""
    if not isinstance(text, str) or not text: return text
    if from_env: text = ENV_LINE.sub(r'\1' + MARK, text)
    low = text.lower()
    for (rx, sub), words in list(zip(RULES, NEEDS))[:SURE if sure else None]:
        if any(w in low for w in words): text = rx.sub(sub, text)
    return text

def redact_all(x, from_env=False):
    if isinstance(x, str): return redact(x, from_env)
    if isinstance(x, list): return [redact_all(v, from_env) for v in x]
    if isinstance(x, dict): return {redact(k): redact_all(v, from_env) for k, v in x.items()}   # a name can be a text too, such as the question before an answer
    return x

def reads_env(command_or_path): return bool(ENV_FILE.search(command_or_path or ''))
