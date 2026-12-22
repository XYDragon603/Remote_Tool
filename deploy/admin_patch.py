"""Transform the pinned Deskvia server core. Never use a mutable name as authority."""
from uuid import UUID


def patch(source, admin_id):
    uid = str(UUID(admin_id.strip()))
    if UUID(uid).version != 4:
        raise ValueError('Expected a provisioned account ID')
    anchor = '      if (pathname === "/api/account/status" && method === "GET") {'
    field = '            user_id: profile.id,'
    account = '    if (pathname.startsWith("/api/account/")) {'
    legal = 'import { serveLegal } from "./legal.mjs";'
    if source.count(anchor) != 1 or source.count(legal) != 1 or source.count(account) != 1 or 'deskviaAdminId' in source:
        raise ValueError('Unexpected core version')
    source = source.replace(legal, 'import { serveLegal, acceptedAgreements } from "./legal.mjs";')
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
      if (pathname === "/api/account/invites" && (method === "GET" || method === "POST")) {
        const auth = this._authorizeSecurityOp(request, cfg, {
          requireUnlocked: true, allowWebScope: true
        });
        if (auth.scope !== "web" || auth.userId !== deskviaAdminId) return errJson(403, ERR.FORBIDDEN);
        const list = async () => (await this.env.DB.prepare(
          "SELECT code, created_at, expires_at, used_at FROM deskvia_invites ORDER BY created_at DESC LIMIT 50").all()).results;
        if (method === "GET") return okJson(ERR.OK, { invites: await list() });
        const { parsed } = await readJsonBody(request, 256);
        validateAuthBody(parsed, ["revoke"]);
        return await this._withAuthorizedWrite(request, auth, async () => {
          if (parsed.revoke !== undefined) {
            if (typeof parsed.revoke !== "string") return errJson(400, ERR.INVALID_INPUT);
            await this.env.DB.prepare("DELETE FROM deskvia_invites WHERE code=? AND used_at IS NULL").bind(parsed.revoke).run();
            return okJson(ERR.OK, { invites: await list() });
          }
          await this.env.DB.prepare("DELETE FROM deskvia_invites WHERE used_at IS NULL AND expires_at<=?").bind(now).run();
          const open = await this.env.DB.prepare("SELECT count(*) AS n FROM deskvia_invites WHERE used_at IS NULL").first();
          if (open.n >= 20) return errJson(429, ERR.RATE_LIMITED);
          // 32 letters and digits, so a random byte maps evenly; 12 of them are 60 random bits.
          const code = Array.from(crypto.getRandomValues(new Uint8Array(12)),
            byte => "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[byte % 32]).join("");
          await this.env.DB.prepare("INSERT INTO deskvia_invites (code, created_at, expires_at) VALUES (?,?,?)")
            .bind(code, now, now + 7 * 86400000).run();
          return okJson(ERR.OK, { code, invites: await list() });
        });
      }
'''.replace('ADMIN_UUID', uid)
    # Sign-up has no session yet, so it sits before the block that serves signed-in accounts.
    signup = '''    if (pathname === "/api/account/invites" || pathname === "/api/auth/register/invite") {
      await this.env.DB.prepare(`CREATE TABLE IF NOT EXISTS deskvia_invites (
        code TEXT PRIMARY KEY, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
        used_at INTEGER, user_id TEXT)`).run();
    }
    if (pathname === "/api/auth/register/invite" && method === "POST") {
      if (!this._checkIpRate("deskvia_register:" + clientIp, 10, 15 * 60000, now).ok) return errJson(429, ERR.RATE_LIMITED);
      if (!acceptedAgreements(request.headers)) return errJson(428, ERR.AGREEMENTS_REQUIRED);
      const { parsed } = await readJsonBody(request, 2048);
      validateAuthBody(parsed, ["email", "username", "password", "invite"]);
      const username = sanitizeUsername(parsed.username);
      if (!username || username !== parsed.username) return errJson(400, ERR.INVALID_USERNAME);
      if (typeof parsed.password !== "string" || parsed.password.length < 12) return errJson(400, ERR.INVALID_PASSWORD);
      if (typeof parsed.invite !== "string") return errJson(400, ERR.OTP_INVALID);
      // Claim the code first so two people cannot use it at once; give it back if the account is not created.
      const claim = await this.env.DB.prepare(
        "UPDATE deskvia_invites SET used_at=? WHERE code=? AND used_at IS NULL AND expires_at>?").bind(now, parsed.invite, now).run();
      if (claim.meta.changes !== 1) return errJson(400, ERR.OTP_INVALID);
      let userId;
      try {
        userId = await provisionAppAccount(this.env, { email: parsed.email, username, password: parsed.password });
      } catch (error) {
        await this.env.DB.prepare("UPDATE deskvia_invites SET used_at=NULL WHERE code=?").bind(parsed.invite).run();
        if (error.message === "Email already exists") return errJson(409, ERR.EMAIL_ALREADY_REGISTERED);
        throw error;
      }
      await this.env.DB.prepare("UPDATE deskvia_invites SET user_id=? WHERE code=?").bind(userId, parsed.invite).run();
      return okJson(ERR.OK, { created: true });
    }
'''
    source = source.replace(account, signup + account)
    return source.replace(anchor, handler + anchor)


if __name__ == '__main__':
    import base64
    import gzip
    import sys
    from hashlib import sha256
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    source = (root / '.local/osmium-server/src/core.mjs').read_text(encoding='utf8')
    data = patch(source, (root / 'build/admin-id.txt').read_text()).encode()
    live = sys.argv[1] if len(sys.argv) > 1 else sha256(source.encode()).hexdigest()
    if len(live) != 64 or not live.isalnum():
        raise SystemExit('Pass the SHA-256 of the core.mjs that is live now')
    script = '''#!/bin/bash
set -eu
cd /opt/deskvia
container=deskvia-signal-1
file=server/src/core.mjs
test -f "$file" && test ! -L "$file" || { echo "Check source path"; exit 1; }
test "$(docker inspect -f '{{.State.Health.Status}}' "$container")" = healthy
echo "OLD_HASH  $file" | sha256sum -c --quiet || { echo "Unexpected live source, nothing changed"; exit 1; }
work=$(mktemp -d /opt/deskvia/admin-backup.XXXXXXXX)
cp -p "$file" "$work/original"
cp -p "$file" "$work/next"
echo "Backup: $work/original"
base64 -d <<'DATA_END' | gunzip > "$work/next"
PAYLOAD
DATA_END
echo "NEW_HASH  $work/next" | sha256sum -c --quiet
docker exec -i "$container" node --input-type=module --check < "$work/next"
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
'''
    payload = base64.encodebytes(gzip.compress(data, mtime=0)).decode().strip()
    script = script.replace('OLD_HASH', live).replace('NEW_HASH', sha256(data).hexdigest()).replace('PAYLOAD', payload)
    (root / 'build/azure-admin.sh').write_bytes(script.encode('ascii'))
