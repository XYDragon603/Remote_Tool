#!/bin/bash
# Turns on what relay-setup.sh prepared. Restarts only the Deskvia signal container.
set -euo pipefail
cd /opt/deskvia
B=$(ls -d backup-*-relay | tail -1)
LIVE=/opt/libretv/Caddyfile
[ -s "$B/Caddyfile.shared" ] && [ -s Caddyfile.relay-new ]
cmp "$LIVE" "$B/Caddyfile.shared"   # stop if someone edited it since the backup
IN=$(docker inspect -f '{{range .Mounts}}{{if eq .Source "/opt/libretv/Caddyfile"}}{{.Destination}}{{end}}{{end}}' caddy)
[ -n "$IN" ]
docker exec -i caddy sh -c 'cat > /tmp/relay-check && caddy validate --adapter caddyfile --config /tmp/relay-check' < Caddyfile.relay-new 2>&1 | tail -1
cat Caddyfile.relay-new > "$LIVE"   # in place: the file is bind-mounted
if ! docker exec caddy caddy reload --adapter caddyfile --config "$IN" 2>/tmp/relay-reload.log; then
  cat "$B/Caddyfile.shared" > "$LIVE"; tail -3 /tmp/relay-reload.log; exit 1
fi
docker compose up -d --no-deps signal relay
for i in $(seq 1 45); do docker logs deskvia-relay-1 2>&1 | grep -q "Public endpoint verified" && break; sleep 1; done
docker logs --tail 8 deskvia-relay-1 2>&1
docker logs --since 60s deskvia-signal-1 2>&1 | grep -v ImageReview | tail -8
docker ps --format '{{.Names}} {{.Status}}'; docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'; free -m | head -2
