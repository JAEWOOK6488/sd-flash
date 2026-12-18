import sys
from dataclasses import replace
from unittest.mock import patch

import pytest

from devices import Device, linux_devices, require_same


def disk(**kwargs):
    return {'path': '/dev/sdz', 'type': 'disk', 'size': 1024**3, 'model': 'Reader',
            'serial': 'test', 'tran': 'usb', 'rm': True, 'ro': False, 'log-sec': 512,
            'maj:min': '8:240', 'mountpoints': [None], **kwargs}


def scan(d):
    with patch('pathlib.Path.read_text', return_value='123'):
        return linux_devices({'blockdevices': [d]})


def test_internal_excluded():
    assert scan(disk(tran='sata', rm=False)) == []


@pytest.mark.parametrize('mount', ['/', '/boot', '/boot/efi', '/home', '[SWAP]', '/srv/data'])
def test_protected_mounts(mount):
    devices = scan(disk(children=[{'path': '/dev/sdz1', 'type': 'part', 'mountpoints': [mount]}]))
    assert devices[0].blocked


def test_removable_mount_allowed():
    devices = scan(disk(children=[{'path': '/dev/sdz1', 'type': 'part', 'mountpoints': ['/media/user/SD']}]))
    assert not devices[0].blocked
    assert devices[0].volumes == ('/dev/sdz1',)


def test_discover_requests_partition_tree():
    import json
    from devices import discover

    partition = {'path': '/dev/sdz1', 'type': 'part', 'mountpoints': ['/media/user/SD']}
    with patch('devices.platform.system', return_value='Linux'), \
         patch('devices.run', return_value=json.dumps({'blockdevices': [disk(children=[partition])]})) as command, \
         patch('pathlib.Path.read_text', return_value='123'):
        devices = discover()

    assert '--tree' in command.call_args.args[0]
    assert devices[0].volumes == ('/dev/sdz1',)


def test_raid_blocked():
    assert scan(disk(children=[{'path': '/dev/md0', 'type': 'raid1'}]))[0].blocked


def test_readonly_blocked():
    assert scan(disk(ro=True))[0].blocked


def test_no_identity_fails_closed():
    with patch('pathlib.Path.read_text', side_effect=OSError):
        assert linux_devices({'blockdevices': [disk()]})[0].blocked


@pytest.mark.parametrize('change', ['removed', 'replaced', 'protected', 'resized'])
def test_revalidate_before_write(change):
    expected = Device('/dev/sdz', 'Reader', 1024, '123', 'original')
    actual = {'removed': [], 'replaced': [replace(expected, identity='other')],
              'protected': [replace(expected, blocked='system')],
              'resized': [replace(expected, size=2048)]}[change]
    with patch('devices.discover', return_value=actual), pytest.raises(RuntimeError):
        require_same(expected)


def test_empty_reader_blocked():
    assert scan(disk(size=0))[0].blocked


def test_eject_permission_denied():
    from devices import safely_eject
    with patch('devices.elevated', return_value=False), patch('devices.run') as command:
        with pytest.raises(PermissionError):
            safely_eject(Device('/dev/sdz', 'Reader', 1024, '123', 'original'))
        command.assert_not_called()


def test_eject_changed_device_never_runs_command():
    from devices import safely_eject
    with patch('devices.elevated', return_value=True), patch('devices.discover', return_value=[]), patch('devices.run') as command:
        with pytest.raises(RuntimeError):
            safely_eject(Device('/dev/sdz', 'Reader', 1024, '123', 'original'))
        command.assert_not_called()


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux eject backend')
@pytest.mark.parametrize('fails', [False, True])
def test_linux_eject_sync_then_exclusive_eject(tmp_path, fails):
    import contextlib
    import subprocess
    from devices import safely_eject
    device = Device('/dev/sdz', 'Reader', 1024, '123', 'original')
    events = []

    @contextlib.contextmanager
    def opened(d):
        events.append('open')
        with (tmp_path / 'card').open('w+b') as stream:
            yield stream
        events.append('closed')

    def command(args):
        assert events == ['open', 'sync', 'closed']
        assert args == ['/usr/bin/eject', '--', '/dev/sdz']
        if fails:
            raise subprocess.CalledProcessError(1, args, stderr='busy')

    with patch('devices.elevated', return_value=True), patch('devices.require_same', return_value=device), \
         patch('devices.open_device', opened), patch('devices.os.fsync', side_effect=lambda fd: events.append('sync')), \
         patch('shutil.which', return_value='/usr/bin/eject'), patch('devices.run', side_effect=command):
        if fails:
            with pytest.raises(RuntimeError, match='제거 실패'):
                safely_eject(device)
        else:
            safely_eject(device)


@pytest.mark.parametrize('model,removable', [
    ('Samsung Portable SSD T7', False), ('NVMe Reader', True),
    ('USB SATA Reader', True), ('External HDD', False),
    ('Generic Storage Device', True), ('UHSII uSD Reader', False), ('', True),
])
def test_usb_ssd_and_unknown_bridges_are_blocked(model, removable):
    assert scan(disk(model=model, rm=removable))[0].blocked


def test_known_removable_sd_reader_allowed():
    assert not scan(disk(model='UHSII uSD Reader', rm=True))[0].blocked


@pytest.mark.parametrize('model,bus,removable', [
    ('USB SSD', 'USB', True), ('Reader', 'USB', False),
    ('USB Storage', 'USB', True), ('eMMC', 'MMC', False),
])
def test_windows_ssd_policy(model, bus, removable):
    from devices import windows_devices
    row = dict(path=r'\\.\PhysicalDrive3', model=model, size=1024, serial='s',
               identity='id', bus=bus, removable=removable)
    assert windows_devices([row])[0].blocked


@pytest.mark.parametrize('kind', ['MMC', 'SD'])
def test_native_sd_does_not_allow_emmc(kind):
    def sysfs_read(path, *args, **kwargs):
        return kind if path.parts[-2:] == ('device', 'type') else '123'
    with patch('pathlib.Path.read_text', sysfs_read):
        result = linux_devices({'blockdevices': [disk(path='/dev/mmcblk0', tran='', rm=False)]})
    assert bool(result[0].blocked) == (kind != 'SD')


def test_ssd_protection_checked_before_device_open():
    from devices import open_device
    expected = Device('/dev/sdz', 'Reader', 1024, '123', 'same')
    protected = replace(expected, blocked='SSD / HDD 보호 장치')
    with patch('devices.elevated', return_value=True), patch('devices.discover', return_value=[protected]), patch('devices.os.open') as opened:
        with pytest.raises(RuntimeError, match='보호'):
            with open_device(expected):
                pytest.fail('Protected device opened')
        opened.assert_not_called()


def test_mmc_boot_area_never_treated_as_sd_card():
    assert scan(disk(path='/dev/mmcblk0boot0', tran='mmc', rm=True))[0].blocked
