"""Run against a disposable loopback server. Requires npm ci in build/account-test."""
import contextlib, json, os, secrets, shutil, subprocess, sys, tempfile, time, urllib.request, urllib.error
from pathlib import Path
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'deploy'))
from admin_patch import patch

base = 'http://127.0.0.1:34821'
headers = {'X-Client-Version':'1.4.0.0','X-Osmium-Client-Scope':'web','Content-Type':'application/json'}
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def api(path, body=None, token=None, expected=0):
    req=urllib.request.Request(base+path, data=None if body is None else json.dumps(body).encode(),
        headers={**headers,**({'X-LToken':token} if token else {})})
    try: response=opener.open(req,timeout=8)
    except urllib.error.HTTPError as e: response=e
    with response:
        payload=json.load(response)
        print(path,response.status,payload.get('code'))
        assert payload.get('code') in (expected if isinstance(expected,tuple) else (expected,)),path
        return payload.get('data') or {}
def login(user,device):
    return api('/api/auth/login',dict(email=user['email'],password=user['password'],device_id=device,
        device_name='Deskvia QA',os_version='Web'))['ltoken']
@contextlib.contextmanager
def server(folder,env,public):
    log=folder/'test.log'
    with log.open('w') as out:
        p=subprocess.Popen(['node','src/server.mjs'],cwd=folder,env=dict(env,
            OSMIUM_REGISTRATION_ENABLED=str(public).lower()),stdout=out,stderr=out)
        try:
            for _ in range(80):
                if p.poll() is not None: raise RuntimeError('server stopped')
                if 'Listening on' in log.read_text(errors='ignore'): break
                time.sleep(.2)
            else: raise RuntimeError('startup timeout')
            assert p.poll() is None
            yield
        except Exception:
            for line in log.read_text(errors='ignore').splitlines()[-20:]:
                if 'Error' in line or 'failed' in line: print(line[:180])
            raise
        finally:
            if p.poll() is None: p.terminate()
            p.wait(timeout=10)
def run(d):
    src=root/'.local/osmium-server/src'
    shutil.copytree(src,d/'src')
    for name in ['package.json','package-lock.json']:
        shutil.copyfile(src.parent/name,d/name)
    env={k:os.environ[k] for k in ['PATH','SYSTEMROOT','TEMP','TMP','USERPROFILE'] if k in os.environ}
    env.update(REDIS_ENABLED='false',HOST='127.0.0.1',PORT='34821',PUBLIC_ORIGIN='https://qa.invalid',CONTRIBUTOR_PORT='34822',
        CONTRIBUTOR_ORIGIN='https://contributor.invalid',ADMIN_ORIGIN='https://admin.invalid',
        ADMIN_HOST='127.0.0.1',ADMIN_PORT='34823',APP_SECRET=secrets.token_hex(32),
        SQLITE_DB_PATH=str(d/'qa.sqlite'),OSMIUM_CAPTCHA_ENABLED='false',
        OSMIUM_EMAIL_VERIFICATION_ENABLED='false',OSMIUM_EMAIL_CODES_ENABLED='false')
    admin=dict(email='owner@example.invalid',username='OwnerQA',password=secrets.token_hex(14))
    friend=dict(email='friend@example.invalid',username='FriendQA',password=secrets.token_hex(14))
    register='/api/auth/register/confirm'
    create='/api/account/create'
    status='/api/account/status'
    with server(d,env,True):
        legal=api('/api/legal')
        headers.update({'X-Osmium-Terms':legal['terms'],'X-Osmium-Privacy':legal['privacy']})
        api(register,dict(**admin,device_id='731254193',device_name='QA',os_version='Web'))
        token=login(admin,'731254193')
        uid=api(status,token=token)['user_id']
        api(create,{},expected=(1013,2001,2010))
    core=d/'src/core.mjs'
    core.write_bytes(patch(core.read_text(encoding='utf8'),uid).encode())
    with server(d,env,False):
        api(register,{},expected=2001)
        token=login(admin,'731254193')
        assert api(status,token=token)['can_create_accounts']
        api(create,friend,expected=(2010,2001,2002))
        api(create,dict(**friend,role='admin'),token,1001)
        api(create,dict(friend,password='short'),token,1005)
        api(create,dict(friend,email='bad'),token,1004)
        assert api(create,friend,token)['created']
        api(create,friend,token,2003)
        regular=login(friend,'854221920')
        assert not api(status,token=regular)['can_create_accounts']
        api(create,admin,regular,2001)
        api('/api/account/devices',token=regular)
        api('/api/auth/logout',{},regular)
        api('/api/auth/logout',{},token)
        api(create,friend,token,(2001,2010,2002))
        print('PASS isolated registration, creation, sign-in, permissions, duplicate, logout')
        if '--browser' in sys.argv:
            from accounts_ui import check
            check(root,base,admin,friend)
with tempfile.TemporaryDirectory(dir=root/'build/account-test') as folder:
    run(Path(folder))

