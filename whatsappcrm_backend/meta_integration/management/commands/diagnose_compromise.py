"""
Read-only forensic sweep: who created the unknown WhatsApp templates, and how?

    docker compose exec backend python manage.py diagnose_compromise
    docker compose exec backend python manage.py diagnose_compromise --days 90
    docker compose exec backend python manage.py diagnose_compromise --skip-meta

It gathers evidence for four competing explanations instead of assuming one:

  H1  The Meta access token was stolen and used from outside this app.
  H2  This application was abused (rogue admin, injected template, SSTI).
  H3  The database / Redis were reached directly from the internet.
  H4  The Meta Business account itself has extra people/apps/partners.

Everything here only READS. It creates, edits and deletes nothing -- not on
Meta, not in Postgres, not in Redis -- and it never prints or writes a secret
(the access token is shown only as a short SHA-256 fingerprint).

Reports are written to ./forensics_reports/<timestamp>/ (mode 0700). Because
the backend directory is bind-mounted, they appear on the host under
whatsappcrm_backend/forensics_reports/. That folder is gitignored: the reports
contain customer phone prefixes and staff accounts, never commit them.
"""
import argparse
import csv
import hashlib
import importlib
import ipaddress
import json
import os
import pkgutil
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone as dt_timezone

import requests
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection
from django.utils import timezone

OK, WARN, BAD, INFO = 'OK', 'WARN', 'RED', '--'

# Every template this codebase has ever pushed carries this footer
# (flows/management/commands/sync_meta_templates.py). A template without it
# was not created by sync_meta_templates.
OUR_FOOTER = 'Confidential message for recipient only.'

# Base names (no 'hanna_'/'pfungwa_' prefix, no _vX_YY suffix) that have ever
# been defined in this repository's template loaders/seeders, recovered from
# git history. Used to recognise our own stale templates on Meta.
HISTORIC_BASE_NAMES = {
    'admin_24h_window_reminder', 'admin_order_and_install_created',
    'assessment_status_updated', 'customer_invoice_confirmation',
    'human_handover_flow', 'invoice_processed_successfully',
    'job_card_created_successfully', 'message_send_failure',
    'new_custom_furniture_installation_request', 'new_installation_request',
    'new_loan_application', 'new_online_order_placed', 'new_order_created',
    'new_placeholder_order_created', 'new_site_assessment_request',
    'new_solar_cleaning_request', 'new_starlink_installation_request',
    'new_warranty_claim_submitted', 'order_payment_status_updated',
    'warranty_claim_status_updated', 'sla_alert', 'solar_alert_notification',
    'order_confirmation', 'payment_received', 'payment_reminder',
    'order_dispatched', 'solar_package_purchased', 'installation_scheduled',
    'installation_complete', 'installation_request_new',
    'technician_job_assigned', 'technician_job_reminder', 'payout_approved',
    'payout_paid', 'warranty_registered', 'warranty_expiring',
    'warranty_claim_approved', 'service_request_received', 'job_card_created',
    'job_card_completed', 'human_handover_required', 'low_stock_alert',
    'branch_order_received', 'retailer_commission_earned',
    'system_offline_alert', 'system_back_online', 'portal_access_granted',
    'password_reset',
}
OUR_PREFIX_RE = re.compile(r'^(pfungwa_|hanna_)')
VERSION_SUFFIX_RE = re.compile(r'_v\d+_\d+$')

# Jinja server-side-template-injection markers. Legitimate flow configs and
# customer messages essentially never contain these.
SSTI_RE = re.compile(
    r'(__class__|__globals__|__builtins__|__subclasses__|__init__|__mro__|'
    r'__import__|\bcycler\b|\blipsum\b|\bjoiner\b|\bnamespace\b|popen|'
    r'subprocess|\bos\.system|request\.application|config\.items|'
    r'\{%\s*(import|include|from)\b)',
    re.IGNORECASE,
)
SSTI_SQL_REGEX = (
    r'(__class__|__globals__|__builtins__|__subclasses__|__init__|__mro__|'
    r'__import__|cycler|lipsum|popen|subprocess|os\.system|request\.application)'
)

SUSPICIOUS_REDIS_KEYS = ['backup*', 'crackit*', 'x', 'cron*', '*ssh*', '*.sh', '*xmr*', '*miner*']
URL_RE = re.compile(r'https?://[^\s"\'<>)]+', re.IGNORECASE)


def positive_int(value):
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(f'must be a whole number, got {value!r}')
    if n < 1:
        raise argparse.ArgumentTypeError(f'must be at least 1, got {n}')
    return n


def is_public_ip(addr):
    if not addr:
        return False
    try:
        ip = ipaddress.ip_address(str(addr).split('/')[0])
    except ValueError:
        return False
    return not (ip.is_private or ip.is_loopback or ip.is_link_local)


def mask_phone(number):
    s = str(number or '')
    return s[:4] + '*' * max(len(s) - 6, 0) + s[-2:] if len(s) > 6 else s


def fingerprint(secret):
    if not secret:
        return '<empty>'
    return f"sha256:{hashlib.sha256(secret.encode()).hexdigest()[:12]} (len {len(secret)})"


def base_name(name):
    return OUR_PREFIX_RE.sub('', VERSION_SUFFIX_RE.sub('', name or ''))


def norm_text(text):
    return re.sub(r'\s+', ' ', (text or '')).strip()


def url_domains(text):
    out = set()
    for u in URL_RE.findall(text or ''):
        m = re.match(r'https?://([^/:?#]+)', u, re.I)
        if m and '{' not in m.group(1):
            out.add(m.group(1).lower().rstrip('.'))
    return out


PUBLIC_SUFFIXES = {'com', 'org', 'net', 'co', 'io', 'zw', 'co.zw', 'org.zw', 'ac.zw', 'co.uk', 'co.za'}
# Deliberately excludes URL shorteners (goo.gl, bit.ly, ...): phishing kits rely on them.
ALWAYS_ALLOWED_DOMAINS = {'wa.me', 'whatsapp.com', 'facebook.com', 'google.com', 'maps.google.com',
                          'paynow.co.zw', 'localhost'}


