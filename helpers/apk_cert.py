#!/usr/bin/env python3

import subprocess
import shutil
import textwrap

import helpers.console

def get_sha256_cert_fingerprint(apk):
    apksigner = shutil.which('apksigner')
    if apksigner is None:
        helpers.console.write_to_console('apksigner not found in PATH', helpers.console.BColors.FAIL)
        exit(1)
    result = subprocess.run(
        [apksigner, 'verify', '--print-certs', apk],
        capture_output=True, text=True
    )
    apk_cert = result.stdout
    if 'certificate SHA-256 digest: ' in apk_cert:
        components = apk_cert.split('certificate SHA-256 digest: ')
        if len(components) > 1:
            sha256_digest = components[1].split('\n')[0]
            return ':'.join(textwrap.wrap(sha256_digest.upper(), 2))
    return None
