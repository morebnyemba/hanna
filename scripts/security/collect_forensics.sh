#!/usr/bin/env bash
# =============================================================================
# Read-only evidence collection on the Docker host (the part Django can't see).
#
#   sudo bash scripts/security/collect_forensics.sh            # 60 days
#   sudo bash scripts/security/collect_forensics.sh 90         # 90 days
#   sudo bash scripts/security/collect_forensics.sh 400        # back to the
#        Dec-2025 React2Shell window, if containers were not recreated since
#
# RUN THIS BEFORE `docker compose up -d`, `down`, a rebuild or a reboot:
# recreating a container throws away its `docker logs`, which is where the
# Postgres auth failures, nginx access lines and worker send logs live.
#
# It changes nothing: no restarts, no file edits, no network calls outside the
# host. Secrets are not printed (Redis is queried with the password the redis
# container already holds; it is never echoed). Output goes to a 0700 folder
# and a .tar.gz next to it -- it contains IPs and logins, keep it private and
# never commit it.
#
# Pair it with:  docker compose exec backend python manage.py diagnose_compromise
# =============================================================================
set -u

DAYS="${1:-60}"
SINCE="${DAYS}d"
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${REPO_DIR}/forensics_reports/host_$(hostname)_$(date +%Y%m%d_%H%M%S)"
umask 077
mkdir -p "$OUT"

DB=whatsappcrm_db
REDIS=whatsappcrm_redis
NGINX=whatsappcrm_nginx
APP_CONTAINERS="whatsappcrm_backend_app whatsappcrm_celery_messaging whatsappcrm_celery_flow whatsappcrm_celery_cpu whatsappcrm_celery_beat"
ALL_CONTAINERS="$DB $REDIS $NGINX $APP_CONTAINERS whatsappcrm_email_idle_fetcher whatsappcrm_frontend_app hanna_management_frontend_nextjs"
MINER_RE='kdevtmpfsi|kinsing|xmrig|xmr-stak|minerd|cpuminer|\.x86_64|kthreaddk|solr\.sh|watchbog|sysupdate|networkservice|c3pool|moneroocean|supportxmr'

SUMMARY="$OUT/00_SUMMARY.txt"
flag() { echo "[$1] $2" | tee -a "$SUMMARY"; }
run()  { # run <file> <command...> : capture stdout+stderr, never abort
  local f="$OUT/$1"; shift
  { echo "\$ $*"; "$@"; } >"$f" 2>&1 || true
}
have() { command -v "$1" >/dev/null 2>&1; }
running() { docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -q true; }

echo "Collecting into $OUT (window ${DAYS} days)"
echo "Host forensics $(hostname) $(date -u +%FT%TZ), window ${DAYS}d" >"$SUMMARY"
[ "$(id -u)" -eq 0 ] || flag WARN "not root: auth logs, crontabs and other users' files will be incomplete"

# --- 1. Network exposure ------------------------------------------------------
run 10_listening_ports.txt ss -tulpn
run 11_docker_ps.txt docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}\t{{.CreatedAt}}'
run 12_firewall.txt sh -c 'ufw status verbose 2>/dev/null; echo; iptables -S DOCKER-USER 2>/dev/null; echo; iptables -t nat -S DOCKER 2>/dev/null'
for port in 5432 6379; do
  if ss -tln 2>/dev/null | awk '{print $4}' | grep -Eq "^(0\.0\.0\.0|\*|\[::\]):${port}$"; then
    flag RED "port ${port} is listening on ALL interfaces (Docker bypasses ufw) -- reachable from the internet unless a cloud firewall blocks it"
  fi
done

