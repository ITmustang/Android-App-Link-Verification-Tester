"""iOS counterpart of helpers.app_links: verify apple-app-site-association (AASA)."""

import json
import re
from urllib.parse import urlparse, parse_qsl

import requests

from helpers.console import write_to_console, BColors
import helpers.ios.schemes as ios_schemes

AASA_PATH = '/.well-known/apple-app-site-association'
LEGACY_AASA_PATH = '/apple-app-site-association'
APPLE_CDN_URL = 'https://app-site-association.cdn-apple.com/a/v1/{domain}'
MAX_AASA_BYTES = 128 * 1024
TIMEOUT = 15


def ok(msg):
    write_to_console(f'✓ {msg}', BColors.OKGREEN)


def fail(msg):
    write_to_console(f'x {msg}', BColors.FAIL)


def warn(msg):
    write_to_console(f'! {msg}', BColors.WARNING)


# ---------------------------------------------------------------- pattern matching

def _glob_to_regex(pattern):
    out = []
    for ch in pattern:
        if ch == '*':
            out.append('.*')
        elif ch == '?':
            out.append('.')
        else:
            out.append(re.escape(ch))
    return '^' + ''.join(out) + '$'


def glob_match(pattern, value, case_sensitive=True):
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.match(_glob_to_regex(pattern), value, flags) is not None


def _component_matches(component, path, query, fragment):
    case_sensitive = component.get('caseSensitive', True)
    if '/' in component and not glob_match(component['/'], path, case_sensitive):
        return False
    if '#' in component and not glob_match(component['#'], fragment, case_sensitive):
        return False
    if '?' in component:
        q = component['?']
        if isinstance(q, dict):
            params = dict(parse_qsl(query, keep_blank_values=True))
            for key, value_pattern in q.items():
                if key not in params:
                    return False
                if not glob_match(value_pattern, params[key], case_sensitive):
                    return False
        elif not glob_match(q, query, case_sensitive):
            return False
    return True


def evaluate_url(detail, url):
    """Return (handled: bool, reason: str) for a URL against one AASA detail entry.
    First matching rule wins; no match means the app does not handle the URL."""
    parsed = urlparse(url)
    path = parsed.path or '/'
    if 'components' in detail:
        for i, component in enumerate(detail['components']):
            if _component_matches(component, path, parsed.query, parsed.fragment):
                rule = json.dumps(component, separators=(',', ':'))
                if component.get('exclude', False):
                    return False, f'excluded by components[{i}] {rule}'
                return True, f'matched components[{i}] {rule}'
        return False, 'no component matched'
    if 'paths' in detail:
        for pattern in detail['paths']:
            negate = pattern.startswith('NOT ')
            raw = pattern[4:] if negate else pattern
            if glob_match(raw, path):
                if negate:
                    return False, f'excluded by paths rule "{pattern}"'
                return True, f'matched paths rule "{pattern}"'
        return False, 'no paths rule matched'
    return False, 'entry has neither "components" nor "paths"'


# ---------------------------------------------------------------- fetching / checks

def _detail_app_ids(detail):
    ids = []
    if 'appID' in detail:
        ids.append(detail['appID'])
    ids.extend(detail.get('appIDs', []) or [])
    return ids


def fetch_origin_aasa(domain, verbose):
    """Fetch AASA from the origin. Returns parsed JSON or None. Prints checklist."""
    url = f'https://{domain}{AASA_PATH}'
    try:
        res = requests.get(url, allow_redirects=False, timeout=TIMEOUT)
    except requests.RequestException as err:
        fail(f'could not fetch {url}: {err}')
        return None

    if res.status_code in (301, 302, 303, 307, 308):
        fail(f'AASA request redirects ({res.status_code} -> {res.headers.get("Location")}); '
             'iOS does not follow redirects')
        return None
    if res.status_code != 200:
        try:
            legacy = requests.get(f'https://{domain}{LEGACY_AASA_PATH}',
                                  allow_redirects=False, timeout=TIMEOUT)
        except requests.RequestException:
            legacy = None
        if legacy is not None and legacy.status_code == 200:
            warn(f'{AASA_PATH} returned {res.status_code}; found file at legacy path '
                 f'{LEGACY_AASA_PATH} instead (move it to {AASA_PATH})')
            res = legacy
        else:
            fail(f'AASA should be returned with status code 200, not {res.status_code}')
            return None
    ok('AASA served over HTTPS with 200, no redirect')

    content_type = res.headers.get('Content-Type', '')
    if 'application/json' in content_type:
        ok('served as application/json')
    else:
        warn(f'Content-Type is "{content_type or "missing"}" (application/json recommended)')

    if len(res.content) > MAX_AASA_BYTES:
        fail(f'AASA is {len(res.content)} bytes; Apple limits it to {MAX_AASA_BYTES}')

    try:
        aasa = json.loads(res.content)
    except ValueError:
        fail('AASA is not valid JSON (signed/CMS AASA files are no longer supported)')
        return None
    ok('AASA is valid JSON')
    if verbose:
        print(json.dumps(aasa, indent=2))
    return aasa


