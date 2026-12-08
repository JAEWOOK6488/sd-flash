"""OS authentication only: this application never asks for or handles passwords."""
import os
import shutil
import sys
from pathlib import Path


def restriction_reason():
    if os.name != 'nt':
        try:
            if any(line.split() == ['NoNewPrivs:', '1'] for line in Path('/proc/self/status').read_text().splitlines()):
                return '현재 실행 경로에서 관리자 권한 상승이 차단되어 있습니다. 앱을 닫고 노트북 앱 메뉴의 SD Flash를 직접 실행하세요.'
        except OSError:
            pass
    return ''


def elevation_command():
    if os.name == 'nt':
        raise RuntimeError('Windows에서는 앱을 닫고 실행 파일을 우클릭한 뒤 관리자 권한으로 실행하세요.')
    reason = restriction_reason()
    if reason:
        raise RuntimeError(reason)
    pkexec = shutil.which('pkexec')
    if not pkexec:
        raise RuntimeError('관리자 인증 도구 pkexec가 없습니다. polkit 설치가 필요합니다.')
    command = [pkexec, 'env', f'DISPLAY={os.environ.get("DISPLAY", ":0")}',
               f'XAUTHORITY={os.environ.get("XAUTHORITY", str(Path.home() / ".Xauthority"))}',
               'QT_QPA_PLATFORM=xcb']
    if os.environ.get('APPIMAGE'):
        command += ['APPIMAGE_EXTRACT_AND_RUN=1', os.environ['APPIMAGE']]
    elif getattr(sys, 'frozen', False):
        command += [sys.executable]
    else:
        command += [sys.executable, str(Path(__file__).resolve().parent / 'app.py')]
    return command + ['--elevated-child']
