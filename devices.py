"""Conservative Windows/Linux device discovery and exclusive raw-device access."""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
import platform
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Device:
    path: str
    model: str
    size: int
    serial: str
    identity: str
    sector: int = 512
    volumes: tuple[str, ...] = ()
    blocked: str = ''


def run(args: list[str]) -> str:
    result = subprocess.run(args, check=True, capture_output=True, text=True,
                            encoding='utf-8', timeout=30,
                            creationflags=0x08000000 if os.name == 'nt' else 0)
    return result.stdout


def descendants(node):
    yield node
    for child in node.get('children', []):
        yield from descendants(child)


def card_only_policy(model: str, bus: str, removable: bool, native_sd: bool = False) -> str:
    """Conservative allowlist; unknown USB bridges are never writable."""
    label = (model or '').lower()
    if re.search(r'ssd|nvme|sata|hdd|hard[ _-]?disk|solid[ _-]?state', label):
        return 'SSD / HDD 보호 장치'
    if native_sd or bus.lower() == 'sd' or (bus.lower() == 'mmc' and removable):
        return ''
    if bus.lower() != 'usb' or not removable:
        return '고정 디스크 보호 장치'
    if not re.search(r'reader|sd[ _-]?card|micro[ _-]?sd|mmc', label):
        return 'SD 카드 리더기 여부 불명확 — 기록 차단'
    return ''


def windows_devices(data: list[dict]) -> list[Device]:
    result = []
    for row in data:
        d = dict(row)
        bus = d.pop('bus', '')
        removable = d.pop('removable', False) is True
        protection = card_only_policy(d.get('model', ''), bus, removable)
        d['blocked'] = d.get('blocked') or protection
        d['serial'] = (d.get('serial') or '').strip()
        d['volumes'] = tuple(d.get('volumes') or [])
        result.append(Device(**d))
    return result


def linux_devices(data: dict) -> list[Device]:
    result = []
    for disk in data.get('blockdevices', []):
        if disk.get('type') != 'disk':
            continue
        if not (disk.get('tran') == 'usb' or disk.get('rm') or
                Path(disk['path']).name.startswith('mmcblk')):
            continue
        nodes = list(descendants(disk))
        native_sd = False
        name = Path(disk['path']).name
        if re.fullmatch(r'mmcblk[0-9]+', name):
            try:
                native_sd = (Path('/sys/class/block') / name / 'device/type').read_text().strip() == 'SD'
            except OSError:
                pass
        blocked = card_only_policy(disk.get('model') or '', disk.get('tran') or '', disk.get('rm') is True or disk.get('rm') == 1, native_sd)
        if name.startswith('mmcblk') and not native_sd:
            blocked = '내장 MMC / 부트 영역 보호 장치'
        if not disk.get('size'):
            blocked = '카드가 삽입되지 않았거나 용량을 읽을 수 없습니다.'
        for node in nodes:
            if node.get('ro'):
                blocked = '읽기 전용 장치'
            if node.get('type') not in ('disk', 'part'):
                blocked = 'LVM / RAID 등 사용 중인 장치'
            for mount in node.get('mountpoints') or []:
                if mount and not mount.startswith(('/media/', '/run/media/', '/mnt/')):
                    blocked = f'보호된 마운트: {mount}'
        name = Path(disk['path']).name
        sys = Path('/sys/class/block') / name
        try:
            # diskseq changes when a kernel device name is reused after unplugging.
            sequence = (sys / 'diskseq').read_text().strip()
            identity = f'{sys.resolve()}:{sequence}:{disk.get("maj:min")}:{disk.get("serial")}:{disk["size"]}'
        except OSError:
            identity = ''
            blocked = '장치 고유 식별 정보(diskseq)를 확인할 수 없습니다.'
        result.append(Device(disk['path'], (disk.get('model') or 'SD card reader').strip(),
                             int(disk.get('size') or 0), (disk.get('serial') or '').strip(),
                             identity, int(disk.get('log-sec') or 512),
                             tuple(n['path'] for n in nodes if any(n.get('mountpoints') or [])), blocked))
    return result


