"""Use the logged-in user's desktop portal, even when the flasher is elevated."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path


PORTAL_HELPER = r'''
import json, sys, uuid
from pathlib import Path
from urllib.parse import urlsplit, unquote
from gi.repository import Gio, GLib

try:
    connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    token = 'sdflash_' + uuid.uuid4().hex
    sender = connection.get_unique_name()[1:].replace('.', '_')
    request_path = '/org/freedesktop/portal/desktop/request/' + sender + '/' + token
    loop = GLib.MainLoop()
    outcome = {'code': 1}

    def response(connection, sender_name, object_path, interface, signal, parameters, data):
        code, results = parameters.unpack()
        if code == 0:
            uris = results.get('uris', [])
            if len(uris) != 1:
                outcome.update(code=2, error='이미지 파일 한 개를 선택하세요')
            else:
                uri = urlsplit(uris[0])
                if uri.scheme != 'file' or uri.netloc not in ('', 'localhost'):
                    outcome.update(code=2, error='로컬에 저장된 이미지 파일을 선택하세요')
                else:
                    outcome.update(code=0, path=unquote(uri.path))
        loop.quit()

    subscription = connection.signal_subscribe(
        'org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request',
        'Response', request_path, None, Gio.DBusSignalFlags.NONE, response, None)
    options = {
        'handle_token': GLib.Variant('s', token),
        'modal': GLib.Variant('b', True),
        'multiple': GLib.Variant('b', False),
        'directory': GLib.Variant('b', False),
        'accept_label': GLib.Variant('s', '선택'),
        'current_folder': GLib.Variant('ay', list(sys.argv[2].encode('utf-8') + b'\0')),
        'filters': GLib.Variant('a(sa(us))', [('디스크 이미지', [(0, '*.img'), (0, '*.img.zst')])]),
    }
    reply = connection.call_sync(
        'org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
        'org.freedesktop.portal.FileChooser', 'OpenFile',
        GLib.Variant('(ssa{sv})', (sys.argv[1], '이미지 선택', options)),
        GLib.VariantType.new('(o)'), Gio.DBusCallFlags.NONE, 15000, None)
    actual_path = reply.unpack()[0]
    if actual_path != request_path:
        connection.signal_unsubscribe(subscription)
        subscription = connection.signal_subscribe(
            'org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request',
            'Response', actual_path, None, Gio.DBusSignalFlags.NONE, response, None)
    loop.run()
    connection.signal_unsubscribe(subscription)
    if outcome['code'] == 0:
        print(json.dumps({'path': outcome['path']}), flush=True)
    elif outcome.get('error'):
        print(outcome['error'], file=sys.stderr)
    sys.exit(outcome['code'])
except Exception as error:
    print(str(error), file=sys.stderr)
    sys.exit(2)
'''


def desktop_account():
    import pwd
    uid = os.getuid()
    if os.geteuid() == 0:
        value = os.environ.get('PKEXEC_UID') or os.environ.get('SUDO_UID')
        if not value:
            try:
                value = Path('/proc/self/loginuid').read_text().strip()
            except OSError:
                value = ''
        if not value.isdigit() or not 0 < int(value) < 2**31:
            raise RuntimeError('로그인 사용자를 확인할 수 없습니다. 앱 메뉴에서 다시 실행하세요.')
        uid = int(value)
    return pwd.getpwuid(uid)


def download_directory(home: Path) -> Path:
    try:
        config = (home / '.config/user-dirs.dirs').read_text(encoding='utf-8')
        match = re.search(r'^XDG_DOWNLOAD_DIR="([^"]+)"', config, re.MULTILINE)
        if match:
            configured = Path(match.group(1).replace('$HOME', str(home)))
            if configured.is_absolute() and configured.is_dir():
                return configured
    except OSError:
        pass
    downloads = home / 'Downloads'
    return downloads if downloads.is_dir() else home


def portal_launch(parent_window: int, last_directory: Path | None = None):
    account = desktop_account()
    home = Path(account.pw_dir)
    start = last_directory if last_directory and last_directory.is_dir() else download_directory(home)
    env = os.environ.copy()
    # Host GIO must never load the AppImage's bundled Qt/GLib libraries.
    for key in ('LD_LIBRARY_PATH', 'LD_LIBRARY_PATH_ORIG', 'LD_PRELOAD', 'PYTHONHOME', 'PYTHONPATH',
                'GIO_MODULE_DIR', 'GI_TYPELIB_PATH', 'GTK_PATH', 'GTK_EXE_PREFIX',
                'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME'):
        env.pop(key, None)
    env.update(HOME=str(home), USER=account.pw_name, LOGNAME=account.pw_name,
               XDG_RUNTIME_DIR=f'/run/user/{account.pw_uid}',
               DBUS_SESSION_BUS_ADDRESS=f'unix:path=/run/user/{account.pw_uid}/bus')
    command = ['/usr/bin/python3', '-c', PORTAL_HELPER, f'x11:{parent_window:x}', str(start)]
    if os.geteuid() == 0:
        runuser = shutil.which('runuser')
        if not runuser:
            raise RuntimeError('runuser가 없어 사용자 파일 선택창을 열 수 없습니다.')
        command = [runuser, '--user', account.pw_name, '--preserve-environment', '--'] + command
    return command, env, home
