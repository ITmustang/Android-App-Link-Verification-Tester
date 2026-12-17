"""Offline tests for iOS support. Run from the repo root:

    python3 -m unittest discover -s tests -v

Fixtures (IPA, Mach-O with code signature, AASA responses) are generated in code,
so no binaries are committed and no network access is needed.
"""

import io
import json
import os
import plistlib
import struct
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from helpers.ios import ipa as ipa_mod          # noqa: E402
from helpers.ios import schemes as schemes_mod  # noqa: E402
from helpers.ios import aasa as aasa_mod        # noqa: E402
from helpers import poc as poc_mod              # noqa: E402

TEAM = 'ABCDE12345'
BUNDLE = 'com.example.shop'
APP_ID = f'{TEAM}.{BUNDLE}'
ENTITLEMENTS = {
    'application-identifier': APP_ID,
    'com.apple.developer.team-identifier': TEAM,
    'com.apple.developer.associated-domains': [
        'applinks:shop.example.com',
        'applinks:*.example.org',
        'applinks:dev.example.com?mode=developer',
        'webcredentials:shop.example.com',
    ],
}


def make_thin_macho(entitlements, big_endian_header=False):
    ent_xml = plistlib.dumps(entitlements, fmt=plistlib.FMT_XML)
    ent_blob = struct.pack('>II', 0xfade7171, 8 + len(ent_xml)) + ent_xml
    superblob = struct.pack('>III', 0xfade0cc0, 12 + 8 + len(ent_blob), 1)
    superblob += struct.pack('>II', 5, 20) + ent_blob
    e = '>' if big_endian_header else '<'
    header_size, lc_size = 32, 16
    dataoff = header_size + lc_size + 16  # some padding
    header = struct.pack(e + 'IiiIIIII', 0xfeedfacf, 0x0100000c, 0, 2, 1, lc_size, 0, 0)
    lc = struct.pack(e + 'IIII', 0x1d, lc_size, dataoff, len(superblob))
    return header + lc + b'\0' * 16 + superblob


def make_fat_macho(entitlements):
    x86 = b'\xcf\xfa\xed\xfe' + b'\0' * 60  # x86_64 slice without signature
    arm = make_thin_macho(entitlements)
    off1, off2 = 4096, 8192
    header = struct.pack('>II', 0xcafebabe, 2)
    header += struct.pack('>iiIII', 0x01000007, 3, off1, len(x86), 12)
    header += struct.pack('>iiIII', 0x0100000c, 0, off2, len(arm), 14)
    data = bytearray(off2 + len(arm))
    data[:len(header)] = header
    data[off1:off1 + len(x86)] = x86
    data[off2:off2 + len(arm)] = arm
    return bytes(data)