WINDOWS_SCAN = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
$hardware = @(Get-CimInstance Win32_DiskDrive)
$items = @(Get-Disk | Where-Object { $_.BusType -in @('USB','SD','MMC') } | ForEach-Object {
  $d = $_
  $hw = $hardware | Where-Object { $_.Index -eq $d.Number } | Select-Object -First 1
  $p = @(if ($d.Size -gt 0) { Get-Partition -DiskNumber $d.Number -ErrorAction Stop })
  $volumes = @($p | ForEach-Object { $_.AccessPaths } | Where-Object { $_ -match '^\\\\\?\\Volume\{' })
  [PSCustomObject]@{
    path = "\\.\PhysicalDrive$($d.Number)"; model = $d.FriendlyName
    size = [long]$d.Size; serial = $d.SerialNumber; identity = "$($d.UniqueId)|$($d.SerialNumber)|$($d.Size)"
    sector = $d.LogicalSectorSize; volumes = $volumes
    bus = [string]$d.BusType; removable = [bool]($hw -and $hw.MediaType -eq 'Removable Media')
    blocked = $(if ($d.IsBoot -or $d.IsSystem -or ($p | Where-Object { $_.IsBoot -or $_.IsSystem })) {'시스템 디스크'}
      elseif ($d.Size -eq 0) {'카드가 삽입되지 않았거나 용량을 읽을 수 없습니다.'} elseif ($d.IsReadOnly) {'읽기 전용 장치'} elseif ($d.IsOffline) {'오프라인 장치'}
      elseif (-not $d.UniqueId) {'장치 고유 ID 없음'} else {''})
  }
})
ConvertTo-Json -InputObject $items -Depth 5 -Compress
'''


def discover() -> list[Device]:
    if platform.system() == 'Linux':
        data = json.loads(run(['lsblk', '--json', '--tree', '--bytes', '--paths', '-o',
                              'PATH,TYPE,SIZE,MODEL,SERIAL,TRAN,RM,RO,MOUNTPOINTS,MAJ:MIN,LOG-SEC']))
        return linux_devices(data)
    if platform.system() == 'Windows':
        data = json.loads(run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', WINDOWS_SCAN]))
        return windows_devices(data)
    raise RuntimeError('Windows와 Ubuntu만 지원합니다.')


def require_same(expected: Device) -> Device:
    current = next((d for d in discover() if d.path == expected.path), None)
    if current is None or current.identity != expected.identity or current.size != expected.size:
        raise RuntimeError('장치가 제거되거나 변경되었습니다. 다시 선택하세요.')
    if current.blocked:
        raise RuntimeError(current.blocked)
    return current


def elevated() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin()) if os.name == 'nt' else os.geteuid() == 0


@contextlib.contextmanager
def open_device(expected: Device):
    if not elevated():
        raise PermissionError('실제 기록은 관리자 권한으로 실행해야 합니다.')
    current = require_same(expected)
    if os.name == 'nt':
        with windows_device(current) as stream:
            yield stream
        return
    import fcntl
    import struct
    for volume in reversed(current.volumes):
        run(['umount', '--', volume])
    current = require_same(expected)
    if current.volumes:
        raise RuntimeError('장치가 다시 마운트되었습니다. 파일 관리자 등을 닫고 재시도하세요.')
    fd = os.open(current.path, os.O_RDWR | os.O_EXCL | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISBLK(info.st_mode) or info.st_rdev != os.stat(current.path).st_rdev:
            raise RuntimeError('올바른 블록 장치가 아닙니다.')
        # Recheck after acquiring the kernel exclusive block-device claim.
        require_same(expected)
        size = struct.unpack('Q', fcntl.ioctl(fd, 0x80081272, bytes(8)))[0]
        if size != expected.size:
            raise RuntimeError('장치 용량이 변경되었습니다.')
        stream = os.fdopen(fd, 'r+b', buffering=0)
        fd = -1
        with stream:
            yield stream
    finally:
        if fd >= 0:
            os.close(fd)


@contextlib.contextmanager
def windows_device(device: Device):
    import msvcrt
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD,
                                       ctypes.POINTER(w.DWORD), w.LPVOID]
    kernel.DeviceIoControl.restype = w.BOOL
    handles = []

    def create(path):
        handle = kernel.CreateFileW(path, 0xC0000000, 3, None, 3, 0x80000000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def ioctl(handle, code, output=None):
        count = w.DWORD()
        if not kernel.DeviceIoControl(handle, code, None, 0, ctypes.byref(output) if output is not None else None,
                                      ctypes.sizeof(output) if output is not None else 0, ctypes.byref(count), None):
            raise ctypes.WinError(ctypes.get_last_error())

    try:
        for volume in device.volumes:
            handle = create(volume.rstrip('\\'))
            handles.append(handle)
            ioctl(handle, 0x00090018)  # FSCTL_LOCK_VOLUME; fail if another process is using it.
            ioctl(handle, 0x00090020)  # FSCTL_DISMOUNT_VOLUME, only after locking.
        require_same(device)
        handle = create(device.path)
        handles.append(handle)
        length = ctypes.c_longlong()
        ioctl(handle, 0x0007405C, length)  # IOCTL_DISK_GET_LENGTH_INFO
        if length.value != device.size:
            raise RuntimeError('장치 용량이 변경되었습니다.')
        require_same(device)
        fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
        handles.remove(handle)  # fd now owns the HANDLE.
        with os.fdopen(fd, 'r+b', buffering=0) as stream:
            yield stream
    finally:
        for handle in reversed(handles):
            kernel.CloseHandle(handle)


def safely_eject(expected: Device):
    """Eject one medium, never power off a USB parent/hub or force an unlock."""
    if not elevated():
        raise PermissionError('안전하게 제거하려면 관리자 권한으로 실행하세요.')
    current = require_same(expected)
    if os.name == 'nt':
        import msvcrt
        from ctypes import wintypes as w
        with open_device(current) as stream:
            stream.flush()
            os.fsync(stream.fileno())
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, w.LPVOID, w.DWORD,
                                               w.LPVOID, w.DWORD, ctypes.POINTER(w.DWORD), w.LPVOID]
            kernel.DeviceIoControl.restype = w.BOOL
            count = w.DWORD()
            # IOCTL_STORAGE_EJECT_MEDIA: addressed disk only; volume locks stay held.
            if not kernel.DeviceIoControl(msvcrt.get_osfhandle(stream.fileno()), 0x002D4808,
                                          None, 0, None, 0, ctypes.byref(count), None):
                raise ctypes.WinError(ctypes.get_last_error())
    elif platform.system() == 'Linux':
        import shutil
        eject = shutil.which('eject')
        if not eject:
            raise RuntimeError('eject가 설치되지 않았습니다. Ubuntu에서 eject 패키지를 설치하세요.')
        with open_device(current) as stream:
            stream.flush()
            os.fsync(stream.fileno())
        require_same(expected)
        # eject itself reacquires O_EXCL, unmounts partitions and issues media eject.
        # Do not use --force / --no-unmount or power-off (which can affect sibling slots).
        try:
            run([eject, '--', current.path])
        except subprocess.CalledProcessError as exc:
            reason = (exc.stderr or '').strip()
            raise RuntimeError(f'제거 실패: 장치 사용 중이거나 리더기가 제거 명령을 지원하지 않습니다. {reason}') from exc
    else:
        raise RuntimeError('Windows와 Ubuntu만 지원합니다.')
