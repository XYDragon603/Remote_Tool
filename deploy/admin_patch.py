"""Transform the pinned Deskvia server core. Never use a mutable name as authority."""
from uuid import UUID


def patch(source, admin_id):
    uid = str(UUID(admin_id.strip()))
    if UUID(uid).version != 4:
        raise ValueError('Expected a provisioned account ID')
    anchor = '      if (pathname === "/api/account/status" && method === "GET") {'
    field = '            user_id: profile.id,'
    if source.count(anchor) != 1 or 'deskviaAdminId' in source:
        raise ValueError('Unexpected core version')
    start = source.index(anchor)
    pos = source.index(field, start)
    if pos > start + 1400:
        raise ValueError('Unexpected status response')
    source = source[:pos] + '''            can_create_accounts: auth.scope === "web" && !profile.locked && auth.userId === deskviaAdminId,
''' + source[pos:]
    handler = '''      const deskviaAdminId = "ADMIN_UUID";
      if (pathname === "/api/account/create" && method === "POST") {
        const auth = this._authorizeSecurityOp(request, cfg, {
          requireUnlocked: true, allowWebScope: true
        });
        if (auth.scope !== "web" || auth.userId !== deskviaAdminId) return errJson(403, ERR.FORBIDDEN);
        const allowance = this._checkIpRate("deskvia_create:" + auth.userId, 10, 15 * 60000, now);
        if (!allowance.ok) return errJson(429, ERR.RATE_LIMITED);
        const { parsed } = await readJsonBody(request, 2048);
        validateAuthBody(parsed, ["email", "username", "password"]);
        const username = sanitizeUsername(parsed.username);
        if (!username || username !== parsed.username) return errJson(400, ERR.INVALID_USERNAME);
        if (typeof parsed.password !== "string" || parsed.password.length < 12) return errJson(400, ERR.INVALID_PASSWORD);
        return await this._withAuthorizedWrite(request, auth, async () => {
          try {
            await provisionAppAccount(this.env, parsed);
          } catch (error) {
            if (error.message === "Email already exists") return errJson(409, ERR.EMAIL_ALREADY_REGISTERED);
            throw error;
          }
          return okJson(ERR.OK, { created: true });
        });
      }
'''.replace('ADMIN_UUID', uid)
    return source.replace(anchor, handler + anchor)


if __name__ == '__main__':
    from pathlib import Path
    from hashlib import sha256
    import inspect
    root = Path(__file__).resolve().parents[1]
    source = (root / '.local/osmium-server/src/core.mjs').read_text(encoding='utf8')
    uid = str(UUID((root / 'build/admin-id.txt').read_text().strip()))
    expected = sha256(patch(source, uid).encode()).hexdigest()
    script = '''#!/bin/sh
set -eu
cd /opt/deskvia
container=deskvia-signal-1
file=server/src/core.mjs
test -f "$file" && test ! -L "$file" || { echo "Check source path"; exit 1; }
docker inspect -f '{{.State.Health.Status}}' "$container" | grep -x healthy
work=$(mktemp -d /opt/deskvia/admin-backup.XXXXXXXX)
cp -p "$file" "$work/original"
cp -p "$file" "$work/next"
echo "Backup: $work/original"
python3 - "$work/next" <<'PY_END'
from pathlib import Path
from uuid import UUID
from hashlib import sha256
import sys
PATCH_SOURCE
target=Path(sys.argv[1])
source=target.read_text(encoding='utf8')
if sha256(source.encode()).hexdigest() != 'OLD_HASH':
    raise SystemExit("Unexpected server source, stopped before restart")
data=patch(source,'OWNER_ID').encode()
if sha256(data).hexdigest() != 'NEW_HASH':
    raise SystemExit("Patch verification failed")
target.write_bytes(data)
PY_END
docker exec -i "$container" node --input-type=module --check < "$work/next"
cmp "$file" "$work/original"
mv -f "$work/next" "$file"
if docker restart "$container" >/dev/null; then
    for i in $(seq 1 30); do
        sleep 2
        if test "$(docker inspect -f '{{.State.Health.Status}}' "$container")" = healthy &&
           docker exec "$container" sha256sum /app/src/core.mjs | grep -q '^NEW_HASH '; then
            echo DESKVIA_ADMIN_READY
            exit 0
        fi
    done
fi
echo 'Health or mount check failed. Restoring original.'
cp -p "$work/original" "$work/restore"
mv -f "$work/restore" "$file"
docker restart "$container"
exit 1
'''.replace('PATCH_SOURCE', inspect.getsource(patch)).replace('OWNER_ID', uid)
    script = script.replace('OLD_HASH', sha256(source.encode()).hexdigest()).replace('NEW_HASH', expected)
    if chr(92) in script:
        raise ValueError('Azure script must not contain backslash escapes')
    (root / 'build/azure-admin.sh').write_bytes(script.encode('ascii'))
