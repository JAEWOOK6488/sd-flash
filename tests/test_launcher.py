import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), reason='Linux user launcher')
@pytest.mark.parametrize('restricted,argument', [(True, None), (False, None), (False, '--demo')])
def test_launcher_opens_gui_when_elevation_unavailable(tmp_path, restricted, argument):
    appdir = tmp_path / 'AppDir'
    binary = appdir / 'usr/bin/SD-Flash'
    binary.parent.mkdir(parents=True)
    binary.write_text('#!/bin/sh\nprintf "GUI opened\\n"\n')
    binary.chmod(0o755)
    launcher = appdir / 'AppRun'
    shutil.copy2(Path(__file__).parents[1] / 'packaging/AppRun', launcher)
    stubs = tmp_path / 'tools'
    stubs.mkdir()
    grep = stubs / 'grep'
    grep.write_text(f'#!/bin/sh\nexit {0 if restricted else 1}\n')
    grep.chmod(0o755)
    pkexec = stubs / 'pkexec'
    pkexec.write_text('#!/bin/sh\necho "authentication unavailable" >&2\nexit 126\n')
    pkexec.chmod(0o755)
    env = dict(os.environ, PATH=f'{stubs}:{os.environ["PATH"]}', APPIMAGE='/unused.AppImage')
    result = subprocess.run([str(launcher)] + ([argument] if argument else []),
                            env=env, text=True, capture_output=True, timeout=5)
    assert result.returncode == 0
    assert result.stdout.strip() == 'GUI opened'
    assert ('authentication unavailable' in result.stderr) == (not restricted and not argument)
