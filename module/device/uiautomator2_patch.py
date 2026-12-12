import re
from importlib.metadata import version

import packaging.version
import uiautomator2

# uiautomator2 2.16.26 fixed _package_version() to tolerate a missing versionName.
# See openatx/uiautomator2#1189 and upstream commit d94a3041.
FIXED_VERSION = packaging.version.parse('2.16.26')


def _package_version(self, package_name):
    if self.shell(['pm', 'path', package_name]).exit_code != 0:
        return None

    output = self.shell(['dumpsys', 'package', package_name]).output
    m = re.compile(r'versionName=(?P<name>[\d.]+)').search(output)
    if m is None:
        # The bundled test APK has no versionName. Return 0.0.0 instead of None,
        # or _is_apk_required() will reinstall the APK on every self-heal.
        return packaging.version.Version('0.0.0')

    try:
        return packaging.version.parse(m.group('name'))
    except packaging.version.InvalidVersion:
        return packaging.version.Version('0.0.0')


def patch_uiautomator2():
    """Patch uiautomator2 2.16.17 to not crash on packages without versionName.

    `dumpsys package com.github.uiautomator.test` reports `versionName=null` for
    the bundled test APK, so the regex in _package_version() does not match and
    `packaging.version.parse("")` raises `InvalidVersion`. This is reached via
    the self-heal path (reset_uiautomator() -> _is_apk_required() ->
    _package_version()), which is triggered by the first set_clipboard() call in
    Freebies code redemption, aborting the whole run.

    Upstream 2.16.26 fixes this by returning None, but this repo pins 2.16.17.
    Returning None here would make _is_apk_required() reinstall the test APK on
    every self-heal, so report version 0.0.0 instead.

    Remove this module when requirements bump uiautomator2 to >= 2.16.26.
    """
    if packaging.version.parse(version('uiautomator2')) >= FIXED_VERSION:
        return
    uiautomator2.Device._package_version = _package_version