def make_ipa(path, binary, extra=None, info_overrides=None):
    info = {
        'CFBundleIdentifier': BUNDLE,
        'CFBundleExecutable': 'Shop',
        'CFBundleURLTypes': [
            {'CFBundleURLName': 'com.example.shop', 'CFBundleURLSchemes': ['exshop', 'fb123']},
        ],
    }
    info.update(info_overrides or {})
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr('Payload/Shop.app/Info.plist', plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
        if binary is not None:
            zf.writestr('Payload/Shop.app/Shop', binary)
        for name, data in (extra or {}).items():
            zf.writestr(f'Payload/Shop.app/{name}', data)


class FakeResponse:
    def __init__(self, status=200, body=b'', headers=None):
        self.status_code = status
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.headers = headers or {'Content-Type': 'application/json'}


class IpaParsingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _ipa(self, *args, **kwargs):
        path = os.path.join(self.tmp.name, 'app.ipa')
        make_ipa(path, *args, **kwargs)
        return path

    def test_thin_binary(self):
        info = ipa_mod.read_ipa(self._ipa(make_thin_macho(ENTITLEMENTS)))
        self.assertEqual(info['bundle_id'], BUNDLE)
        self.assertEqual(info['app_id'], APP_ID)
        self.assertEqual(info['team_id'], TEAM)
        self.assertEqual(info['entitlements_source'], 'code signature')
        self.assertEqual(len(info['associated_domains']), 4)

    def test_fat_binary_prefers_arm64(self):
        info = ipa_mod.read_ipa(self._ipa(make_fat_macho(ENTITLEMENTS)))
        self.assertEqual(info['app_id'], APP_ID)

    def test_big_endian_header(self):
        data = make_thin_macho(ENTITLEMENTS, big_endian_header=True)
        self.assertEqual(ipa_mod.entitlements_from_macho(data)['application-identifier'], APP_ID)

    def test_mobileprovision_fallback(self):
        profile = plistlib.dumps({'Entitlements': ENTITLEMENTS})
        cms = b'0\x82\x01\x00garbage' + profile + b'\x00signature-bytes'
        info = ipa_mod.read_ipa(self._ipa(b'not a macho',
                                          extra={'embedded.mobileprovision': cms}))
        self.assertEqual(info['app_id'], APP_ID)
        self.assertEqual(info['entitlements_source'], 'embedded.mobileprovision')

    def test_no_entitlements(self):
        info = ipa_mod.read_ipa(self._ipa(b'not a macho'))
        self.assertEqual(info['entitlements'], {})
        self.assertIsNone(info['app_id'])

    def test_not_an_ipa(self):
        path = os.path.join(self.tmp.name, 'bad.ipa')
        with open(path, 'wb') as f:
            f.write(b'nope')
        with self.assertRaises(ipa_mod.IpaError):
            ipa_mod.read_ipa(path)

    def test_missing_info_plist(self):
        path = os.path.join(self.tmp.name, 'empty.ipa')
        with zipfile.ZipFile(path, 'w') as zf:
            zf.writestr('Payload/readme.txt', 'x')
        with self.assertRaises(ipa_mod.IpaError):
            ipa_mod.read_ipa(path)


class SchemeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, 'app.ipa')
        make_ipa(path, make_thin_macho(ENTITLEMENTS))
        self.info = ipa_mod.read_ipa(path)

    def test_groups(self):
        links = schemes_mod.get_ios_schemes(self.info, ['https://shop.example.com/p/1'])
        self.assertEqual(set(links[schemes_mod.URL_SCHEMES_GROUP]), {'exshop://', 'fb123://'})
        ul = links[schemes_mod.UNIVERSAL_LINKS_GROUP]
        self.assertEqual(set(ul), {'https://shop.example.com', 'https://*.example.org',
                                   'https://dev.example.com'})
        self.assertTrue(ul['https://*.example.org'][schemes_mod.WILDCARD_KEY])
        self.assertEqual(ul['https://dev.example.com'][schemes_mod.MODE_KEY], 'developer')
        self.assertIn('https://shop.example.com/p/1', links[schemes_mod.USER_URLS_GROUP])

    def test_poc_skips_wildcards_and_escapes(self):
        links = schemes_mod.get_ios_schemes(self.info, ['https://shop.example.com/?a=1&b="x"'])
        html = poc_mod.build_poc_html(links)
        self.assertNotIn('*.example.org', html)
        self.assertNotIn('exshop://', html)
        self.assertIn('&amp;b=&quot;x&quot;', html)


class MatchingTests(unittest.TestCase):
    COMPONENTS = {'appIDs': [APP_ID], 'components': [
        {'/': '/admin/*', 'exclude': True},
        {'/': '/p/*', '?': {'ref': '?*'}},
        {'/': '/help', '#': 'faq*'},
        {'/': '/Sale/*', 'caseSensitive': False},
    ]}
    PATHS = {'appID': APP_ID, 'paths': ['NOT /admin/*', '/p/*', '/exact']}

    def check(self, detail, url):
        return aasa_mod.evaluate_url(detail, url)[0]

    def test_components(self):
        d = self.COMPONENTS
        self.assertFalse(self.check(d, 'https://x/admin/users'))
        self.assertTrue(self.check(d, 'https://x/p/42?ref=mail'))
        self.assertFalse(self.check(d, 'https://x/p/42'))          # ref missing
        self.assertFalse(self.check(d, 'https://x/p/42?ref='))     # ref must be >= 1 char
        self.assertTrue(self.check(d, 'https://x/help#faq-2'))
        self.assertFalse(self.check(d, 'https://x/help#contact'))
        self.assertTrue(self.check(d, 'https://x/sale/shoes'))     # case-insensitive
        self.assertFalse(self.check(d, 'https://x/other'))

    def test_legacy_paths(self):
        d = self.PATHS
        self.assertFalse(self.check(d, 'https://x/admin/a'))
        self.assertTrue(self.check(d, 'https://x/p/1'))
        self.assertTrue(self.check(d, 'https://x/exact'))
        self.assertFalse(self.check(d, 'https://x/exact/more'))

    def test_find_detail(self):
        aasa = {'applinks': {'details': [{'appIDs': ['OTHER.x'], 'components': []},
                                         self.COMPONENTS]}}
        self.assertIs(aasa_mod.find_app_detail(aasa, APP_ID, BUNDLE)[0], self.COMPONENTS)

    def test_team_mismatch_hint(self):
        aasa = {'applinks': {'details': [{'appID': f'ZZZZZ99999.{BUNDLE}', 'paths': ['*']}]}}
        detail, hint = aasa_mod.find_app_detail(aasa, APP_ID, BUNDLE)
        self.assertIsNone(detail)
        self.assertIn('different team prefix', hint)

    def test_old_dict_format(self):
        aasa = {'applinks': {'apps': [], 'details': {APP_ID: {'paths': ['*']}}}}
        detail, _ = aasa_mod.find_app_detail(aasa, APP_ID, BUNDLE)
        self.assertTrue(self.check(detail, 'https://x/anything'))


