#!/usr/bin/env python3
"""Creates the data the live checks need, through the gateway. Standard library only.

Creates: one ward; a day and a night shift (reused if present); hospital-default staffing rules for NURSE and
DOCTOR on both shifts; task types (MEDICATION default HIGH, nursing default HIGH, nursing default LOW); an admin
(MANAGE_SYSTEM_CONFIG, GRANT_PERMISSIONS), a doctor, a charge nurse (granted charge of the ward for the current
shift) and a second nurse, all activated; one patient in the ward with a next-of-kin.

Inputs come from the environment and from files, never from the command line, and nothing secret is printed:
  CAREROUND_ROOT    folder holding the careround-* repositories (super-admin login is read from auth's .env)
  NOTIFICATION_LOG  notification-service console log (activation links are read from it, never shown)
  SEED_STATE        output JSON with ids and the new accounts' passwords; created with mode 600. Keep it out of git.
  GATEWAY_URL       default http://localhost:8080
  SEED_ADMIN        `full` gives the admin every permission (the live checks of careround-web need that)
Every run makes a new ward, accounts and patient (suffix = run id). Shifts, staffing rules: reused when they exist.
"""
import base64, json, os, re, secrets, string, sys, time, urllib.error, urllib.request

GW = os.environ.get('GATEWAY_URL', 'http://localhost:8080').rstrip('/')
ROOT = os.environ.get('CAREROUND_ROOT') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOG = os.environ.get('NOTIFICATION_LOG')
STATE = os.environ.get('SEED_STATE')
ADMIN_MAY = ['MANAGE_SYSTEM_CONFIG', 'GRANT_PERMISSIONS']
if os.environ.get('SEED_ADMIN') == 'full':
    ADMIN_MAY += ['CREATE_USER', 'DEACTIVATE_USER', 'RESET_PASSWORD', 'ASSIGN_WARD', 'VIEW_AUDIT_LOGS']
SHIFTS = [('Morning', '07:00:00', '19:00:00'), ('Night', '19:00:00', '07:00:00')]
TASK_TYPES = [('med', 'Medication', 'HIGH', True), ('obsHigh', 'Observations', 'HIGH', False), ('obsLow', 'Wound check', 'LOW', False)]


def fail(msg):
    sys.exit(f'seed-data: {msg}')


def call(method, path, body=None, token=None, expect=(200, 201, 204), reason=None):
    req = urllib.request.Request(GW + path, method=method, data=None if body is None else json.dumps(body).encode())
    req.add_header('Content-Type', 'application/json')
    if token: req.add_header('Authorization', 'Bearer ' + token)
    if reason: req.add_header('X-Access-Reason', reason)  # an admin has no ward
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    data = json.loads(raw) if raw and raw[:1] in b'{[' else None
    if status not in expect:
        detail = data.get('message') if isinstance(data, dict) else ''
        fail(f'{method} {path} -> {status} {detail}')
    return status, data


def env_file(path):
    out = {}
    for line in open(path):
        m = re.match(r'^([A-Z][A-Z0-9_]*)=(.*)$', line.rstrip('\n'))
        if m: out[m[1]] = m[2]
    return out


def password():
    a = string.ascii_letters + string.digits
    return ''.join(secrets.choice(a) for _ in range(18)) + secrets.choice('!#%*+-_') + secrets.choice(string.digits)


def login(identifier, pw):
    for attempt in range(3):  # the gateway allows 10 logins per IP per minute
        req_status, data = call('POST', '/api/v1/auth/login', {'identifier': identifier, 'password': pw}, expect=(200, 429))
        if req_status == 200: return data['accessToken']
        time.sleep(61)
    fail('login rate-limited three times')


def activation_token(first, last, deadline=90):
    """Reads the activation link for this person from the console log; returns only the token, prints nothing."""
    pattern = re.compile(r'Welcome ' + re.escape(f'{first} {last}') + r'\. Activate your account: \S*?[?&]token=([A-Za-z0-9._~%-]+)')
    t = time.time()
    while time.time() - t < deadline:
        with open(LOG, errors='replace') as f:
            found = [m[1] for m in pattern.finditer(f.read())]
        if found: return found[-1]
        time.sleep(2)
    fail(f'no activation link for {first} {last} in the notification log after {deadline}s')


def covers(shift, now):
    start, end = shift['startTime'], shift['endTime']
    return start <= now < end if start < end else (now >= start or now < end)


def existing_or_created(token):
    return call('GET', '/api/v1/shift-definitions', token=token)[1]


