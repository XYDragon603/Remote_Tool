#!/bin/bash
# Adds the Osmium relay node to the Deskvia VM. Run as root on the server.
# Users reach it on the shared 443 port; Caddy forwards only the relay paths.
# GeoIP data: DB-IP Lite (https://db-ip.com), CC BY 4.0.
set -euo pipefail
umask 077
HOST=deskvia.xydragon.com
IP=48.193.43.69
cd /opt/deskvia
[ ! -e relay ] || { echo "relay already exists"; exit 1; }
B=backup-$(date -u +%Y%m%dT%H%M%SZ)-relay
mkdir "$B"
cp -a compose.yaml .env "$B/"
cp -a /opt/libretv/Caddyfile "$B/Caddyfile.shared"
IMAGE=$(docker inspect -f '{{.Config.Image}}' deskvia-signal-1)
# One-off jobs run beside the live server so they cannot exhaust its memory limit.
job() {
  docker run --rm -i --user 1000:1000 -w /app --memory 120m --memory-swap 200m --env-file .env \
    -e PUBLIC_ORIGIN=https://$HOST -e SQLITE_DB_PATH=/app/data/osmium.db \
    -v "$PWD/server:/app:ro" -v "$PWD/modules:/app/node_modules:ro" -v "$PWD/data:/app/data" \
    "$IMAGE" node --input-type=module -
}
job <<'J'
import { DatabaseSync } from "node:sqlite";
const db = new DatabaseSync("/app/data/osmium.db");
db.prepare("VACUUM INTO ?").run("/app/data/relay-backup.db");
db.close();
J
mv data/relay-backup.db "$B/osmium.db"

# GeoIP: the server refuses to start speed probes without both files.
M=$(date -u +%Y-%m)
mkdir -p data/geo relay/data relay/tls relay/src
for n in country asn; do
  curl -fsS "https://download.db-ip.com/free/dbip-$n-lite-$M.mmdb.gz" | gunzip > "data/geo/$n.mmdb"
done
printf '{"address":"%s","port":443,"ca":""}\n' "$IP" > data/control-origin.json

openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 1095 \
  -subj /CN=deskvia-relay -addext subjectAltName=DNS:deskvia-relay -addext basicConstraints=critical,CA:FALSE \
  -keyout relay/tls/privkey.pem -out relay/tls/fullchain.pem 2>/dev/null

# Every connection arrives from Caddy, so per-client limits must use the forwarded address.
python3 - <<'P'
s=open('server/OsmiumRelay/src/node.mjs').read()
def once(a,b):
    global s
    assert s.count(a)==1,a
    s=s.replace(a,b)
once('const now = Date.now();\n    const remoteIp = normalizeRemoteIp(socket.remoteAddress);',
     'const now = Date.now();\n    const remoteIp = normalizeRemoteIp(req.headers["x-real-ip"] ?? socket.remoteAddress);')
once('const maxConnectionsPerIp = 64;','const maxConnectionsPerIp = 512;')
open('relay/src/node.mjs','w').write(s)
P
chown -R 1000:1000 relay data/geo data/control-origin.json

# Register the node with a throwaway portal account (the portal listens on loopback only).
job > relay/data/node.json <<'J'
import { randomBytes } from "node:crypto";
import { openSqliteDatabase } from "/app/src/db-sqlite.mjs";
import { CommunityRelay, openCommunitySchema } from "/app/src/community-relay.mjs";
import { createContributorAccount } from "/app/src/security/contributor-accounts.mjs";
const { db } = await openSqliteDatabase(process.env);
openCommunitySchema(db);
const email = "relay@deskvia.xydragon.com";
let id = db.prepare("SELECT id FROM contributor_accounts WHERE email=?").get(email)?.id;
if (!id) id = (await createContributorAccount(db, { email, password: "Aa1!" + randomBytes(24).toString("base64url") })).account?.id;
if (!id) throw new Error("no owner");
const relay = await CommunityRelay.open(db, process.env);
const node = await relay.create(id, { name: "Jakarta", ip: "deskvia.xydragon.com", ddns: false,
  managementPort: 49382, userPort: 443, uploadLimitMbps: 100, downloadLimitMbps: 100 });