class VerifyFlowTests(unittest.TestCase):
    """End-to-end check_universal_links with requests.get mocked."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, 'app.ipa')
        make_ipa(path, make_thin_macho({
            'application-identifier': APP_ID,
            'com.apple.developer.associated-domains': ['applinks:shop.example.com'],
        }))
        self.info = ipa_mod.read_ipa(path)
        self.links = schemes_mod.get_ios_schemes(self.info)
        self.good = {'applinks': {'details': [{'appIDs': [APP_ID],
                                               'components': [{'/': '/p/*'}]}]}}

    def run_check(self, responses, urls=None, cicd=False):
        def fake_get(url, **_kwargs):
            for prefix, resp in responses.items():
                if url.startswith(prefix):
                    return resp
            return FakeResponse(404, b'')
        out = io.StringIO()
        with mock.patch.object(aasa_mod.requests, 'get', side_effect=fake_get), \
                redirect_stdout(out):
            try:
                aasa_mod.check_universal_links(self.links, self.info, False, cicd, urls)
                code = 0
            except SystemExit as e:
                code = e.code
        return out.getvalue(), code

    def test_all_good(self):
        out, code = self.run_check({
            'https://shop.example.com/.well-known': FakeResponse(200, self.good),
            'https://app-site-association.cdn-apple.com': FakeResponse(200, self.good),
        }, urls=['https://shop.example.com/p/9', 'https://shop.example.com/cart'], cicd=True)
        self.assertEqual(code, 0, out)
        self.assertIn('Universal Link verified', out)
        self.assertIn('matches origin', out)
        self.assertIn('/p/9 -> opens app', out)
        self.assertIn('/cart -> opens in Safari', out)

    def test_redirect_fails_cicd(self):
        out, code = self.run_check({
            'https://shop.example.com/.well-known': FakeResponse(
                301, b'', {'Location': 'https://www.example.com/'}),
            'https://app-site-association.cdn-apple.com': FakeResponse(200, self.good),
        }, cicd=True)
        self.assertEqual(code, 1)
        self.assertIn('redirects', out)

    def test_missing_on_cdn_fails(self):
        out, code = self.run_check({
            'https://shop.example.com/.well-known': FakeResponse(200, self.good),
        }, cicd=True)
        self.assertEqual(code, 1)
        self.assertIn('Apple CDN has no copy', out)

    def test_wrong_app_id(self):
        other = {'applinks': {'details': [{'appIDs': ['ZZZZZ99999.other.app'],
                                           'components': []}]}}
        out, code = self.run_check({
            'https://shop.example.com/.well-known': FakeResponse(200, other),
            'https://app-site-association.cdn-apple.com': FakeResponse(200, other),
        }, cicd=True)
        self.assertEqual(code, 1)
        self.assertIn('no applinks entry lists', out)

    def test_legacy_path_and_content_type_warning(self):
        out, code = self.run_check({
            'https://shop.example.com/.well-known': FakeResponse(404, b''),
            'https://shop.example.com/apple-app-site-association': FakeResponse(
                200, self.good, {'Content-Type': 'text/plain'}),
            'https://app-site-association.cdn-apple.com': FakeResponse(200, self.good),
        }, cicd=True)
        self.assertEqual(code, 0, out)
        self.assertIn('legacy path', out)
        self.assertIn('application/json recommended', out)


if __name__ == '__main__':
    unittest.main()
