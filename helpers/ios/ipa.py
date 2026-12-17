"""Read what we need from an .ipa without a Mac and without decrypting it.

* Info.plist (bundle id, executable name, custom URL schemes)
* Entitlements, pulled from the code signature of the main executable.
  App Store builds are FairPlay-encrypted, but the code signature is not,
  so this works on store builds too.
* embedded.mobileprovision is used as a fallback source of entitlements
  (only present in development / ad-hoc / enterprise builds).
"""

import plistlib
import re
import struct
import zipfile

FAT_MAGIC = 0xcafebabe
FAT_MAGIC_64 = 0xcafebabf
MH_MAGIC = 0xfeedface
MH_MAGIC_64 = 0xfeedfacf
MH_CIGAM = 0xcefaedfe
MH_CIGAM_64 = 0xcffaedfe
LC_CODE_SIGNATURE = 0x1d
CSMAGIC_EMBEDDED_SIGNATURE = 0xfade0cc0
CSMAGIC_EMBEDDED_ENTITLEMENTS = 0xfade7171
CPU_TYPE_ARM64 = 0x0100000c

APP_INFO_PLIST_RE = re.compile(r'^Payload/[^/]+\.app/Info\.plist$')
PLIST_XML_RE = re.compile(rb'<\?xml.*?</plist>', re.DOTALL)


class IpaError(Exception):
    pass


def _entitlements_from_superblob(data, start, size):
    if start + 12 > len(data):
        return None
    magic, _length, count = struct.unpack_from('>III', data, start)
    if magic != CSMAGIC_EMBEDDED_SIGNATURE:
        return None
    for i in range(count):
        _slot, blob_off = struct.unpack_from('>II', data, start + 12 + i * 8)
        blob_start = start + blob_off
        if blob_off >= size or blob_start + 8 > len(data):
            continue
        blob_magic, blob_len = struct.unpack_from('>II', data, blob_start)
        if blob_magic == CSMAGIC_EMBEDDED_ENTITLEMENTS:
            payload = data[blob_start + 8:blob_start + blob_len]
            return plistlib.loads(payload)
    return None


def _entitlements_from_thin(data, off):
    if off + 4 > len(data):
        return None
    magic = struct.unpack_from('<I', data, off)[0]
    if magic in (MH_MAGIC, MH_MAGIC_64):
        endian = '<'
    elif magic in (MH_CIGAM, MH_CIGAM_64):
        endian = '>'
    else:
        return None
    header_size = 32 if magic in (MH_MAGIC_64, MH_CIGAM_64) else 28
    ncmds = struct.unpack_from(endian + 'I', data, off + 16)[0]
    p = off + header_size
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from(endian + 'II', data, p)
        if cmd == LC_CODE_SIGNATURE:
            dataoff, datasize = struct.unpack_from(endian + 'II', data, p + 8)
            return _entitlements_from_superblob(data, off + dataoff, datasize)
        if cmdsize == 0:
            break
        p += cmdsize
    return None


def entitlements_from_macho(data):
    """Return the entitlements dict embedded in a (thin or fat) Mach-O, or None."""
    if len(data) < 8:
        return None
    magic = struct.unpack_from('>I', data, 0)[0]
    if magic not in (FAT_MAGIC, FAT_MAGIC_64):
        return _entitlements_from_thin(data, 0)

    nfat = struct.unpack_from('>I', data, 4)[0]
    slices = []
    p = 8
    for _ in range(nfat):
        if magic == FAT_MAGIC:
            cputype, _sub, offset, _size, _align = struct.unpack_from('>iiIII', data, p)
            p += 20
        else:
            cputype, _sub, offset, _size, _align, _res = struct.unpack_from('>iiQQII', data, p)
            p += 32
        slices.append((cputype, offset))
    # Prefer the arm64 slice, then try the rest.
    slices.sort(key=lambda s: s[0] != CPU_TYPE_ARM64)
    for _cputype, offset in slices:
        ents = _entitlements_from_thin(data, offset)
        if ents is not None:
            return ents
    return None


def _entitlements_from_mobileprovision(raw):
    """embedded.mobileprovision is CMS-wrapped; the plist inside is plain XML."""
    match = PLIST_XML_RE.search(raw)
    if not match:
        return None
    try:
        profile = plistlib.loads(match.group(0))
    except Exception:
        return None
    return profile.get('Entitlements')


def read_ipa(path):
    """Parse an .ipa and return a dict describing what the link checks need."""
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as err:
        raise IpaError(f'{path} is not a valid .ipa (zip) file') from err

    with zf:
        names = zf.namelist()
        info_names = [n for n in names if APP_INFO_PLIST_RE.match(n)]
        if not info_names:
            raise IpaError('Could not find Payload/<App>.app/Info.plist inside the .ipa')
        app_dir = info_names[0][:-len('Info.plist')]
        info = plistlib.loads(zf.read(info_names[0]))

        executable = info.get('CFBundleExecutable')
        entitlements, source = None, None
        if executable and (app_dir + executable) in names:
            entitlements = entitlements_from_macho(zf.read(app_dir + executable))
            source = 'code signature' if entitlements is not None else None
        if entitlements is None and (app_dir + 'embedded.mobileprovision') in names:
            entitlements = _entitlements_from_mobileprovision(
                zf.read(app_dir + 'embedded.mobileprovision'))
            source = 'embedded.mobileprovision' if entitlements is not None else None

    entitlements = entitlements or {}
    app_id = (entitlements.get('application-identifier')
              or entitlements.get('com.apple.application-identifier'))
    team_id = entitlements.get('com.apple.developer.team-identifier')
    if team_id is None and app_id and '.' in app_id:
        team_id = app_id.split('.', 1)[0]

    url_types = []
    for url_type in info.get('CFBundleURLTypes', []) or []:
        url_types.append({
            'name': url_type.get('CFBundleURLName', ''),
            'schemes': list(url_type.get('CFBundleURLSchemes', []) or []),
        })

    return {
        'bundle_id': info.get('CFBundleIdentifier'),
        'executable': executable,
        'url_types': url_types,
        'entitlements': entitlements,
        'entitlements_source': source,
        'app_id': app_id,
        'team_id': team_id,
        'associated_domains': list(
            entitlements.get('com.apple.developer.associated-domains', []) or []),
    }