# --- 2. Postgres: who tried / got in ------------------------------------------
if running "$DB"; then
  docker logs --since "$SINCE" "$DB" >"$OUT/20_postgres_full.log" 2>&1 || true
  grep -E 'password authentication failed|no pg_hba.conf entry|role ".*" does not exist|database ".*" does not exist' \
    "$OUT/20_postgres_full.log" >"$OUT/21_postgres_auth_failures.log" || true
  fails=$(wc -l <"$OUT/21_postgres_auth_failures.log")
  grep -oE 'for user "[^"]+"|role "[^"]+"' "$OUT/21_postgres_auth_failures.log" | sort | uniq -c | sort -rn \
    >"$OUT/22_postgres_usernames_tried.txt" || true
  if [ "$fails" -gt 20 ]; then
    flag RED "Postgres: $fails failed logins in ${DAYS}d -- someone on the internet is guessing passwords on 5432 (usernames in 22_postgres_usernames_tried.txt)"
  elif [ "$fails" -gt 0 ]; then
    flag WARN "Postgres: $fails failed logins in ${DAYS}d (22_postgres_usernames_tried.txt)"
  fi
  grep -iE 'COPY .* (FROM|TO) PROGRAM|lo_export|lo_import|pg_read_file|pg_ls_dir|CREATE (OR REPLACE )?FUNCTION|DROP DATABASE|readme_to_recover|ALTER (USER|ROLE)|CREATE (USER|ROLE)|pg_sleep|base64|curl |wget ' \
    "$OUT/20_postgres_full.log" >"$OUT/23_postgres_attack_statements.log" || true
  [ -s "$OUT/23_postgres_attack_statements.log" ] && \
    flag RED "Postgres: attacker-style statements in the DB log (COPY PROGRAM / lo_export / role changes) -- see 23_postgres_attack_statements.log"
  run 24_db_container_processes.txt docker exec "$DB" ps aux
  run 25_db_container_tmp.txt docker exec "$DB" sh -c 'ls -la /tmp /var/tmp /dev/shm /var/lib/postgresql 2>&1'
  if grep -Eiq "$MINER_RE" "$OUT/24_db_container_processes.txt" "$OUT/25_db_container_tmp.txt"; then
    flag RED "Postgres container: crypto-miner/implant process or file names found -- the DB container was executed into"
  fi
else
  flag WARN "$DB is not running (logs from a recreated container are gone)"
fi

# --- 3. Redis -----------------------------------------------------------------
if running "$REDIS"; then
  docker logs --since "$SINCE" "$REDIS" >"$OUT/30_redis.log" 2>&1 || true
  # Password stays inside the container's own environment; nothing secret is echoed.
  docker exec "$REDIS" sh -c 'redis-cli -a "$REDIS_PASSWORD" --no-auth-warning CLIENT LIST' >"$OUT/31_redis_clients.txt" 2>&1 || true
  docker exec "$REDIS" sh -c 'redis-cli -a "$REDIS_PASSWORD" --no-auth-warning INFO' >"$OUT/32_redis_info.txt" 2>&1 || true
  docker exec "$REDIS" sh -c 'for p in "backup*" "crackit*" "x" "*cron*" "*ssh*" "*.sh"; do redis-cli -a "$REDIS_PASSWORD" --no-auth-warning --scan --pattern "$p"; done' \
    >"$OUT/33_redis_suspicious_keys.txt" 2>&1 || true
  grep -oE 'addr=[0-9.]+' "$OUT/31_redis_clients.txt" | cut -d= -f2 | grep -vE '^(10\.|127\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)' \
    >"$OUT/34_redis_public_clients.txt" || true
  [ -s "$OUT/34_redis_public_clients.txt" ] && flag RED "Redis: live clients from public IPs: $(sort -u "$OUT/34_redis_public_clients.txt" | tr '\n' ' ')"
  grep -vE '^\s*$|^\$|^(\(error\)|ERR|NOAUTH|WRONGPASS|AUTH failed|Could not connect|Warning)' "$OUT/33_redis_suspicious_keys.txt" | grep -q . && flag RED "Redis: implant-style keys present (33_redis_suspicious_keys.txt)"
  grep -Eiq 'NOAUTH|WRONGPASS|invalid password|-ERR' "$OUT/30_redis.log" && flag WARN "Redis: auth errors in log"
fi