def check_apple_cdn(domain, origin_aasa):
    url = APPLE_CDN_URL.format(domain=domain)
    try:
        res = requests.get(url, timeout=TIMEOUT)
    except requests.RequestException as err:
        warn(f'could not reach Apple CDN ({err})')
        return None
    if res.status_code == 404:
        fail('Apple CDN has no copy of this AASA; devices on iOS 14+ will not verify the domain')
        return False
    if res.status_code != 200:
        warn(f'Apple CDN returned {res.status_code}')
        return None
    try:
        cdn_aasa = json.loads(res.content)
    except ValueError:
        warn('Apple CDN copy is not valid JSON')
        return None
    if origin_aasa is not None and cdn_aasa != origin_aasa:
        warn('Apple CDN copy differs from origin (CDN may be stale; it refreshes periodically)')
        return None
    ok('Apple CDN copy present' + (' and matches origin' if origin_aasa is not None else ''))
    return True


def find_app_detail(aasa, app_id, bundle_id):
    """Return (detail, None) for a matching applinks entry, or (None, hint)."""
    applinks = aasa.get('applinks') if isinstance(aasa, dict) else None
    if not isinstance(applinks, dict):
        return None, 'AASA has no "applinks" section'
    details = applinks.get('details', [])
    if isinstance(details, dict):  # very old format: {"TEAM.bundle": {"paths": [...]}}
        details = [dict(v, appID=k) for k, v in details.items()]
    near_misses = []
    for detail in details:
        ids = _detail_app_ids(detail)
        if app_id and app_id in ids:
            return detail, None
        for other in ids:
            if bundle_id and other.split('.', 1)[-1] == bundle_id:
                near_misses.append(other)
    if near_misses:
        return None, (f'bundle id is listed but with a different team prefix: '
                      f'{", ".join(near_misses)} (app is {app_id})')
    return None, f'no applinks entry lists {app_id}'


def _print_rules(detail):
    if 'components' in detail:
        print('  Components:')
        for c in detail['components']:
            colour = BColors.WARNING if c.get('exclude') else BColors.OKCYAN
            write_to_console(f'    - {json.dumps(c, separators=(",", ":"))}', colour)
    elif 'paths' in detail:
        print('  Paths:')
        for p in detail['paths']:
            colour = BColors.WARNING if p.startswith('NOT ') else BColors.OKCYAN
            write_to_console(f'    - {p}', colour)


def check_universal_links(deeplinks, ipa_info, verbose, cicd, user_urls=None):
    app_id = ipa_info['app_id']
    bundle_id = ipa_info['bundle_id']
    if not app_id:
        fail('Could not read application-identifier from the app\'s entitlements')
        exit(1)
    write_to_console(f'\nApp ID: {app_id}  (team {ipa_info["team_id"]}, bundle {bundle_id})',
                     BColors.HEADER)
    write_to_console(f'Entitlements read from: {ipa_info["entitlements_source"]}', BColors.HEADER)

    links = deeplinks.get(ios_schemes.UNIVERSAL_LINKS_GROUP, {})
    if not links:
        fail('App declares no applinks: entries in com.apple.developer.associated-domains')
        if cicd:
            exit(1)
        return

    failed = False
    user_urls = user_urls or []
    for uri, meta in sorted(links.items()):
        domain = meta[ios_schemes.DOMAIN_KEY]
        write_to_console(f'\nChecking {uri}', BColors.BOLD)
        ok(f'associated-domains includes applinks:{uri[len("https://"):]}'
           + (f'?mode={meta[ios_schemes.MODE_KEY]}' if meta[ios_schemes.MODE_KEY] else ''))
        if meta[ios_schemes.WILDCARD_KEY]:
            warn(f'wildcard entry: checking AASA on {domain}; individual subdomains are not checked')

        aasa = fetch_origin_aasa(domain, verbose)
        if meta[ios_schemes.MODE_KEY] in ('developer', 'managed'):
            warn(f'mode={meta[ios_schemes.MODE_KEY]}: devices fetch from origin, skipping Apple CDN check')
        else:
            if check_apple_cdn(domain, aasa) is False:
                failed = True
        if aasa is None:
            fail('Universal Link verification failed')
            failed = True
            continue

        detail, hint = find_app_detail(aasa, app_id, bundle_id)
        if detail is None:
            fail(hint)
            fail('Universal Link verification failed')
            failed = True
            continue
        ok(f'AASA applinks entry lists {app_id}')
        ok('Universal Link verified')
        _print_rules(detail)

        for url in user_urls:
            if urlparse(url).hostname != domain:
                continue
            handled, reason = evaluate_url(detail, url)
            if handled:
                ok(f'{url} -> opens app ({reason})')
            else:
                warn(f'{url} -> opens in Safari ({reason})')

    unmatched = [u for u in user_urls
                 if urlparse(u).hostname not in
                 {m[ios_schemes.DOMAIN_KEY] for m in links.values()}]
    for url in unmatched:
        warn(f'{url}: host is not in the app\'s associated domains, so it will never open the app')

    print('\nRead more: https://developer.apple.com/documentation/xcode/supporting-associated-domains\n')
    if failed and cicd:
        exit(1)