class Command(BaseCommand):
    help = 'Read-only forensic sweep for WABA template abuse and server compromise.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=positive_int, default=60,
                            help='How far back to look in local logs/DB (default 60).')
        parser.add_argument('--skip-meta', action='store_true',
                            help='Do not call the Meta Graph API (e.g. token already revoked).')
        parser.add_argument('--out', default='forensics_reports',
                            help='Output base directory (default ./forensics_reports).')

    # ------------------------------------------------------------------ output
    def _emit(self, text, style=None):
        self.report_lines.append(text)
        self.stdout.write(style(text) if style else text)

    def _section(self, title):
        self._emit('')
        self._emit(f'=== {title} ===', self.style.MIGRATE_HEADING)

    def _line(self, status, text, hypothesis=None):
        style = {OK: self.style.SUCCESS, WARN: self.style.WARNING,
                 BAD: self.style.ERROR, INFO: None}[status]
        self._emit(f'  [{status:4}] {text}', style)
        if hypothesis and status in (WARN, BAD):
            self.evidence[hypothesis].append((status, text))

    def _write_csv(self, filename, rows, fieldnames):
        path = os.path.join(self.out_dir, filename)
        with open(path, 'w', newline='', encoding='utf-8') as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction='ignore')
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        self._line(INFO, f'wrote {path} ({len(rows)} rows)')

    # -------------------------------------------------------------------- main
    def handle(self, *args, **options):
        self.days = options['days']
        self.since = timezone.now() - timedelta(days=self.days)
        self.report_lines = []
        self.evidence = defaultdict(list)
        self.findings = {}
        self.configs = []
        self.meta_templates = []
        self.token_app_id = None
        self.cfg = None
        self.our_phone_ids, self.our_waba_ids = set(), set()
        self.meta_foreign_names = set()
        self._load_code_definitions()

        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        self.out_dir = os.path.join(options['out'], stamp)
        os.makedirs(self.out_dir, mode=0o700, exist_ok=True)
        os.chmod(self.out_dir, 0o700)

        self._emit(f'Compromise diagnostics -- local window: last {self.days} days '
                   f'(since {self.since:%Y-%m-%d %H:%M} UTC)', self.style.MIGRATE_HEADING)
        self._emit('Read-only. Nothing is created, changed or deleted anywhere.')

        sections = [
            ('Local Meta configuration', self.check_local_config),
        ]
        if not options['skip_meta']:
            sections += [
                ('Meta: access token identity', self.check_meta_token),
                ('Meta: WABA, phone numbers, subscribed apps, people', self.check_meta_waba),
                ('Meta: message templates (ours vs foreign)', self.check_meta_templates),
                ('Meta: WhatsApp Flows / forms (ours vs foreign)', self.check_meta_flows),
                ('Meta: messages sent per day vs what this app sent', self.check_meta_analytics),
            ]
        sections += [
            ('Webhook evidence: template lifecycle events', self.check_template_webhooks),
            ('Webhook evidence: delivery statuses for messages this app never sent', self.check_orphan_statuses),
            ('Webhook evidence: unknown phone numbers / unusual event types', self.check_webhook_anomalies),
            ('Database: template, flow and WhatsApp-Flow rows vs what the code defines', self.check_db_inventory),
            ('This app: did WE send any foreign template?', self.check_app_sends),
            ('This app: staff accounts, logins and admin changes', self.check_accounts),
            ('This app: template-injection (SSTI) payloads', self.check_ssti),
            ('Postgres: roles, live connections, access rules, planted objects', self.check_postgres),
            ('Redis: connected clients and planted keys', self.check_redis),
        ]
        for title, fn in sections:
            self._section(title)
            try:
                fn()
            except Exception as exc:  # one broken section must not hide the rest
                self._line(WARN, f'section crashed: {type(exc).__name__}: {exc}')

        self.print_verdict()

        with open(os.path.join(self.out_dir, 'report.txt'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(self.report_lines) + '\n')
        with open(os.path.join(self.out_dir, 'findings.json'), 'w', encoding='utf-8') as fh:
            json.dump({'generated_at': timezone.now().isoformat(), 'window_days': self.days,
                       'evidence': self.evidence, 'findings': self.findings},
                      fh, indent=2, default=str)
        self.stdout.write(self.style.SUCCESS(f'\nReports saved in {os.path.abspath(self.out_dir)}'))

    # ------------------------------------------------------------ Graph helper
    def _graph(self, path, params=None, cfg=None):
        """GET a Graph API path, following pagination. Returns (items|dict, error)."""
        cfg = cfg or self.cfg
        if cfg is None or not cfg.access_token:
            return None, 'no MetaAppConfig with an access token'
        url = f'https://graph.facebook.com/{cfg.api_version}/{path.lstrip("/")}'
        headers = {'Authorization': f'Bearer {cfg.access_token}'}
        items, first, pages = [], True, 0
        while url and pages < 50:
            try:
                resp = requests.get(url, headers=headers, params=params if first else None, timeout=30)
                body = resp.json()
            except Exception as exc:
                return None, f'{type(exc).__name__}: {exc}'
            if 'error' in body:
                err = body['error']
                return None, f"{err.get('code')}/{err.get('error_subcode')}: {err.get('message')}"
            if 'data' not in body or not isinstance(body['data'], list):
                return body, None
            items.extend(body['data'])
            url = (body.get('paging') or {}).get('next')
            first, pages = False, pages + 1
        return items, None

    def _graph_fields(self, path, field_sets, cfg=None):
        """Try progressively smaller field lists (unknown fields make Graph reject the call)."""
        last_err = None
        for fields in field_sets:
            data, err = self._graph(path, {'fields': fields, 'limit': 100}, cfg)
            if err is None:
                return data, None
            last_err = err
        return None, last_err

    # ------------------------------------------------------- code inventory
    def _load_code_definitions(self):
        """What the repository itself defines: the yardstick for 'did we create this?'."""
        self.code_templates = defaultdict(set)   # name -> {normalised bodies}
        self.code_flow_names, self.code_waflow_names = set(), set()
        self.code_flow_template_refs = set()   # template names the repo's own flow definitions send
        self.broken_definition_files = []
        code_domains = set()
        for mod in ('flows.definitions.load_notification_templates',
                    'flows.management.commands.load_notification_templates',
                    'notifications.management.commands.seed_notification_templates'):
            try:
                m = importlib.import_module(mod)
            except Exception:
                continue
            for t in getattr(m, 'NOTIFICATION_TEMPLATES', []) or []:
                body = t.get('message_body') or t.get('body') or ''
                self.code_templates[t['name']].add(norm_text(body))
                code_domains |= url_domains(body)
        try:
            import flows.definitions as defs
            for info in pkgutil.iter_modules(defs.__path__):
                try:
                    m = importlib.import_module(f'flows.definitions.{info.name}')
                except Exception as exc:
                    # A definition file that does not import (syntax error, `null`) still
                    # names its flows; read them from source so they are not reported as rogue.
                    self.broken_definition_files.append(f'{info.name}.py ({type(exc).__name__})')
                    try:
                        src = open(os.path.join(defs.__path__[0], f'{info.name}.py'), encoding='utf-8').read()
                    except OSError:
                        continue
                    for attr, name in re.findall(r'^([A-Z_]+)\s*=\s*\{\s*["\']name["\']\s*:\s*["\']([^"\']+)', src, re.M):
                        (self.code_waflow_names if attr.endswith('_METADATA') else self.code_flow_names).add(name)
                    for block in re.findall(r'^[A-Z_]+_METADATA\s*=\s*\{(.*?)^\}', src, re.M | re.S):
                        self.code_waflow_names |= set(re.findall(r'["\']friendly_name["\']\s*:\s*["\']([^"\']+)', block))
                    self.code_flow_template_refs |= set(re.findall(r'["\']template_name["\']\s*:\s*["\']([^"\'{]+)', src))
                    code_domains |= url_domains(src)
                    continue
                for attr, val in vars(m).items():
                    if not (attr.isupper() and isinstance(val, dict) and isinstance(val.get('name'), str)):
                        continue
                    if attr.endswith('_METADATA'):
                        self.code_waflow_names.add(val['name'])
                        if isinstance(val.get('friendly_name'), str):
                            self.code_waflow_names.add(val['friendly_name'])
                    elif 'steps' in val:
                        self.code_flow_names.add(val['name'])
                        dumped = json.dumps(val, default=str)
                        self.code_flow_template_refs |= set(
                            re.findall(r'"template_name":\s*"([^"{]+)"', dumped))
                        self.code_flow_template_refs |= set(
                            re.findall(r'"template":\s*\{[^{}]*?"name":\s*"([^"{]+)"', dumped))
                    code_domains |= url_domains(json.dumps(val, default=str))
        except Exception:
            pass
        self.code_template_bases = {base_name(n) for n in self.code_templates}

        hosts = set(getattr(settings, 'ALLOWED_HOSTS', []) or [])
        for origin in (getattr(settings, 'CSRF_TRUSTED_ORIGINS', []) or []) + \
                      (getattr(settings, 'CORS_ALLOWED_ORIGINS', []) or []):
            hosts |= url_domains(origin)
        allowed = set(ALWAYS_ALLOWED_DOMAINS) | code_domains
        for h in hosts:
            h = h.lstrip('.').lower()
            if not h or h == '*' or re.match(r'^[\d.:]+$', h):
                continue
            labels = h.split('.')
            for i in range(len(labels) - 1):  # host and its parents, but never a bare public suffix
                parent = '.'.join(labels[i:])
                if parent not in PUBLIC_SUFFIXES:
                    allowed.add(parent)
        self.allowed_domains = allowed

    def _is_our_template_name(self, name):
        b = base_name(name)
        return bool(name) and (name in self.code_templates or b in self.code_template_bases
                               or b in HISTORIC_BASE_NAMES)

    def _foreign_domains(self, text):
        return sorted(d for d in url_domains(text)
                      if not any(d == a or d.endswith('.' + a) for a in self.allowed_domains))

    def _admin_history(self, model_name, object_id):
        from django.contrib.admin.models import LogEntry
        entries = (LogEntry.objects.filter(content_type__model=model_name, object_id=str(object_id))
                   .select_related('user').order_by('action_time'))
        flags = {1: 'ADD', 2: 'CHANGE', 3: 'DELETE'}
        return '; '.join(f"{e.action_time:%Y-%m-%d %H:%M} {e.user.username} {flags.get(e.action_flag)}"
                         for e in entries) or 'none (not changed via Django admin; REST API/DB edits leave no entry)'

    # --------------------------------------------------------------- sections
    def check_local_config(self):
        from meta_integration.models import MetaAppConfig
        self.configs = list(MetaAppConfig.objects.all().order_by('-is_active', 'id'))
        if not self.configs:
            self._line(BAD, 'No MetaAppConfig rows at all.')
            return
        self.cfg = next((c for c in self.configs if c.is_active), self.configs[0])
        self.our_phone_ids = {c.phone_number_id for c in self.configs if c.phone_number_id}
        self.our_waba_ids = {c.waba_id for c in self.configs if c.waba_id}
        rows = []
        for c in self.configs:
            changed_recently = c.updated_at and c.updated_at >= self.since
            self._line(WARN if changed_recently else INFO,
                       f"config '{c.name}' active={c.is_active} waba={c.waba_id} phone_id={c.phone_number_id} "
                       f"api={c.api_version} token={fingerprint(c.access_token)} "
                       f"created={c.created_at:%Y-%m-%d} updated={c.updated_at:%Y-%m-%d %H:%M}",
                       'H2' if changed_recently else None)
            rows.append({'name': c.name, 'active': c.is_active, 'waba_id': c.waba_id,
                         'phone_number_id': c.phone_number_id, 'token_fingerprint': fingerprint(c.access_token),
                         'created_at': c.created_at, 'updated_at': c.updated_at})
        self.findings['configs'] = rows
        self._line(WARN, 'The access token is stored in plain text in Postgres (meta_integration_metaappconfig) '
                         'and is visible in Django admin -- anyone with DB or superuser access could copy it.', 'H3')

    def check_meta_token(self):
        data, err = self._graph('debug_token', {'input_token': self.cfg.access_token})
        if err:
            self._line(WARN, f'debug_token failed ({err}). If you already revoked the token, put the NEW one in '
                             'MetaAppConfig and re-run; the Meta-side evidence is still there.')
            return
        d = data.get('data', {})
        self.token_app_id = d.get('app_id')

        def ts(v):
            return datetime.fromtimestamp(v, dt_timezone.utc).strftime('%Y-%m-%d %H:%M') if v else 'never'
        self._line(INFO, f"valid={d.get('is_valid')} type={d.get('type')} app='{d.get('application')}' "
                         f"app_id={d.get('app_id')} user_id={d.get('user_id')}")
        self._line(INFO, f"issued={ts(d.get('issued_at'))} expires={ts(d.get('expires_at'))}")
        self._line(INFO, f"scopes={', '.join(d.get('scopes', []))}")
        for g in d.get('granular_scopes', []):
            targets = g.get('target_ids') or ['(all)']
            foreign = [t for t in targets if t != '(all)' and t not in self.our_waba_ids]
            self._line(INFO, f"  {g.get('scope')}: {', '.join(targets)}")
            if g.get('scope', '').startswith('whatsapp') and foreign:
                self._line(INFO, f'  note: token also reaches non-configured assets {foreign}')
        if not d.get('expires_at'):
            self._line(WARN, 'Token never expires (system-user token): if it leaked, it works until revoked.', 'H1')
        self.findings['token'] = {k: d.get(k) for k in
                                  ('app_id', 'application', 'type', 'user_id', 'is_valid', 'issued_at',
                                   'expires_at', 'scopes')}

    def check_meta_waba(self):
        waba = self.cfg.waba_id
        info, err = self._graph_fields(waba, [
            'id,name,currency,timezone_id,message_template_namespace,account_review_status,'
            'business_verification_status,owner_business_info,on_behalf_of_business_info,ownership_type',
            'id,name,owner_business_info,on_behalf_of_business_info',
            'id,name',
        ])
        business_id = None
        if err:
            self._line(WARN, f'WABA lookup failed: {err}')
        else:
            owner = info.get('owner_business_info') or {}
            obo = info.get('on_behalf_of_business_info') or {}
            business_id = owner.get('id')
            self._line(INFO, f"WABA '{info.get('name')}' ({info.get('id')}) owner business="
                             f"{owner.get('name')} ({owner.get('id')}) review={info.get('account_review_status')}")
            if obo and obo.get('id') != owner.get('id'):
                self._line(WARN, f"WABA is operated on behalf of another business: {obo}", 'H4')
            self.findings['waba'] = info

        phones, err = self._graph_fields(f'{waba}/phone_numbers', [
            'id,display_phone_number,verified_name,quality_rating,code_verification_status,'
            'name_status,platform_type,last_onboarded_time,throughput',
            'id,display_phone_number,verified_name,quality_rating',
        ])
        if err:
            self._line(WARN, f'phone_numbers failed: {err}')
        else:
            for p in phones:
                ours = p.get('id') in self.our_phone_ids
                self._line(INFO if ours else BAD,
                           f"phone {p.get('display_phone_number')} '{p.get('verified_name')}' id={p.get('id')} "
                           f"quality={p.get('quality_rating')} onboarded={p.get('last_onboarded_time', '?')}"
                           + ('' if ours else '  <-- NOT in any MetaAppConfig: someone added this number'),
                           None if ours else 'H4')
            self.findings['phone_numbers'] = phones

        apps, err = self._graph(f'{waba}/subscribed_apps')
        if err:
            self._line(WARN, f'subscribed_apps failed: {err}')
        else:
            for a in apps:
                app = a.get('whatsapp_business_api_data', a)
                ours = self.token_app_id and str(app.get('id')) == str(self.token_app_id)
                self._line(INFO if ours else WARN,
                           f"subscribed app '{app.get('name')}' id={app.get('id')}"
                           + ('' if ours else '  <-- not the app your token belongs to: verify you own it'),
                           None if ours else 'H4')
            self.findings['subscribed_apps'] = apps

        if business_id:
            users, err = self._graph(f'{waba}/assigned_users', {'business': business_id, 'fields': 'id,name,tasks'})
            if err:
                self._line(INFO, f'assigned_users not readable with this token ({err}) -- check in Business Settings.')
            else:
                for u in users:
                    self._line(INFO, f"WABA user '{u.get('name')}' id={u.get('id')} tasks={u.get('tasks')}")
                self.findings['waba_assigned_users'] = users
            sys_users, err = self._graph(f'{business_id}/system_users', {'fields': 'id,name,role'})
            if err:
                self._line(INFO, f'system_users not readable ({err}) -- check Business Settings > System users.')
            else:
                for u in sys_users:
                    self._line(INFO, f"system user '{u.get('name')}' id={u.get('id')} role={u.get('role')}")
                self.findings['system_users'] = sys_users
        self._line(INFO, 'Also check by hand: Business Settings > Partners, People, System users, Apps, '
                         'and Security Center / activity log for who created the templates.')

    def check_meta_templates(self):
        from notifications.models import NotificationTemplate
        db_rows = list(NotificationTemplate.objects.values('name', 'meta_template_id'))
        db_ids = {str(r['meta_template_id']) for r in db_rows if r['meta_template_id']}

        templates, err = self._graph_fields(f'{self.cfg.waba_id}/message_templates', [
            'id,name,language,status,category,components,quality_score,rejected_reason',
            'id,name,language,status,category,components',
        ])
        if err:
            self._line(BAD, f'Could not list templates: {err}')
            return

        rows, foreign = [], []
        for t in templates:
            comps = t.get('components') or []
            footer = next((c.get('text') for c in comps if c.get('type') == 'FOOTER'), '')
            body = next((c.get('text') for c in comps if c.get('type') == 'BODY'), '') or ''
            urls = []
            for c in comps:
                if c.get('type') == 'BUTTONS':
                    urls += [b.get('url') for b in c.get('buttons', []) if b.get('url')]
            urls += URL_RE.findall(body)
            name = t.get('name', '')
            known = self._is_our_template_name(name)
            if name == 'hello_world' or name.startswith('sample_'):
                origin = 'meta_sample'
            elif known and (footer == OUR_FOOTER or str(t.get('id')) in db_ids):
                origin = 'ours'
            elif known:
                origin = 'ours_no_footer'
            elif footer == OUR_FOOTER or str(t.get('id')) in db_ids:
                # Our sync built it, but no code ever defined that name: someone put the
                # row into NotificationTemplate (admin, API, DB) and a sync pushed it.
                origin = 'PUSHED_BY_OUR_SYNC_NOT_IN_CODE'
            else:
                origin = 'FOREIGN'
            row = {'origin': origin, 'name': name, 'language': t.get('language'), 'status': t.get('status'),
                   'category': t.get('category'), 'id': t.get('id'),
                   'quality': json.dumps(t.get('quality_score')) if t.get('quality_score') else '',
                   'has_our_footer': footer == OUR_FOOTER, 'urls': ' '.join(urls),
                   'body_preview': body[:160].replace('\n', ' ')}
            rows.append(row)
            if origin in ('FOREIGN', 'PUSHED_BY_OUR_SYNC_NOT_IN_CODE'):
                foreign.append(row)

        self.meta_templates = rows
        self.meta_foreign_names = {r['name'] for r in foreign}
        for r in rows:
            if r['origin'] == 'PUSHED_BY_OUR_SYNC_NOT_IN_CODE':
                self._line(BAD, f"'{r['name']}' carries our footer but no code defines it -> injected into the "
                                f"DB and pushed by sync_meta_templates", 'H2')
        counts = Counter(r['origin'] for r in rows)
        self._line(INFO, f"{len(rows)} templates on WABA: " + ', '.join(f'{k}={v}' for k, v in counts.most_common()))
        self._write_csv('meta_templates.csv', rows, list(rows[0].keys()) if rows else ['name'])

        if not foreign:
            self._line(OK, 'No foreign templates found: everything matches this codebase or Meta samples.')
            return
        n_ext = sum(1 for r in foreign if r['origin'] == 'FOREIGN')
        if n_ext:
            self._line(BAD, f'{n_ext} FOREIGN templates (no footer, unknown name) -- created outside this code.', 'H1')
        prefixes = Counter((re.match(r'^([a-z]+)_', r['name']) or re.match(r'^(\w{0,4})', r['name'])).group(1)
                           for r in foreign)
        self._line(INFO, 'by prefix: ' + ', '.join(f'{p}_*={n}' for p, n in prefixes.most_common(10)))
        self._line(INFO, 'by language: ' + ', '.join(f'{k}={v}' for k, v in
                                                       Counter(r['language'] for r in foreign).most_common()))
        self._line(INFO, 'by status: ' + ', '.join(f'{k}={v}' for k, v in
                                                     Counter(r['status'] for r in foreign).most_common()))
        domains = Counter()
        for r in foreign:
            for u in r['urls'].split():
                m = re.match(r'https?://([^/]+)', u)
                if m:
                    domains[m.group(1).lower()] += 1
        if domains:
            self._line(BAD, 'phishing link domains in foreign templates: '
                       + ', '.join(f'{d} ({n})' for d, n in domains.most_common(15)), 'H1')
        self.findings['foreign_templates'] = {'count': len(foreign), 'prefixes': prefixes,
                                              'domains': domains, 'names': [r['name'] for r in foreign]}

    def check_meta_analytics(self):
        from conversations.models import Message
        end = int(timezone.now().timestamp())
        start = int((timezone.now() - timedelta(days=min(self.days, 90))).timestamp())
        data, err = self._graph(self.cfg.waba_id,
                                {'fields': f'analytics.start({start}).end({end}).granularity(DAY)'})
        if err:
            self._line(WARN, f'analytics not available: {err}')
            return
        points = (data.get('analytics') or {}).get('data_points', [])
        meta_by_day = Counter()
        for p in points:
            day = datetime.fromtimestamp(p['start'], dt_timezone.utc).date()
            meta_by_day[day] += int(p.get('sent', 0))
        ours_by_day = Counter()
        qs = Message.objects.filter(direction='out', timestamp__gte=datetime.fromtimestamp(start, dt_timezone.utc),
                                    wamid__isnull=False).exclude(wamid='').values_list('timestamp', flat=True)
        for ts_ in qs.iterator():
            ours_by_day[ts_.astimezone(dt_timezone.utc).date()] += 1
        rows, suspicious = [], 0
        for day in sorted(set(meta_by_day) | set(ours_by_day)):
            m, o = meta_by_day[day], ours_by_day[day]
            gap = m - o
            flag = gap > max(20, o * 0.2)
            suspicious += flag
            rows.append({'day': day, 'meta_sent': m, 'app_sent': o, 'unexplained': gap, 'flag': flag})
            if flag:
                self._line(BAD, f'{day}: Meta counted {m} sent, this app sent {o} -> {gap} sent by someone else', 'H1')
        self._write_csv('daily_sent_meta_vs_app.csv', rows, ['day', 'meta_sent', 'app_sent', 'unexplained', 'flag'])
        if not suspicious:
            self._line(OK, 'Meta send volume matches what this app sent (no external sending through your numbers).')

    def check_meta_flows(self):
        flows_, err = self._graph_fields(f'{self.cfg.waba_id}/flows', ['id,name,status,categories,updated_at',
                                                                       'id,name,status'])
        if err:
            self._line(WARN, f'Could not list WhatsApp Flows: {err}')
            return
        from flows.models import WhatsAppFlow
        db_ids = set(WhatsAppFlow.objects.exclude(flow_id__isnull=True).values_list('flow_id', flat=True))
        foreign, old_versions = [], 0
        for f in flows_:
            name = f.get('name', '')
            stripped = re.sub(r'_v\d+[._]\d+$', '', name)  # _v1_04 and the pre-Nov-2025 _v1.02 form
            ours = str(f.get('id')) in db_ids or stripped in self.code_waflow_names or name in self.code_waflow_names
            if not ours:
                foreign.append(f)
            elif f.get('status') == 'DEPRECATED' and str(f.get('id')) not in db_ids:
                old_versions += 1
                continue  # an older version of one of ours, retired by sync_whatsapp_flows
            self._line(INFO if ours else BAD,
                       f"flow '{name}' id={f.get('id')} status={f.get('status')} categories={f.get('categories')} "
                       f"updated={f.get('updated_at', '?')}" + ('' if ours else '  <-- not defined in this codebase'),
                       None if ours else 'H1')
        if old_versions:
            self._line(INFO, f'{old_versions} deprecated older versions of our own flows (expected after re-syncs).')
        if not flows_:
            self._line(INFO, 'No WhatsApp Flows on the WABA.')
        elif not foreign:
            self._line(OK, f'All {len(flows_)} WhatsApp Flows match this codebase.')
        else:
            self._line(INFO, 'Foreign Flows are forms -- phishing kits use them to harvest card/login details.')

    def check_db_inventory(self):
        """Every template/flow row in OUR database, compared by name AND content with the repo."""
        from flows.models import Flow, FlowStep, WhatsAppFlow
        from notifications.models import NotificationTemplate
        self._line(INFO, f'code defines {len(self.code_templates)} notification templates, '
                         f'{len(self.code_flow_names)} bot flows, {len(self.code_waflow_names)} WhatsApp Flows; '
                         f'allowed link domains: {", ".join(sorted(self.allowed_domains)[:12])}'
                         + (' ...' if len(self.allowed_domains) > 12 else ''))

        for broken in self.broken_definition_files:
            self._line(WARN, f'flows/definitions/{broken} does not import -- its flows cannot be loaded or '
                             'synced (names were read from source for this check)')

        # --- NotificationTemplate: what sync_meta_templates pushes to Meta -------------
        rows, counts = [], Counter()
        for t in NotificationTemplate.objects.all().order_by('created_at'):
            body = t.message_body or ''
            buttons = json.dumps(t.buttons or [], default=str)
            if t.name in self.code_templates:
                status = 'matches_code' if norm_text(body) in self.code_templates[t.name] else 'EDITED'
            elif self._is_our_template_name(t.name):
                status = 'legacy_name'
            else:
                status = 'NOT_IN_CODE'
            bad_domains = self._foreign_domains(body + ' ' + buttons)
            ssti = bool(SSTI_RE.search(body))
            counts[status] += 1
            row = {'status': status, 'name': t.name, 'created_at': t.created_at, 'updated_at': t.updated_at,
                   'sync_status': t.sync_status, 'meta_template_id': t.meta_template_id,
                   'foreign_link_domains': ' '.join(bad_domains), 'ssti_marker': ssti,
                   'admin_history': self._admin_history('notificationtemplate', t.pk),
                   'body_preview': norm_text(body)[:200]}
            rows.append(row)
            pending = t.sync_status != 'disabled' and not t.meta_template_id
            if status == 'NOT_IN_CODE' or bad_domains or ssti:
                why = []
                if status == 'NOT_IN_CODE':
                    why.append('no code defines this name')
                if bad_domains:
                    why.append(f'links to {", ".join(bad_domains)}')
                if ssti:
                    why.append('contains a Jinja injection payload')
                self._line(BAD, f"NotificationTemplate '{t.name}' (created {t.created_at:%Y-%m-%d %H:%M}, "
                                f"updated {t.updated_at:%Y-%m-%d %H:%M}): {'; '.join(why)}"
                                + ('  [NOT YET ON META: next sync_meta_templates would publish it]' if pending else
                                   f'  [on Meta as id {t.meta_template_id}]' if t.meta_template_id else ''), 'H2')
                self._line(INFO, f"    admin history: {row['admin_history']}  body: {row['body_preview'][:120]!r}")
            elif status == 'EDITED':
                self._line(WARN, f"NotificationTemplate '{t.name}' body differs from the repo definition "
                                 f"(updated {t.updated_at:%Y-%m-%d %H:%M}, admin history: {row['admin_history']})",
                           'H2')
        self._line(INFO, 'NotificationTemplate rows: ' + (', '.join(f'{k}={v}' for k, v in counts.most_common())
                                                          or 'none'))
        if rows:
            self._write_csv('db_notification_templates.csv', rows, list(rows[0].keys()))
        if not any(r['status'] in ('NOT_IN_CODE', 'EDITED') or r['foreign_link_domains'] or r['ssti_marker']
                   for r in rows):
            self._line(OK, 'Every NotificationTemplate row is defined in the repo with unmodified content.')

        # --- Templates referenced from bot flow steps -----------------------------------
        refs = []
        for step in FlowStep.objects.select_related('flow'):
            cfg = step.config or {}
            names = []
            tpl = cfg.get('template') if isinstance(cfg, dict) else None
            if isinstance(tpl, dict) and tpl.get('name'):
                names.append(tpl['name'])
            for action in (cfg.get('actions_to_run') or []) if isinstance(cfg, dict) else []:
                params = (action or {}).get('params_template') or {}
                if isinstance(params, dict) and params.get('template_name'):
                    names.append(params['template_name'])
            for n in names:
                if '{' in str(n):
                    continue  # resolved at runtime
                if not self._is_our_template_name(n) and VERSION_SUFFIX_RE.sub('', n) not in self.code_templates:
                    refs.append((step, n))
            bad_domains = self._foreign_domains(json.dumps(cfg, default=str))
            if bad_domains:
                self._line(WARN, f"flow step {step.flow.name}/{step.name} links to {', '.join(bad_domains)} "
                                 f"(updated {step.updated_at:%Y-%m-%d %H:%M})", 'H2')
        for step, n in refs:
            if n in self.code_flow_template_refs:
                self._line(WARN, f"repo bug, not an attack: flow step {step.flow.name}/{step.name} sends template "
                                 f"'{n}', which the repo's own flow definition references but no template "
                                 f"definition provides (typo?) -- these notifications silently fail")
            else:
                self._line(BAD, f"flow step {step.flow.name}/{step.name} sends template '{n}' that no code defines "
                                f"(updated {step.updated_at:%Y-%m-%d %H:%M})", 'H2')
        if not refs:
            self._line(OK, 'Flow steps only reference templates defined in the repo.')

        # --- Bot flows and WhatsApp Flows -------------------------------------------------
        unknown_flows = Flow.objects.exclude(name__in=self.code_flow_names)
        for f in unknown_flows:
            self._line(WARN, f"bot flow '{f.name}' active={f.is_active} is not in flows/definitions "
                             f"(created {f.created_at:%Y-%m-%d}, updated {f.updated_at:%Y-%m-%d %H:%M}) -- "
                             f"fine if built in the bot builder, otherwise investigate", 'H2')
        if not unknown_flows.exists():
            self._line(OK, 'Every bot flow in the DB is defined in flows/definitions.')
        for wf in WhatsAppFlow.objects.all():
            known = wf.name in self.code_waflow_names
            bad_domains = self._foreign_domains(json.dumps(wf.flow_json or {}, default=str))
            if not known or bad_domains:
                self._line(BAD, f"WhatsAppFlow '{wf.name}' flow_id={wf.flow_id} sync={wf.sync_status}: "
                                + ('not defined in code' if not known else '')
                                + (f" links to {', '.join(bad_domains)}" if bad_domains else ''), 'H2')

    def check_template_webhooks(self):
        from meta_integration.models import WebhookEventLog
        known_names = {r['name'] for r in self.meta_templates if r['origin'] != 'FOREIGN'}
        events = WebhookEventLog.objects.filter(event_type='template_status').order_by('received_at')
        rows = []
        for e in events.iterator():
            p = e.payload or {}
            name = p.get('message_template_name', '')
            foreign = bool(name) and name not in known_names and not self._is_our_template_name(name) \
                and not name.startswith(('sample_', 'hello_world'))
            rows.append({'received_at': e.received_at, 'template': name, 'event': p.get('event'),
                         'language': p.get('message_template_language'), 'reason': p.get('reason'),
                         'template_id': p.get('message_template_id'), 'foreign': foreign})
        if not rows:
            self._line(INFO, 'No template_status webhooks stored (template status webhooks may not be subscribed).')
            return
        foreign_rows = [r for r in rows if r['foreign']]
        self._write_csv('template_status_events.csv', rows, list(rows[0].keys()))
        if foreign_rows:
            first, last = foreign_rows[0]['received_at'], foreign_rows[-1]['received_at']
            self._line(BAD, f'{len(foreign_rows)} lifecycle events for foreign templates, first seen '
                            f'{first:%Y-%m-%d %H:%M} UTC, last {last:%Y-%m-%d %H:%M} UTC  <-- incident timeline', 'H1')
            per_day = Counter(r['received_at'].date() for r in foreign_rows)
            self._line(INFO, 'per day: ' + ', '.join(f'{d}={n}' for d, n in sorted(per_day.items())[-15:]))
            self.findings['foreign_template_first_seen'] = first
        else:
            self._line(OK, f'{len(rows)} template events, none for foreign template names.')

    def check_orphan_statuses(self):
        from conversations.models import Message
        from meta_integration.models import WebhookEventLog
        events = list(WebhookEventLog.objects.filter(event_type='message_status', received_at__gte=self.since)
                      .values('received_at', 'payload', 'phone_number_id_received'))
        if not events:
            self._line(INFO, 'No status webhooks in window.')
            return
        wamids = {(e['payload'] or {}).get('id') for e in events} - {None}
        known = set()
        wl = list(wamids)
        for i in range(0, len(wl), 1000):
            known.update(Message.objects.filter(wamid__in=wl[i:i + 1000], direction='out')
                         .values_list('wamid', flat=True))
        orphans = [e for e in events if (e['payload'] or {}).get('id') not in known]
        orphan_msgs = {(e['payload'] or {}).get('id') for e in orphans}
        self._line(INFO, f'{len(events)} status events for {len(wamids)} messages; '
                         f'{len(orphan_msgs)} messages have no record in this app.')
        if not orphans:
            self._line(OK, 'Every delivered message was sent by this app.')
            return
        prefixes, per_day, rows = Counter(), Counter(), []
        for e in orphans:
            p = e['payload'] or {}
            rcpt = str(p.get('recipient_id', ''))
            prefixes[rcpt[:2]] += 1
            per_day[e['received_at'].date()] += 1
            rows.append({'received_at': e['received_at'], 'wamid': p.get('id'), 'status': p.get('status'),
                         'recipient_masked': mask_phone(rcpt),
                         'pricing_category': (p.get('pricing') or {}).get('category'),
                         'origin_type': ((p.get('conversation') or {}).get('origin') or {}).get('type'),
                         'phone_number_id': e['phone_number_id_received']})
        severity = BAD if len(orphan_msgs) > 20 else WARN
        self._line(severity, f'{len(orphan_msgs)} messages delivered through your number(s) that this app never sent '
                             '(sent with your token from somewhere else)', 'H1')
        self._line(INFO, 'recipient country-code prefixes: ' + ', '.join(
            f'+{k}..={v}' for k, v in prefixes.most_common(10)) + '   (+39 = Italy)')
        self._line(INFO, 'per day (latest): ' + ', '.join(f'{d}={n}' for d, n in sorted(per_day.items())[-15:]))
        self._line(INFO, 'caveat: messages deleted from this app also look orphaned; trust large/foreign clusters.')
        self._write_csv('orphan_statuses.csv', rows, list(rows[0].keys()))

    def check_webhook_anomalies(self):
        from django.db.models import Count
        from meta_integration.models import WebhookEventLog
        qs = WebhookEventLog.objects.filter(received_at__gte=self.since)
        types = qs.values('event_type').annotate(n=Count('id')).order_by('-n')
        self._line(INFO, 'event types: ' + ', '.join(f"{t['event_type']}={t['n']}" for t in types))
        noteworthy = {'security', 'account_update', 'phone_number_name_update', 'phone_number_quality_update',
                      'account_alerts', 'business_capability_update', 'account_review_update',
                      'message_template_quality_update', 'template_category_update'}
        for e in qs.filter(event_type__in=noteworthy).order_by('received_at')[:40]:
            self._line(WARN, f"{e.received_at:%Y-%m-%d %H:%M} {e.event_type}: "
                             f"{json.dumps(e.payload, default=str)[:220]}", 'H4')
        unknown = (qs.exclude(phone_number_id_received__isnull=True).exclude(phone_number_id_received='')
                   .exclude(phone_number_id_received__in=self.our_phone_ids)
                   .values('phone_number_id_received', 'event_type').annotate(n=Count('id')))
        for u in unknown:
            self._line(BAD, f"webhooks for phone_number_id {u['phone_number_id_received']} "
                            f"({u['event_type']} x{u['n']}) which is not in your config", 'H4')
        if not unknown:
            self._line(OK, 'All webhooks came for your configured phone number(s).')

    def check_app_sends(self):
        from conversations.models import Broadcast, Message

        def is_foreign(name):
            return bool(name) and (name in self.meta_foreign_names or not self._is_our_template_name(name))

        sent = Counter()
        for payload in (Message.objects.filter(direction='out', message_type='template', timestamp__gte=self.since)
                        .values_list('content_payload', flat=True).iterator()):
            name = (payload or {}).get('name') or ((payload or {}).get('template') or {}).get('name')
            sent[name] += 1
        self._line(INFO, f'template messages sent by this app in window: {sum(sent.values())} '
                         f'({len(sent)} distinct templates)')
        bad = {n: c for n, c in sent.items() if is_foreign(n)}
        for n, c in bad.items():
            self._line(BAD, f"this app itself sent foreign template '{n}' x{c} -> the APP was abused", 'H2')
        if not bad:
            self._line(OK, 'This app never sent a foreign template (abuse happened outside the app).')

        for b in Broadcast.objects.filter(created_at__gte=self.since).select_related('created_by'):
            foreign = is_foreign(b.template_name)
            self._line(BAD if foreign else INFO,
                       f"broadcast '{b.name}' template={b.template_name} by={getattr(b.created_by, 'username', None)} "
                       f"at={b.created_at:%Y-%m-%d %H:%M} recipients={b.total_recipients}",
                       'H2' if foreign else None)

    def check_accounts(self):
        from django.contrib.admin.models import LogEntry
        from django.contrib.auth import get_user_model
        User = get_user_model()
        rows = []
        for u in User.objects.filter(is_staff=True).order_by('date_joined'):
            new = u.date_joined >= self.since
            rows.append({'id': u.id, 'username': u.username, 'email': u.email, 'superuser': u.is_superuser,
                         'active': u.is_active, 'date_joined': u.date_joined, 'last_login': u.last_login})
            last = f'{u.last_login:%Y-%m-%d %H:%M}' if u.last_login else 'never'
            self._line(WARN if new else INFO,
                       f"staff '{u.username}' superuser={u.is_superuser} active={u.is_active} "
                       f"joined={u.date_joined:%Y-%m-%d} last_login={last}"
                       + ('  <-- created inside the window' if new else ''),
                       'H2' if new else None)
        self._write_csv('staff_users.csv', rows, ['id', 'username', 'email', 'superuser', 'active',
                                                  'date_joined', 'last_login'])
        self._line(INFO, f'all users created in window: {User.objects.filter(date_joined__gte=self.since).count()}')

        try:
            from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
            logins = Counter()
            for uname, created in (OutstandingToken.objects.filter(created_at__gte=self.since, user__is_staff=True)
                                   .values_list('user__username', 'created_at')):
                logins[(uname, created.date())] += 1
            per_user = Counter()
            for (uname, _), n in logins.items():
                per_user[uname] += n
            self._line(INFO, 'staff JWT logins in window: ' +
                       (', '.join(f'{u}={n}' for u, n in per_user.most_common()) or 'none'))
            self._line(INFO, 'note: a JWT forged with a leaked SECRET_KEY leaves NO record here.')
        except Exception as exc:
            self._line(INFO, f'JWT login history unavailable: {exc}')

        sensitive = {'metaappconfig', 'user', 'group', 'permission', 'flow', 'flowstep',
                     'notificationtemplate', 'broadcast', 'whatsappflow'}
        rows = []
        for le in (LogEntry.objects.filter(action_time__gte=self.since).select_related('user', 'content_type')
                   .order_by('action_time')):
            model = le.content_type.model if le.content_type else '?'
            if model not in sensitive:
                continue
            action = {1: 'ADD', 2: 'CHANGE', 3: 'DELETE'}.get(le.action_flag, le.action_flag)
            rows.append({'time': le.action_time, 'user': le.user.username, 'model': model, 'action': action,
                         'object': le.object_repr, 'change': le.get_change_message()})
            self._line(WARN if model in ('metaappconfig', 'user', 'group', 'permission') else INFO,
                       f"{le.action_time:%Y-%m-%d %H:%M} {le.user.username} {action} {model} "
                       f"'{le.object_repr}' {le.get_change_message()[:80]}",
                       'H2' if model in ('metaappconfig', 'user', 'group', 'permission') else None)
        if rows:
            self._write_csv('admin_log.csv', rows, list(rows[0].keys()))
        else:
            self._line(INFO, 'No Django-admin changes to sensitive models in window '
                             '(changes made through the REST admin API are not recorded there).')

    def check_ssti(self):
        from conversations.models import Contact, Message
        from flows.models import ContactFlowState, FlowStep
        from notifications.models import NotificationTemplate
        hits = []
        for step in FlowStep.objects.select_related('flow'):
            text = json.dumps(step.config, default=str)
            m = SSTI_RE.search(text)
            if m:
                hits.append(('flow_step', f'{step.flow.name}/{step.name}', step.updated_at, m.group(0)))
        for t in NotificationTemplate.objects.all():
            m = SSTI_RE.search(t.message_body or '')
            if m:
                hits.append(('notification_template', t.name, t.updated_at, m.group(0)))
        for c in Contact.objects.filter(name__regex=r'(\{\{|\{%|__)'):
            hits.append(('contact_name', mask_phone(c.whatsapp_id), c.last_seen, (c.name or '')[:60]))
        for msg in (Message.objects.filter(direction='in', timestamp__gte=self.since,
                                           text_content__iregex=SSTI_SQL_REGEX)
                    .select_related('contact')[:200]):
            hits.append(('inbound_message', mask_phone(msg.contact.whatsapp_id), msg.timestamp,
                         (msg.text_content or '')[:80]))
        for st in ContactFlowState.objects.select_related('contact'):
            m = SSTI_RE.search(json.dumps(st.flow_context_data, default=str))
            if m:
                hits.append(('flow_context', mask_phone(st.contact.whatsapp_id), st.last_updated_at, m.group(0)))
        if not hits:
            self._line(OK, 'No Jinja injection payloads found in flows, templates, contact names or messages.')
            return
        for kind, ref, when, sample in hits[:50]:
            self._line(BAD if kind in ('flow_step', 'notification_template') else WARN,
                       f'{kind} {ref} @ {when:%Y-%m-%d %H:%M}: {sample!r}', 'H2')
        self._write_csv('ssti_hits.csv', [dict(zip(('kind', 'ref', 'when', 'sample'), h)) for h in hits],
                        ['kind', 'ref', 'when', 'sample'])

    def check_postgres(self):
        from django.apps import apps
        with connection.cursor() as cur:
            def q(sql):
                cur.execute(sql)
                return cur.fetchall()

            q_one = lambda sql: q(sql)[0]  # noqa: E731
            version, user, db = q_one('SELECT version(), current_user, current_database()')
            is_super = q_one('SELECT rolsuper FROM pg_roles WHERE rolname = current_user')[0]
            self._line(INFO, f'{version.split(",")[0]} user={user} db={db} superuser={is_super}')
            if is_super:
                self._line(WARN, f"App role '{user}' is a SUPERUSER: anyone with its password can run shell commands "
                                 "in the DB container (COPY ... FROM PROGRAM).", 'H3')

            for name, setting in q("SELECT name, setting FROM pg_settings WHERE name IN "
                                   "('listen_addresses','log_connections','logging_collector',"
                                   "'password_encryption','ssl','log_statement')"):
                self._line(INFO, f'{name} = {setting}')

            try:
                for line, typ, dbs, users, addr, auth in q(
                        'SELECT line_number, type, database, user_name, address, auth_method FROM pg_hba_file_rules'):
                    open_ = typ.startswith('host') and (addr in (None, 'all', '0.0.0.0', '::') or addr == 'samenet')
                    self._line(WARN if open_ else INFO,
                               f'pg_hba line {line}: {typ} db={dbs} user={users} from={addr or "all"} auth={auth}',
                               'H3' if open_ else None)
            except Exception as exc:
                self._line(INFO, f'pg_hba_file_rules unreadable: {exc}')

            roles = q("SELECT rolname, rolsuper, rolcanlogin, rolcreaterole, rolvaliduntil FROM pg_roles "
                      "WHERE rolname !~ '^pg_'")
            for rolname, sup, login, createrole, until in roles:
                unexpected = rolname not in (user, 'postgres')
                self._line(BAD if unexpected and (sup or login) else INFO,
                           f'role {rolname} super={sup} login={login} createrole={createrole} valid_until={until}'
                           + ('  <-- unexpected role' if unexpected else ''), 'H3' if unexpected else None)

            conns = q("SELECT usename, client_addr::text, application_name, backend_start, state "
                      "FROM pg_stat_activity WHERE client_addr IS NOT NULL")
            public = [c for c in conns if is_public_ip(c[1])]
            self._line(INFO, f'{len(conns)} live client connections; sources: '
                       + ', '.join(sorted({str(c[1]).split("/")[0] for c in conns})))
            for c in public:
                self._line(BAD, f'LIVE connection from public IP {c[1]} user={c[0]} app={c[2]} since={c[3]}', 'H3')

            other_dbs = [r[0] for r in q("SELECT datname FROM pg_database WHERE datname NOT IN "
                                         "('postgres','template0','template1', current_database())")]
            for d in other_dbs:
                self._line(BAD if re.search(r'readme|recover|warning|bitcoin|pay', d, re.I) else WARN,
                           f"extra database '{d}' (ransom notes are often stored as a database)", 'H3')

            django_tables = {m._meta.db_table for m in apps.get_models(include_auto_created=True)}
            django_tables |= {'django_migrations'}
            extra = [(s, t) for s, t in q("SELECT schemaname, tablename FROM pg_tables WHERE schemaname NOT IN "
                                          "('pg_catalog','information_schema')")
                     if not (s == 'public' and t in django_tables)]
            for s, t in extra:
                self._line(BAD if re.search(r'readme|recover|warning|cmd|exec|shell|bitcoin', t, re.I) else WARN,
                           f'table {s}.{t} is not defined by any Django model', 'H3')
            if not extra:
                self._line(OK, 'Every table belongs to a Django model (no planted tables/ransom notes).')

            funcs = q("SELECT n.nspname, p.proname, l.lanname FROM pg_proc p "
                      "JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang "
                      "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
                      "AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e')")
            for ns, fn, lang in funcs:
                self._line(BAD if lang in ('c', 'plpythonu', 'plpython3u', 'plperlu') else WARN,
                           f'user-defined function {ns}.{fn} language={lang}', 'H3')
            if not funcs:
                self._line(OK, 'No user-defined functions (Django creates none).')

            for ext, ver in q('SELECT extname, extversion FROM pg_extension'):
                self._line(INFO if ext == 'plpgsql' else WARN, f'extension {ext} {ver}',
                           None if ext == 'plpgsql' else 'H3')
            los = q_one('SELECT count(*) FROM pg_largeobject_metadata')[0]
            self._line(BAD if los else OK, f'{los} large objects (Django uses none; attackers use lo_export to '
                                           'drop binaries)', 'H3' if los else None)

    def check_redis(self):
        import redis as redis_lib
        url = getattr(settings, 'CELERY_BROKER_URL', None) or os.getenv('REDIS_URL')
        if not url or not url.startswith('redis'):
            self._line(INFO, 'No Redis URL configured.')
            return
        r = redis_lib.from_url(url, socket_timeout=5)
        info = r.info()
        self._line(INFO, f"redis {info.get('redis_version')} uptime={info.get('uptime_in_days')}d "
                         f"connections_received={info.get('total_connections_received')} "
                         f"rejected={info.get('rejected_connections')}")
        try:
            clients = r.client_list()
            addrs = Counter(c.get('addr', '').rsplit(':', 1)[0] for c in clients)
            self._line(INFO, 'client sources: ' + ', '.join(f'{a} x{n}' for a, n in addrs.most_common()))
            for a in addrs:
                if is_public_ip(a):
                    self._line(BAD, f'LIVE Redis client from public IP {a}', 'H3')
        except Exception as exc:
            self._line(INFO, f'CLIENT LIST unavailable: {exc}')
        found = []
        for pattern in SUSPICIOUS_REDIS_KEYS:
            for key in r.scan_iter(match=pattern, count=1000):
                found.append(key.decode(errors='replace'))
                if len(found) > 50:
                    break
        for k in found:
            self._line(BAD, f"suspicious Redis key '{k}' (classic cron/ssh-key implant pattern)", 'H3')
        if not found:
            self._line(OK, 'No implant-style Redis keys (backup*, crackit, x, ...).')

    # ----------------------------------------------------------------- verdict
    def print_verdict(self):
        self._section('VERDICT -- evidence per hypothesis')
        labels = {
            'H1': 'Token used from OUTSIDE this app (stolen token)',
            'H2': 'This APPLICATION was abused (admin/templates/SSTI)',
            'H3': 'Database/Redis exposed or tampered with directly',
            'H4': 'Extra people/apps/numbers on the Meta Business side',
        }
        for key, label in labels.items():
            items = self.evidence.get(key, [])
            reds = sum(1 for s, _ in items if s == BAD)
            status = BAD if reds else (WARN if items else OK)
            self._line(status, f'{key} {label}: {reds} red / {len(items) - reds} warn')
            for s, text in items[:6]:
                self._emit(f'           - {text[:150]}')
        self._emit('')
        self._emit('How to read it: H1 red + H2 clean = token copied and used elsewhere -> look at H3/H4 for HOW '
                   'it was copied. H2 red = attacker had app-level access -> treat the server as compromised.')
        self._emit('Revoking the token does not erase any of this evidence; do it now if you have not.')
