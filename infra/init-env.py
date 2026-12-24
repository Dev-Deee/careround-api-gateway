#!/usr/bin/env python3
"""Creates what is missing in the .env files (infra/.env and the nine services). Standard library and openssl only.

A value that is already set is never changed, and no value is ever printed. New values are random; the ones services
share (database login, keys) are the same everywhere. Files are created with mode 600.
"""
import os, re, secrets, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('CAREROUND_ROOT') or os.path.dirname(os.path.dirname(HERE))
SERVICES = ['auth-service', 'user-service', 'ward-service', 'patient-service', 'round-service', 'care-task-service',
            'notification-service', 'realtime-service', 'api-gateway']
LINE = re.compile(r'^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=\s*(.*?)\s*$')
OWN = {'SEED_ADMIN_PASSWORD', 'SEED_ADMIN_EMAIL', 'SEED_ADMIN_PHONE', 'ACTIVATION_BASE_URL', 'KAFKA_BOOTSTRAP_SERVERS'}


def read(path):
    if not os.path.exists(path): return {}
    with open(path) as f: return {m[1]: m[2] for m in map(LINE.match, f) if m and m[2]}


def one_line(pem):
    return '|'.join(pem.strip().splitlines())


def openssl(*args, stdin=None):
    return subprocess.run(['openssl', *args], input=stdin, capture_output=True, text=True, check=True).stdout


def generate(name, known, example):
    if name == 'DB_USERNAME': return 'postgres'
    if name.endswith('DB_PASSWORD') or name == 'NOTIFICATION_GRPC_KEY': return secrets.token_hex(32)
    if name == 'SEED_ADMIN_PASSWORD': return secrets.token_urlsafe(18) + '-7aA'
    if name == 'JWT_PRIVATE_KEY':
        if known.get('JWT_PUBLIC_KEY'): sys.exit('A JWT_PUBLIC_KEY is set, but auth-service has no JWT_PRIVATE_KEY: put the matching one in its .env')
        return one_line(openssl('genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:2048'))
    if name == 'JWT_PUBLIC_KEY': return one_line(openssl('pkey', '-pubout', stdin=known['JWT_PRIVATE_KEY'].replace('|', '\n') + '\n'))
    return example  # an address or the like: the example is right for this computer


files = [os.path.join(HERE, '.env')] + [os.path.join(ROOT, 'careround-' + s, '.env') for s in SERVICES]
known, conflicts = {}, set()
for f in files:
    if not os.path.exists(f + '.example'): sys.exit(f'{f}.example not found: the nine careround-* repositories must lie side by side (or set CAREROUND_ROOT)')
    for k, v in read(f).items():
        if k in OWN: continue
        if known.setdefault(k, v) != v: conflicts.add(k)
if conflicts: sys.exit('Different values in the .env files, nothing was changed: ' + ', '.join(sorted(conflicts)))

SECRET = {'DB_PASSWORD', 'JWT_PRIVATE_KEY', 'JWT_PUBLIC_KEY', 'SEED_ADMIN_PASSWORD', 'NOTIFICATION_GRPC_KEY',
          'PATIENT_DB_PASSWORD', 'ROUND_DB_PASSWORD', 'CARE_TASK_DB_PASSWORD'}
wrong = [f'{os.path.relpath(f, ROOT)}: {k} still has the placeholder of the example. Delete the line and run this again'
         for f in files for k, v in read(f).items() if k in SECRET and (v == 'change-me' or '<' in v)]
# Docker reads these files as they are, the services by themselves take quotes off: only a value without any means the same to both.
wrong += [f'{os.path.relpath(f, ROOT)}: {k} is in quotes. Take them off' for f in files for k, v in read(f).items() if v[0] in '"\'']
wrong += [f'infra/.env: {k} contains a $ or a #, which Docker Compose would change. Choose another one' for k, v in read(files[0]).items() if '$' in v or '#' in v]
if wrong: sys.exit('Nothing was changed.\n  ' + '\n  '.join(wrong))

for f in files:
    have = read(f)
    with open(f + '.example') as e: example = {m[1]: m[2] for m in map(LINE.match, e) if m}
    missing = sorted((k for k in example if k not in have), key=lambda k: k != 'JWT_PRIVATE_KEY')
    if not missing: continue
    new = []
    for k in missing:
        v = generate(k, known, example[k]) if k in OWN or k not in known else known[k]
        if k not in OWN: known[k] = v
        new.append(f'{k}={v}\n')
    text = open(f).read() if os.path.exists(f) else ''
    # An empty line of a copied example gives way to the value: two lines for one name are read differently by different programs.
    text = ''.join(l for l in text.splitlines(True) if not (LINE.match(l) and LINE.match(l)[1] in missing))
    if text and not text.endswith('\n'): text += '\n'
    # Next to it first, then in its place: a full disk must not cost the only copy of a key.
    target = os.path.realpath(f)
    fd = os.open(target + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    try:
        with os.fdopen(fd, 'w') as out:
            out.write(text + ''.join(new))
            out.flush()
            os.fsync(out.fileno())
        os.replace(target + '.new', target)
    except BaseException:
        os.remove(target + '.new') # git does not ignore this name
        raise
    print(f'  {os.path.relpath(f, ROOT)}: added {", ".join(missing)}')
