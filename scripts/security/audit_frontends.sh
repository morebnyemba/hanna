#!/usr/bin/env bash
# =============================================================================
# Triage known CVEs/GHSAs in the two frontends by how they are actually deployed.
#
#   bash scripts/security/audit_frontends.sh          # human summary
#   bash scripts/security/audit_frontends.sh --ci     # exit 1 on server-side critical/high
#
# Raw `npm audit` lists ~60 findings, most of which cannot be reached in
# production. What matters is WHERE the vulnerable code runs:
#
#   hanna-management-frontend  -> `next start` (a Node server on the internet).
#                                  Server packages are remotely exploitable.
#   whatsapp-crm-frontend      -> `vite build`, then static files behind nginx.
#                                  No Node process in production: dev-server and
#                                  build-tool CVEs (vite, rollup, shadcn, hono,
#                                  express) are NOT reachable. Only browser-side
#                                  issues (XSS, open redirect) matter.
#
# Reads package-lock.json only (nothing is installed or changed). Uses the local
# npm if present, otherwise a throwaway node:22-alpine container.
# =============================================================================
set -u
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
CI=0; [ "${1:-}" = "--ci" ] && CI=1

audit_json() {  # audit_json <dir>  -> npm audit JSON (production deps only)
  local d="$1"
  if command -v npm >/dev/null 2>&1; then
    (cd "$d" && npm audit --package-lock-only --omit=dev --json 2>/dev/null)
  elif command -v docker >/dev/null 2>&1; then
    docker run --rm -v "$d/package.json:/w/package.json:ro" -v "$d/package-lock.json:/w/package-lock.json:ro" \
      -w /w node:22-alpine npm audit --package-lock-only --omit=dev --json 2>/dev/null
  else
    echo '{"error":{"summary":"neither npm nor docker is available"}}'
  fi
}

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
audit_json "$REPO_DIR/hanna-management-frontend" >"$TMP/next.json"
audit_json "$REPO_DIR/whatsapp-crm-frontend" >"$TMP/vite.json"

python3 - "$TMP/next.json" "$TMP/vite.json" "$CI" <<'PY'
import json, re, sys

next_file, vite_file, ci = sys.argv[1], sys.argv[2], sys.argv[3] == '1'
SEV = ['critical', 'high', 'moderate', 'low', 'info']

# Packages that execute inside the `next start` server process.
SERVER_PKGS = {'next', 'react', 'react-dom', 'react-server-dom-webpack', 'sharp', 'axios',
               'form-data', 'follow-redirects', 'jwt-decode', 'zod', 'lodash'}
# Static SPA: packages whose flaws can still hurt users in the browser.
BROWSER_PKGS = {'react-router', 'react-router-dom', 'dompurify', 'axios', 'react', 'react-dom',
                'js-cookie', 'jspdf', 'lodash', 'qs'}

def load(path):
    data = json.load(open(path))
    if 'error' in data:
        print(f"  audit failed: {data['error'].get('summary', data['error'])}")
        return {}
    return data.get('vulnerabilities', {})

def bump(v):
    parts = [int(x) for x in re.findall(r'\d+', v)[:3]] + [0, 0, 0]
    return f'{parts[0]}.{parts[1]}.{parts[2] + 1}'

def min_safe(vuln):
    """Smallest version that clears every advisory listed for this package."""
    best = None
    for adv in vuln.get('via', []):
        if not isinstance(adv, dict):
            continue
        m = re.search(r'<(=?)\s*([0-9][0-9A-Za-z.\-]*)', adv.get('range', ''))
        if not m:
            continue
        v = bump(m.group(2)) if m.group(1) else re.match(r'[\d.]+', m.group(2)).group(0)
        key = tuple(int(x) for x in v.split('.')[:3])
        if best is None or key > best[0]:
            best = (key, v)
    return best[1] if best else '?'

def advisories(vuln, keyword=None):
    out = []
    for adv in vuln.get('via', []):
        if isinstance(adv, dict) and (keyword is None or re.search(keyword, adv.get('title', ''), re.I)):
            out.append(f"{adv.get('severity'):8} {adv.get('url', '').rsplit('/', 1)[-1]}  {adv.get('title')}")
    return out

server_blockers = 0

print('=' * 78)
print('hanna-management-frontend  (Next.js server, public at the root domain)')
print('=' * 78)
nv = load(next_file)
for name in sorted(nv, key=lambda n: SEV.index(nv[n]['severity'])):
    v = nv[name]
    if name not in SERVER_PKGS:
        continue
    server_blockers += v['severity'] in ('critical', 'high')
    print(f"[{v['severity'].upper():8}] {name} {v['range']}  -> upgrade to >= {min_safe(v)}")
    rce = advisories(v, r'remote code|RCE|code execution|command')
    bypass = advisories(v, r'bypass|SSRF|request forgery|smuggling')
    for line in (rce + bypass)[:12]:
        print('            ' + line)
other = [n for n in nv if n not in SERVER_PKGS]
if other:
    print(f"  (+{len(other)} lower-relevance packages: {', '.join(sorted(other))} -- client or build helpers)")
print("""
  Applies to this app specifically:
   - React2Shell (GHSA-9qr9-h5gf-34mp, CVSS 10) affected next 16.0.1, which this
     repo pinned 2025-10-30..2026-01-20. Check what the RUNNING container has:
       docker exec hanna_management_frontend_nextjs node -p "require('next/package.json').version"
   - Image-optimizer RCEs need remote/SVG/AVIF images; next.config has no
     images.remotePatterns, so exposure is low -- but upgrade anyway.
   - proxy.ts decodes the JWT without verifying it: the page gate is cosmetic.
     Data is still protected by Django, which does verify tokens.""")

print()
print('=' * 78)
print('whatsapp-crm-frontend  (static files behind nginx -- no Node in production)')
print('=' * 78)
vv = load(vite_file)
for name in sorted(vv, key=lambda n: SEV.index(vv[n]['severity'])):
    v = vv[name]
    if name in BROWSER_PKGS and v['severity'] in ('critical', 'high', 'moderate'):
        hits = advisories(v, r'XSS|cross-site|redirect|prototype|injection|CSRF')
        if hits:
            print(f"[{v['severity'].upper():8}] {name} {v['range']}  (browser-side) -> upgrade to >= {min_safe(v)}")
            for line in hits[:5]:
                print('            ' + line)
build_only = sorted(n for n in vv if n not in BROWSER_PKGS)
print(f"\n  Not reachable in production (build/dev tooling, {len(build_only)} packages):")
print('   ' + ', '.join(build_only))
print("""  These matter only on a developer machine running `vite` dev server, or in
  CI. Housekeeping: move vite, shadcn, @vitejs/* to devDependencies so they stop
  looking like runtime code.""")

print()
if server_blockers:
    print(f'RESULT: {server_blockers} critical/high issue(s) in code that runs on the internet-facing Next.js server.')
else:
    print('RESULT: no critical/high issues in server-side packages.')
sys.exit(1 if (ci and server_blockers) else 0)
PY