if (!node) throw new Error("node not created");
process.stdout.write(JSON.stringify(node), () => process.exit(0));
J
chown 1000:1000 relay/data/node.json

python3 - <<'P'
import json
c=json.load(open('compose.yaml'))
sig=c['services']['signal']
sig['mem_limit'],sig['memswap_limit']='200m','260m'
sig['environment'].update({
 'OSMIUM_RELAY_ENABLED':'true',
 'RELAY_CONTROL_ORIGIN_FILE':'/app/data/control-origin.json',
 'RELAY_GEO_CITY_DB':'/app/data/geo/country.mmdb',
 'RELAY_GEO_ASN_DB':'/app/data/geo/asn.mmdb',
 # Zero weights: never send user addresses to third-party lookup services.
 'RELAY_GEO_WEIGHTS_JSON':json.dumps({k:0 for k in('ip9','i5p','pconline','myipdns')}),
 'RELAY_SPEED_PROBES':json.dumps([
  {'region':'Global','isp':'Cloudflare','url':'https://speed.cloudflare.com/__down?bytes=1048576'},
  {'region':'Global','isp':'jsDelivr','url':'https://cdn.jsdelivr.net/npm/typescript@5.4.5/lib/typescript.js'}])})
c['services']['relay']={
 'image':sig['image'],'restart':'unless-stopped','working_dir':'/app',
 'command':['node','--input-type=module','-e',"import('/app/src/node.mjs').then(m => m.startNode(process.env))"],
 'user':'1000:1000','read_only':True,'tmpfs':sig['tmpfs'],'cap_drop':['ALL'],
 'security_opt':['no-new-privileges:true'],'mem_limit':'130m','memswap_limit':'170m','cpus':0.7,'pids_limit':48,
 'logging':sig['logging'],
 'environment':{'NODE_OPTIONS':'--max-old-space-size=48','RELAY_MAIN_ORIGIN':'https://deskvia.xydragon.com',
  'RELAY_CONFIG_FILE':'/app/data/node.json','RELAY_DATA_DIR':'/app/data',
  'RELAY_TLS_CERT':'/app/certs/fullchain.pem','RELAY_TLS_KEY':'/app/certs/privkey.pem'},
 'volumes':['./relay/src:/app/src:ro','./modules:/app/node_modules:ro','./relay/data:/app/data','./relay/tls:/app/certs:ro'],
 'networks':{'edge':{'aliases':['deskvia-relay']}},
 'healthcheck':{'test':['CMD','node','-e',"fetch('http://127.0.0.1:49382/health').then(r=>process.exit(r.status===204?0:1),()=>process.exit(1))"],
  'interval':'60s','timeout':'8s','retries':3,'start_period':'40s'}}
json.dump(c,open('compose.yaml','w'),indent=2)
P
docker compose config -q

DER=$(openssl x509 -in relay/tls/fullchain.pem -outform DER | base64 -w0) python3 - <<'P'
import os
p='/opt/libretv/Caddyfile'
s=open(p).read()
a='deskvia.xydragon.com {\n'
assert s.count(a)==1 and '@relay' not in s
block=f'''	@relay path /relay /relay-audio /relay-ping /community-probe/*
	handle @relay {{
		reverse_proxy https://deskvia-relay:443 {{
			header_up X-Real-IP {{remote_host}}
			stream_close_delay 10m
			transport http {{
				tls_server_name deskvia-relay
				tls_trust_pool inline {{
					trust_der {os.environ['DER']}
				}}
			}}
		}}
	}}
'''
open('/opt/deskvia/Caddyfile.relay-new','w').write(s.replace(a,a+block))
P
echo "PREPARED $B"