# --- 4. Web: admin logins and token page views -------------------------------
if running "$NGINX"; then
  docker logs --since "$SINCE" "$NGINX" >"$OUT/40_nginx_access.log" 2>/dev/null || true
  # Successful Django admin logins answer 302; JWT logins answer 200.
  grep -E '"POST /django-admin/login/[^"]*" 302' "$OUT/40_nginx_access.log" | awk '{print $1}' | sort | uniq -c | sort -rn \
    >"$OUT/41_django_admin_login_success_by_ip.txt" || true
  grep -E '"POST /crm-api/auth/token/ [^"]*" 200' "$OUT/40_nginx_access.log" | awk '{print $1}' | sort | uniq -c | sort -rn \
    >"$OUT/42_jwt_login_success_by_ip.txt" || true
  grep -E '"(GET|POST) /django-admin/meta_integration/metaappconfig' "$OUT/40_nginx_access.log" \
    >"$OUT/43_token_admin_page_hits.log" || true
  grep -E '/crm-api/(meta|admin-panel/(notification-templates|flows))' "$OUT/40_nginx_access.log" | grep -E '"(POST|PUT|PATCH|DELETE) ' \
    >"$OUT/44_template_flow_writes.log" || true
  grep -iE '\.env|\.git/|phpunit|wp-login|/actuator|/vendor/|cgi-bin|\.\./' "$OUT/40_nginx_access.log" | awk '{print $1}' | sort | uniq -c | sort -rn | head -50 \
    >"$OUT/45_scanner_ips.txt" || true
  [ -s "$OUT/43_token_admin_page_hits.log" ] && flag WARN "Django admin MetaAppConfig page (shows the token) was opened $(wc -l <"$OUT/43_token_admin_page_hits.log") times -- check the IPs"
  [ -s "$OUT/44_template_flow_writes.log" ] && flag WARN "Writes to template/flow admin APIs: $(wc -l <"$OUT/44_template_flow_writes.log") (could carry SSTI payloads)"
fi

# --- 5. App workers: what did OUR code send? ----------------------------------
for c in $APP_CONTAINERS; do
  running "$c" || continue
  docker logs --since "$SINCE" "$c" 2>&1 | grep -E '"type": "template"|message_templates|Template Sync|graph.facebook.com/v[0-9.]+/[0-9]+/message_templates' \
    >>"$OUT/50_app_template_activity.log" || true
done
grep -oE '"template": \{"name": "[^"]+"' "$OUT/50_app_template_activity.log" 2>/dev/null | sort | uniq -c | sort -rn \
  >"$OUT/51_templates_sent_by_app.txt" || true
grep -vE 'pfungwa_|hanna_|hello_world' "$OUT/51_templates_sent_by_app.txt" 2>/dev/null | grep -q . && \
  flag RED "App logs show templates sent by THIS app that are not ours (51_templates_sent_by_app.txt) -- the app itself was abused"
grep -q 'message_templates' "$OUT/50_app_template_activity.log" 2>/dev/null && \
  flag WARN "App logs show calls to the template-CREATE endpoint (someone ran sync_meta_templates)"

for c in $ALL_CONTAINERS; do
  running "$c" || continue
  docker top "$c" -eo pid,user,pcpu,etime,args >>"$OUT/52_container_processes.txt" 2>&1 || true
  docker exec "$c" sh -c 'ls -la /tmp /var/tmp /dev/shm 2>/dev/null' >>"$OUT/53_container_tmp_dirs.txt" 2>&1 || true
done
grep -Eiq "$MINER_RE" "$OUT/52_container_processes.txt" "$OUT/53_container_tmp_dirs.txt" 2>/dev/null && \
  flag RED "Miner/implant names inside a container (52_/53_ files)"

