import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(sys.platform != 'linux', reason='Linux desktop integration')

from file_picker import desktop_account, download_directory, portal_launch


def test_localized_downloads(tmp_path):
    folder = tmp_path / '다운로드'
    folder.mkdir()
    (tmp_path / '.config').mkdir()
    (tmp_path / '.config/user-dirs.dirs').write_text('XDG_DOWNLOAD_DIR="$HOME/다운로드"\n')
    assert download_directory(tmp_path) == folder


def test_missing_downloads_falls_back_to_user_home(tmp_path):
    assert download_directory(tmp_path) == tmp_path


def test_root_uses_pkexec_user_not_root():
    with patch('file_picker.os.getuid', return_value=0), patch('file_picker.os.geteuid', return_value=0), \
         patch.dict('os.environ', {'PKEXEC_UID': '1000'}), patch('pwd.getpwuid') as lookup:
        desktop_account()
        lookup.assert_called_once_with(1000)


def test_root_without_desktop_user_fails_clearly():
    with patch('file_picker.os.getuid', return_value=0), patch('file_picker.os.geteuid', return_value=0), \
         patch.dict('os.environ', {}, clear=True), patch('file_picker.Path.read_text', return_value='4294967295'):
        with pytest.raises(RuntimeError, match='로그인 사용자'):
            desktop_account()


def test_portal_uses_user_bus_and_unbundled_libraries(tmp_path):
    (tmp_path / 'Downloads').mkdir()
    user = SimpleNamespace(pw_name='operator', pw_uid=1000, pw_dir=str(tmp_path))
    with patch('file_picker.desktop_account', return_value=user), patch('file_picker.os.geteuid', return_value=0), \
         patch('file_picker.shutil.which', return_value='/usr/sbin/runuser'), \
         patch.dict('os.environ', {'HOME': '/root', 'LD_LIBRARY_PATH': '/bundled/qt', 'PYTHONHOME': '/bundled/python'}):
        command, env, cwd = portal_launch(0x123)
    assert command[:6] == ['/usr/sbin/runuser', '--user', 'operator', '--preserve-environment', '--', '/usr/bin/python3']
    assert command[-2:] == ['x11:123', str(tmp_path / 'Downloads')]
    assert env['HOME'] == str(tmp_path)
    assert env['DBUS_SESSION_BUS_ADDRESS'] == 'unix:path=/run/user/1000/bus'
    assert 'LD_LIBRARY_PATH' not in env and 'PYTHONHOME' not in env
    assert cwd == tmp_path


def test_remember_last_selected_folder(tmp_path):
    selected = tmp_path / 'images'
    selected.mkdir()
    user = SimpleNamespace(pw_name='operator', pw_uid=1000, pw_dir=str(tmp_path))
    with patch('file_picker.desktop_account', return_value=user), patch('file_picker.os.geteuid', return_value=1000):
        command, _, _ = portal_launch(1, selected)
    assert command[-1] == str(selected)
