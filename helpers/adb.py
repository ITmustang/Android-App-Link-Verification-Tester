import subprocess
import shutil
import helpers.console

CHROME_PACKAGE = 'com.android.chrome/com.google.android.apps.chrome.Main'

def get_adb_devices(adbpath):
    lines = subprocess.check_output([adbpath, 'devices']).splitlines()
    devices = []
    for line in lines:
        if line.decode().endswith('\tdevice'):
            devices.append(line.decode().split('\t')[0])
    return set(devices)

def package_is_installed(package, adbpath):
    lines = subprocess.check_output(
        [adbpath, 'shell', 'pm', 'list', 'packages', '-f']
    ).splitlines()
    for line in lines:
        decoded = line.decode().strip()
        if '=' in decoded:
            package_name = decoded.split('=')[-1]
            if package_name == package:
                return True
    return False

def check_device_requirements(package, apk, adbpath=None):
    if adbpath is None:
        adbpath = shutil.which('adb')
    if adbpath is None:
        helpers.console.write_to_console('adb not found in PATH', helpers.console.BColors.FAIL)
        exit(1)
    devices = get_adb_devices(adbpath)
    if len(devices) == 0:
        helpers.console.write_to_console(
            'No devices detected by adb', helpers.console.BColors.WARNING
        )
        exit()
    if not package_is_installed(package, adbpath):
        if apk is None:
            error_msg = 'Package is not installed and APK was not specified ...'
            helpers.console.write_to_console(error_msg, helpers.console.BColors.WARNING)
            exit()
        else:
            error_msg = 'Package is not installed ...'
            helpers.console.write_to_console(error_msg, helpers.console.BColors.OKBLUE)
            subprocess.run([adbpath, 'install', apk], check=True)

def write_file_to_device(file, dest, adbpath=None):
    if adbpath is None:
        adbpath = shutil.which('adb')
    if adbpath is None:
        helpers.console.write_to_console('adb not found in PATH', helpers.console.BColors.FAIL)
        exit(1)
    subprocess.run([adbpath, 'push', f'./{file}', dest], check=True)

def open_file_in_device_with_chrome(filepath, adbpath=None):
    if adbpath is None:
        adbpath = shutil.which('adb')
    if adbpath is None:
        helpers.console.write_to_console('adb not found in PATH', helpers.console.BColors.FAIL)
        exit(1)
    subprocess.run([
        adbpath, 'shell', 'am', 'start', '-n', CHROME_PACKAGE,
        '-a', 'android.intent.action.VIEW', '-d', f'file://{filepath}'
    ], check=True)