# --- 5b. Frontends: Next.js server (React2Shell era) and filesystem drift -----
# next@16.0.1 shipped 2025-10-30..2026-01-20. CVE-2025-55182 / GHSA-9qr9-h5gf-34mp
# (unauthenticated RCE in the React flight protocol, CVSS 10) was disclosed
# 2025-12-03 and mass-exploited within hours; fixed in next 16.0.7. A container
# that was not rebuilt kept running the old image even after the repo moved on.
NEXT=hanna_management_frontend_nextjs
ver_lt() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -1)" = "$1" ]; }
if running "$NEXT"; then
  next_v=$(docker exec "$NEXT" node -p "require('next/package.json').version" 2>/dev/null | tr -d '\r')
  react_v=$(docker exec "$NEXT" node -p "require('react/package.json').version" 2>/dev/null | tr -d '\r')
  img=$(docker inspect -f '{{.Image}}' "$NEXT" 2>/dev/null)
  img_created=$(docker inspect -f '{{.Created}}' "$img" 2>/dev/null | cut -c1-19)
  started=$(docker inspect -f '{{.State.StartedAt}}' "$NEXT" 2>/dev/null | cut -c1-19)
  echo "next=$next_v react=$react_v image_built=$img_created container_started=$started" >"$OUT/55_nextjs_runtime.txt"
  if [ -n "$next_v" ] && ver_lt "$next_v" "16.0.7"; then
    flag RED "Next.js container is RUNNING next@$next_v -- still vulnerable to unauthenticated RCE (React2Shell, fixed 16.0.7). Image built $img_created"
  elif [ -n "$next_v" ] && ver_lt "$next_v" "16.4.5"; then
    flag WARN "Next.js container runs next@$next_v: React2Shell fixed, but later advisories (image-optimizer RCE, proxy bypass, SSRF) are fixed only in >=16.4.5"
  fi
  if [ -n "$img_created" ] && [ "$(printf '%s\n%s\n' "$img_created" "2026-01-20" | sort | head -1)" = "$img_created" ]; then
    flag RED "Next.js image was built $img_created, before the 2026-01-20 upgrade: it ran a React2Shell-vulnerable build during mass exploitation"
  fi
  docker logs --since "$SINCE" "$NEXT" >"$OUT/56_nextjs.log" 2>&1 || true
  grep -nE 'child_process|execSync|spawnSync|mainModule|process\.binding|/bin/(ba)?sh|wget |curl |base64 -d|chmod \+x|NEXT_REDIRECT;|"digest"' \
    "$OUT/56_nextjs.log" >"$OUT/57_nextjs_exploit_traces.log" || true
  [ -s "$OUT/57_nextjs_exploit_traces.log" ] && \
    flag RED "Next.js logs contain command-execution traces (57_nextjs_exploit_traces.log) -- likely React2Shell exploitation"
fi
# React2Shell probes are POSTs (with a Next-Action header) to Next.js page paths.
# Django/API paths are excluded; whatever is left was aimed at the Next.js app.
if [ -s "$OUT/40_nginx_access.log" ]; then
  grep -E '"POST ' "$OUT/40_nginx_access.log" \
    | grep -vE '"POST /(crm-api|django-admin|api|webhook|meta|ws|media|static|paynow|flows)/' \
    >"$OUT/58_post_to_nextjs_paths.log" || true
  awk '{print $1}' "$OUT/58_post_to_nextjs_paths.log" | sort | uniq -c | sort -rn | head -50 >"$OUT/59_post_to_nextjs_by_ip.txt"
  n=$(wc -l <"$OUT/58_post_to_nextjs_paths.log")
  [ "$n" -gt 0 ] && flag WARN "$n POST requests to non-API paths (React2Shell probe pattern) -- see 58_/59_; first: $(head -1 "$OUT/58_post_to_nextjs_paths.log" | grep -oE '\[[^]]+\]')"
fi

# Files added/changed inside each container since its image was built. Anything
# outside caches/data dirs (a dropped binary, edited code, new cron) is a red flag.
for c in $ALL_CONTAINERS; do
  running "$c" || continue
  docker diff "$c" 2>/dev/null | sed "s|^|$c |" >>"$OUT/54_container_fs_drift_all.txt" || true
done
grep -vE ' (/app/\.next/cache|/app/staticfiles|/app/mediafiles|/app/forensics_reports|/srv/www/media|/var/cache/nginx|/var/run|/run|/tmp/nginx|/var/lib/postgresql/data|/data|/root/\.(npm|cache)|/home/node/\.npm|/var/lib/nginx|/etc/letsencrypt|/var/www/letsencrypt)' \
  "$OUT/54_container_fs_drift_all.txt" 2>/dev/null \
  | grep -vE '__pycache__|\.pyc$|celerybeat-schedule|/app/[^/]+/migrations/|^[^ ]+ C /(tmp|var|var/lib|root|etc|app|usr|usr/share|home|home/node)$' \
  >"$OUT/54_container_fs_drift_suspicious.txt" || true
if grep -qE ' A /(tmp|var/tmp|dev/shm|usr|bin|sbin|etc/cron|root/\.ssh)|\.(sh|so|elf)$|'"$MINER_RE" "$OUT/54_container_fs_drift_suspicious.txt"; then
  flag RED "Executable/persistence files were added inside a container after it started (54_container_fs_drift_suspicious.txt)"
elif [ -s "$OUT/54_container_fs_drift_suspicious.txt" ]; then
  flag WARN "Unexpected file changes inside containers -- review 54_container_fs_drift_suspicious.txt"
