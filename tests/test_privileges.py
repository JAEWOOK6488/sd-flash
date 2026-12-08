import sys
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(sys.platform != 'linux', reason='Linux desktop integration')

from privileges import elevation_command, restriction_reason


def test_restricted_context_never_attempts_elevation():
    with patch('privileges.os.name', 'posix'), patch('privileges.Path.read_text', return_value='NoNewPrivs:\t1\n'):
        assert restriction_reason()
        with pytest.raises(RuntimeError, match='차단'):
            elevation_command()


def test_appimage_auth_uses_os_dialog_without_password_argument():
    with patch('privileges.os.name', 'posix'), patch('privileges.restriction_reason', return_value=''), \
         patch('privileges.shutil.which', return_value='/usr/bin/pkexec'), \
         patch.dict('os.environ', {'APPIMAGE': '/tmp/SD Flash.AppImage', 'DISPLAY': ':0', 'XAUTHORITY': '/tmp/auth'}):
        command = elevation_command()
    assert command[0] == '/usr/bin/pkexec'
    assert command[-2:] == ['/tmp/SD Flash.AppImage', '--elevated-child']
    assert 'APPIMAGE_EXTRACT_AND_RUN=1' in command
    assert not any('password' in arg.lower() for arg in command)