def main():
    if not LOG or not os.path.isfile(LOG): fail('set NOTIFICATION_LOG to the notification-service console log')
    if not STATE: fail('set SEED_STATE to the output file (it will hold passwords: keep it out of git)')
    if os.path.exists(STATE): fail(f'{STATE} exists; remove it or choose another path')
    auth_env = env_file(os.path.join(ROOT, 'careround-auth-service', '.env'))
    run = time.strftime('%m%d%H%M%S')
    state = {'runId': run, 'gateway': GW}

    sa = login(auth_env['SEED_ADMIN_EMAIL'], auth_env['SEED_ADMIN_PASSWORD'])
    print('super-admin logged in')

    # Shifts and hospital-default staffing rules are global: reuse what exists. Ward-service accepts duplicate rules
    # and has no endpoint that lists them, so rules are created only together with a shift this run creates.
    _, existing = call('GET', '/api/v1/shift-definitions', token=sa)
    by_name = {s['name']: s for s in existing or []}
    state['shifts'] = {}
    new_shifts = []
    for name, start, end in SHIFTS:
        s = by_name.get(name)
        if not s:
            s = call('POST', '/api/v1/shift-definitions', {'name': name, 'startTime': start, 'endTime': end}, token=sa)[1]
            new_shifts.append(s['id'])
        state['shifts'][name] = s['id']
    for shift_id in new_shifts:
        for role in ('NURSE', 'DOCTOR'):
            status, _ = call('POST', '/api/v1/staffing-requirements', {'scope': 'HOSPITAL_DEFAULT', 'role': role, 'shiftId': shift_id,
                                                                        'ratio': 4 if role == 'NURSE' else 10, 'floor': 1}, token=sa, expect=(201, 409))
    print('shifts and staffing rules ready:', ', '.join(state['shifts']))
    now = time.strftime('%H:%M:%S')  # local time, as ward-service resolves shifts
    current = [x for x in existing_or_created(sa) if covers(x, now)]
    if not current: fail('no shift covers the current time')
    current_id = current[0]['id']

    _, ward = call('POST', '/api/v1/wards', {'name': f'Seed Ward {run}', 'capacity': 20}, token=sa)
    state['wardId'] = ward['publicId']

    state['taskTypes'] = {}
    for key, label, level, order in TASK_TYPES:
        _, t = call('POST', '/api/v1/task-type-definitions', {'name': f'{label} {level} {run}', 'defaultPriorityLevel': level,
                                                               'requiresDoctorOrder': order}, token=sa)
        state['taskTypes'][key] = t['id']
    print('ward and task types created')

    people = [('admin', 'Ada', 'ADMIN', None, ADMIN_MAY),
              ('doctor', 'Dayo', 'DOCTOR', 'MEDICAL_OFFICER', None),
              ('chargeNurse', 'Chioma', 'NURSE', 'STAFF_NURSE', None),
              ('nurse', 'Tunde', 'NURSE', 'STAFF_NURSE', None)]
    state['users'] = {}
    for i, (key, first, role, grade, perms) in enumerate(people):
        last = f'Seed{run}'
        body = {'firstName': first, 'lastName': last, 'email': f'seed.{key.lower()}.{run}@example.com',
                'phoneNumber': f'080{run[-6:]}{i}{secrets.randbelow(10)}', 'role': role,
                'assignedWardId': None if role == 'ADMIN' else state['wardId']}
        if grade: body.update(grade=grade, licenseNumber=f'LIC-SEED-{key.upper()}-{run}')
        if role == 'DOCTOR': body['specialization'] = 'Internal Medicine'
        if perms: body['permissions'] = perms
        _, created = call('POST', '/api/v1/auth/admin/create-user', body, token=sa)
        state['users'][key] = {'id': created['publicId'], 'email': body['email'], 'role': role, 'first': first, 'last': last}
    for key, u in state['users'].items():
        pw = password()
        call('POST', '/api/v1/auth/activate-account', {'token': activation_token(u['first'], u['last']), 'password': pw})
        u['password'] = pw
    for key, u in state['users'].items():
        # Staff are identified everywhere by the token's sub, not by the publicId create-user returns.
        claims = json.loads(base64.urlsafe_b64decode(login(u['email'], u['password']).split('.')[1] + '=='))
        u['authPublicId'], u['id'] = u['id'], claims['sub']
    print('accounts created and activated:', ', '.join(state['users']))

    _, grant = call('POST', '/api/v1/charge-assignments', {'wardId': state['wardId'], 'nurseId': state['users']['chargeNurse']['id'],
                                                           'shiftId': current_id}, token=sa)
    state['chargeAssignmentId'] = grant['id']
    # The ladder only reaches a charge nurse who is on shift: clock them in.
    call('POST', '/api/v1/attendance/clock-in', {'wardId': state['wardId'], 'staffRole': 'NURSE'},
         token=login(state['users']['chargeNurse']['email'], state['users']['chargeNurse']['password']), expect=(201, 409))

    _, patient = call('POST', '/api/v1/patients', {'firstName': 'Pat', 'lastName': f'Seed{run}', 'wardId': state['wardId'],
                                                   'bedNumber': f'S-{run[-4:]}', 'dateOfBirth': '1958-03-14', 'status': 'ADMITTED'}, token=sa)
    state['patientId'] = patient['publicId']
    _, kin = call('POST', f"/api/v1/patients/{state['patientId']}/next-of-kin",
                  {'firstName': 'Kemi', 'lastName': f'Seed{run}', 'phone': f'+234809{run[-7:]}', 'relationship': 'CHILD',
                   'languagePreference': 'en'}, token=sa, reason='Seed data for a test environment')
    state['nextOfKinId'] = (kin or {}).get('id') or (kin or {}).get('publicId')
    print('charge granted; patient and next-of-kin created')

    fd = os.open(STATE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(state, f, indent=2)
    print(f'done: run {run}, state written to {STATE} (mode 600)')


if __name__ == '__main__':
    main()
