import shutil
import subprocess
from pathlib import Path
from helpers.console import write_to_console, print_deeplinks, BColors
from helpers.app_links import check_dals
import helpers.setup
import helpers.adb
import helpers.get_schemes
import helpers.poc
import helpers.ios.ipa
import helpers.ios.schemes
import helpers.ios.aasa

DEFAULT_STRINGS_FILE = 'res/values/strings.xml'
DEFAULT_MANIFEST_FILE = 'AndroidManifest.xml'
POC_FILENAME = 'poc.html'
POC_DEST_DIR = '/sdcard/'

def ios_main(ipa, op, package, urls, verbose, cicd, port):
    try:
        ipa_info = helpers.ios.ipa.read_ipa(ipa)
    except helpers.ios.ipa.IpaError as err:
        write_to_console(str(err), BColors.FAIL)
        exit(1)
    if package and ipa_info['bundle_id'] and package != ipa_info['bundle_id']:
        write_to_console(f'Warning: -p {package} differs from the IPA bundle id '
                         f'{ipa_info["bundle_id"]}; using the IPA value', BColors.WARNING)
    if not ipa_info['entitlements']:
        write_to_console('Could not read entitlements from the IPA (unsigned or stripped build?); '
                         'Universal Links cannot be listed or verified', BColors.WARNING)

    deeplinks = helpers.ios.schemes.get_ios_schemes(ipa_info, urls)

    if op in [helpers.setup.OP_LIST_ALL, helpers.setup.OP_LIST_APPLINKS]:
        print_deeplinks(deeplinks, op == helpers.setup.OP_LIST_APPLINKS)

    if op == helpers.setup.OP_VERIFY_APPLINKS:
        helpers.ios.aasa.check_universal_links(deeplinks, ipa_info, verbose, cicd, urls)

    if op in [helpers.setup.OP_BUILD_POC, helpers.setup.OP_SERVE_POC]:
        helpers.poc.write_deeplinks_to_file(deeplinks, POC_FILENAME)
        write_to_console(f'Finished writing POC to local file {POC_FILENAME}', BColors.OKGREEN)
        if not urls:
            write_to_console('Tip: Universal Link domains only give you the bare https://domain/ '
                             'link; add real app URLs with -u to test specific paths.',
                             BColors.OKBLUE)

    if op == helpers.setup.OP_SERVE_POC:
        helpers.poc.serve_poc(POC_FILENAME, port)


def main(strings_file, manifest_file, package, apk, op, verbose, cicd, port=8000):
    deeplinks = helpers.get_schemes.get_schemes(strings_file, manifest_file)

    if op in [helpers.setup.OP_LIST_ALL, helpers.setup.OP_LIST_APPLINKS]:
        only_applinks = op == helpers.setup.OP_LIST_APPLINKS
        print_deeplinks(deeplinks, only_applinks)

    if op == helpers.setup.OP_VERIFY_APPLINKS:
        check_dals(deeplinks, apk, package, verbose, cicd)

    if op in [helpers.setup.OP_BUILD_POC, helpers.setup.OP_LAUNCH_POC,
              helpers.setup.OP_SERVE_POC]:
        helpers.poc.write_deeplinks_to_file(deeplinks, POC_FILENAME)
        write_to_console(
            f'Finished writing POC to local file {POC_FILENAME}',
            BColors.OKGREEN
        )

    if op == helpers.setup.OP_SERVE_POC:
        helpers.poc.serve_poc(POC_FILENAME, port)

    if op == helpers.setup.OP_LAUNCH_POC:
        helpers.adb.check_device_requirements(package, apk)
        helpers.adb.write_file_to_device(POC_FILENAME, POC_DEST_DIR)
        helpers.adb.open_file_in_device_with_chrome(POC_DEST_DIR + POC_FILENAME)

    if op == helpers.setup.OP_TEST_WITH_ADB:
        adb_path = shutil.which('adb')
        if adb_path is None:
            write_to_console('adb not found in PATH', BColors.FAIL)
            exit(1)
        helpers.adb.check_device_requirements(package, apk, adb_path)
        for activity, handlers in deeplinks.items():
            write_to_console(f'\nActivity: {activity}\n', BColors.BOLD)
            for deeplink in handlers:
                if deeplink.startswith('http'):
                    write_to_console(f'\nTesting deeplink: {deeplink}', BColors.OKGREEN)
                    subprocess.run([
                        adb_path, 'shell', 'am', 'start',
                        '-a', 'android.intent.action.VIEW', '-d', deeplink
                    ])
                    input("Press 'Enter' to test next App Link ...")

if __name__ == '__main__':
    args = helpers.setup.get_parsed_args()
    if args.ipa is not None:
        ios_main(ipa=args.ipa,
                 op=args.op,
                 package=args.package,
                 urls=args.urls,
                 verbose=args.verbose or args.cicd,
                 cicd=args.cicd,
                 port=args.port)
    elif args.apk is not None:
        tmpdir = helpers.setup.decompile_apk(args.apk)
        print(f'Decompiled APK to: {tmpdir}')
        try:
            with open(Path(tmpdir) / DEFAULT_STRINGS_FILE, encoding='utf-8') as sf, \
                 open(Path(tmpdir) / DEFAULT_MANIFEST_FILE, encoding='utf-8') as mf:
                main(strings_file=sf,
                     manifest_file=mf,
                     package=args.package,
                     apk=args.apk,
                     op=args.op,
                     verbose=args.verbose or args.cicd,
                     cicd=args.cicd,
                     port=args.port)
        finally:
            if args.clear or args.cicd:
                print('Clearing decompiled directory')
                shutil.rmtree(tmpdir)
    else:
        with open(args.strings, encoding='utf-8') as sf, \
             open(args.manifest, encoding='utf-8') as mf:
            main(strings_file=sf,
                 manifest_file=mf,
                 package=args.package,
                 apk=args.apk,
                 op=args.op,
                 verbose=args.verbose or args.cicd,
                 cicd=args.cicd,
                 port=args.port)
