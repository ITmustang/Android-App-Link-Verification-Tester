import argparse
import os
import shutil
import subprocess
import tempfile
import helpers.get_schemes
import helpers.adb
import helpers.console

OP_LIST_ALL = 'list-all'
OP_LIST_APPLINKS = 'list-applinks'
OP_VERIFY_APPLINKS = 'verify-applinks'
OP_BUILD_POC = 'build-poc'
OP_LAUNCH_POC = 'launch-poc'
OP_TEST_WITH_ADB = 'adb-test'
OP_SERVE_POC = 'serve-poc'
OP_MODES = [
    OP_LIST_ALL, OP_LIST_APPLINKS, OP_VERIFY_APPLINKS, OP_BUILD_POC, OP_LAUNCH_POC,
    OP_TEST_WITH_ADB, OP_SERVE_POC
]
ANDROID_ONLY_OPS = [OP_LAUNCH_POC, OP_TEST_WITH_ADB]

def is_valid_file(parser, arg):
    if not os.path.exists(arg):
        parser.error("The file %s does not exist!" % arg)
    else:
        return arg

def get_parsed_args():
    parser = argparse.ArgumentParser()
    parser.add_argument('-apk',
                        dest='apk',
                        required=False,
                        metavar="FILE",
                        type=lambda x: helpers.setup.is_valid_file(parser, x),
                        help='Path to the APK (required for `verify-applinks` operation mode)')
    parser.add_argument('-ipa',
                        dest='ipa',
                        required=False,
                        metavar="FILE",
                        type=lambda x: helpers.setup.is_valid_file(parser, x),
                        help='Path to an iOS .ipa (checks custom URL schemes and Universal Links)')
    parser.add_argument('-u', '--url',
                        dest='urls',
                        action='append',
                        default=[],
                        metavar='URL',
                        help='iOS: URL to evaluate against the AASA rules and add to the POC '
                             '(repeatable)')
    parser.add_argument('--port',
                        dest='port',
                        type=int,
                        default=8000,
                        help='Port for the "serve-poc" operation mode (default: 8000)')
    parser.add_argument('-m', '--manifest',
                        dest="manifest",
                        required=False,
                        metavar="FILE",
                        type=lambda x: helpers.setup.is_valid_file(parser, x),
                        help='Path to the AndroidManifest.xml file')
    parser.add_argument('-s', '--strings',
                        dest="strings",
                        required=False,
                        metavar="FILE",
                        type=lambda x: helpers.setup.is_valid_file(parser, x),
                        help='Path to the strings.xml file')
    parser.add_argument('-op', '--operation-mode',
                        dest='op',
                        required=True,
                        type=str,
                        help='Operation mode: "' + '", "'.join(OP_MODES) + '".')
    parser.add_argument('-p', '--package',
                        dest="package",
                        required=False,
                        type=str,
                        help='Package identifier, e.g.: "com.myorg.appname" (required for some '
                             'Android operation modes; for iOS it is read from Info.plist)')
    parser.add_argument('-v', '--verbose',
                        dest='verbose',
                        default=False,
                        required=False,
                        action='store_true',
                        help='Verbose mode')
    parser.add_argument('--clear',
                        dest='clear',
                        default=False,
                        required=False,
                        action='store_true',
                        help='Whether or not the script should delete the decompiled directory after running (default: False)')
    parser.add_argument('--ci-cd',
                        dest='cicd',
                        default=False,
                        required=False,
                        action='store_true',
                        help='Ideal for running in CI/CD pipelines (default: False)')
    args = parser.parse_args()
    if args.op not in OP_MODES:
        error_msg = 'The specified operation mode is not supported.'
        error_msg += '\nSupported operation modes: "' + '", "'.join(OP_MODES) + '".'
        helpers.console.write_to_console(error_msg, helpers.console.BColors.FAIL)
        exit()
    if args.ipa is not None:
        if args.apk is not None or args.manifest is not None or args.strings is not None:
            error_msg = 'Use -ipa on its own (not together with -apk, -m or -s)'
            helpers.console.write_to_console(error_msg, helpers.console.BColors.FAIL)
            exit()
        if args.op in ANDROID_ONLY_OPS:
            error_msg = f'"{args.op}" is Android only. For iOS use "build-poc" or "serve-poc" '
            error_msg += 'and tap the links on the device.'
            helpers.console.write_to_console(error_msg, helpers.console.BColors.FAIL)
            exit()
        return args
    if args.manifest is None or args.strings is None:
        if args.apk is None:
            error_msg = 'You must specify an APK, an IPA, or a manifest and strings file path'
            helpers.console.write_to_console(error_msg, helpers.console.BColors.FAIL)
            exit()
    elif args.op == OP_VERIFY_APPLINKS:
        error_msg = 'You need to use the -apk option when using the '
        error_msg += '"verify-applinks" operation mode'
        helpers.console.write_to_console(error_msg, helpers.console.BColors.FAIL)
        exit()
    if args.op == OP_TEST_WITH_ADB or args.op == OP_LAUNCH_POC or args.op == OP_VERIFY_APPLINKS:
        if args.package is None:
            error_msg = 'You must specify the package id in order to use this operation mode'
            helpers.console.write_to_console(error_msg, helpers.console.BColors.FAIL)
            exit()
    return args

def decompile_apk(apk):
    apktool = shutil.which('apktool')
    if apktool is None:
        helpers.console.write_to_console('apktool not found in PATH', helpers.console.BColors.FAIL)
        exit(1)
    tmpdir = tempfile.mkdtemp(prefix='apktool_')

    # Add -s to not decompile sources, which is faster and we don't need them
    subprocess.run([apktool, 'd', apk, '-o', tmpdir, '-f', '-s'], check=True)
    return tmpdir