fi

# --- 6. Host persistence and logins -------------------------------------------
run 60_top_cpu.txt sh -c 'ps aux --sort=-%cpu | head -30'
grep -Eiq "$MINER_RE" "$OUT/60_top_cpu.txt" && flag RED "Miner/implant process running on the HOST"
run 61_logins_last.txt sh -c 'last -F -n 200 2>/dev/null'
run 62_failed_logins.txt sh -c 'lastb -F -n 200 2>/dev/null'
run 63_ssh_accepted.txt sh -c "journalctl _COMM=sshd --since '${DAYS} days ago' --no-pager 2>/dev/null | grep -E 'Accepted ' || grep -hE 'Accepted ' /var/log/auth.log* 2>/dev/null"
awk '{for(i=1;i<=NF;i++) if($i=="from") print $(i+1)}' "$OUT/63_ssh_accepted.txt" | sort | uniq -c | sort -rn >"$OUT/64_ssh_accepted_by_ip.txt" || true
run 65_users.txt sh -c "awk -F: '\$3==0 || \$3>=1000 {print \$1, \$3, \$6, \$7}' /etc/passwd; echo; ls -la --time-style=full-iso /etc/passwd /etc/shadow /etc/sudoers /etc/sudoers.d 2>/dev/null"
[ "$(awk -F: '$3==0' /etc/passwd | wc -l)" -gt 1 ] && flag RED "More than one UID-0 account in /etc/passwd"
run 66_authorized_keys.txt sh -c 'for f in /root/.ssh/authorized_keys /home/*/.ssh/authorized_keys; do [ -f "$f" ] && { ls -la --time-style=full-iso "$f"; ssh-keygen -lf "$f" 2>/dev/null | sed "s/^/   /"; }; done'
run 67_cron.txt sh -c 'for u in $(cut -d: -f1 /etc/passwd); do c=$(crontab -l -u "$u" 2>/dev/null); [ -n "$c" ] && echo "## $u" && echo "$c"; done; ls -la --time-style=full-iso /etc/cron.* /var/spool/cron* 2>/dev/null; cat /etc/crontab 2>/dev/null'
grep -Eiq "curl|wget|base64|/tmp/|/dev/shm|$MINER_RE" "$OUT/67_cron.txt" && flag RED "Suspicious cron entry (download/base64//tmp) -- see 67_cron.txt"
run 68_systemd_timers_units.txt sh -c 'systemctl list-timers --all --no-pager 2>/dev/null; echo; find /etc/systemd/system /lib/systemd/system -name "*.service" -newermt "'"$DAYS"' days ago" -ls 2>/dev/null'
run 69_recent_tmp_files.txt sh -c "find /tmp /var/tmp /dev/shm -xdev -type f -newermt '${DAYS} days ago' -ls 2>/dev/null | head -200"
run 70_recent_binaries.txt sh -c "find /usr/bin /usr/sbin /usr/local/bin /etc/ld.so.preload -xdev -newermt '${DAYS} days ago' -ls 2>/dev/null | head -100"
[ -s /etc/ld.so.preload ] && flag RED "/etc/ld.so.preload exists -- classic rootkit hook"

# --- 7. Deployed code tampering -----------------------------------------------
run 80_git_state.txt sh -c "cd '$REPO_DIR' && git log -5 --format='%h %ad %an %s' --date=iso && echo && git status --porcelain && echo && git diff --stat"
if (cd "$REPO_DIR" && git status --porcelain | grep -vE '^\?\? (forensics_reports/|.*/migrations/)' | grep -q .); then
  flag WARN "Deployed checkout has local modifications -- review 80_git_state.txt for tampered code"
fi

# --- done ---------------------------------------------------------------------
grep -q '^\[RED\]' "$SUMMARY" || flag OK "No red flags from host-side checks (absence of evidence is not proof: logs may have rotated)"
tar -czf "${OUT}.tar.gz" -C "$(dirname "$OUT")" "$(basename "$OUT")" 2>/dev/null
chmod 600 "${OUT}.tar.gz" 2>/dev/null
echo
echo "================ SUMMARY ================"
cat "$SUMMARY"
echo "========================================="
echo "Evidence folder : $OUT"
echo "Archive         : ${OUT}.tar.gz   (private: contains IPs and logins)"
