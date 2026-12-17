"""Build the same {group: {uri: {...}}} structure that helpers.get_schemes returns,
so print_deeplinks / list-all / list-applinks / build-poc work unchanged."""

URL_SCHEMES_GROUP = 'Custom URL schemes (Info.plist CFBundleURLTypes)'
UNIVERSAL_LINKS_GROUP = 'Universal Links (com.apple.developer.associated-domains)'
USER_URLS_GROUP = 'User-supplied URLs (-u)'

DOMAIN_KEY = 'domain'
MODE_KEY = 'mode'
WILDCARD_KEY = 'wildcard'


def parse_applinks_entry(entry):
    """'applinks:*.example.com?mode=developer' -> ('example.com', True, 'developer').
    Returns None for non-applinks entries (webcredentials:, appclips:, ...)."""
    if not entry.startswith('applinks:'):
        return None
    value = entry[len('applinks:'):]
    mode = None
    if '?' in value:
        value, query = value.split('?', 1)
        for part in query.split('&'):
            if part.startswith('mode='):
                mode = part[len('mode='):]
    wildcard = value.startswith('*.')
    domain = value[2:] if wildcard else value
    return domain, wildcard, mode


def get_ios_schemes(ipa_info, user_urls=None):
    handlers = {}

    schemes = {}
    for url_type in ipa_info['url_types']:
        for scheme in url_type['schemes']:
            schemes[f'{scheme}://'] = {'name': url_type['name']}
    if schemes:
        handlers[URL_SCHEMES_GROUP] = schemes

    links = {}
    for entry in ipa_info['associated_domains']:
        parsed = parse_applinks_entry(entry)
        if parsed is None:
            continue
        domain, wildcard, mode = parsed
        uri = f'https://{"*." if wildcard else ""}{domain}'
        links[uri] = {DOMAIN_KEY: domain, WILDCARD_KEY: wildcard, MODE_KEY: mode}
    if links:
        handlers[UNIVERSAL_LINKS_GROUP] = links

    if user_urls:
        handlers[USER_URLS_GROUP] = {url: {} for url in user_urls}

    return handlers
