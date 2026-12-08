import threading
import time
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from app import Window


def pump(app, condition, timeout=15):
    deadline = time.monotonic() + timeout
    while not condition():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic() < deadline, 'UI worker timed out'
    app.processEvents()


def test_demo_batch(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = Window(demo=True)
    assert len(window.slots) == 4
    assert all(s.device for s in window.slots)
    source = tmp_path / 'demo.img'
    source.write_bytes(bytes(range(256)) * 32768)
    window.load_image(source)
    pump(app, lambda: not window.workers)
    assert window.image
    assert window.flash.isEnabled()
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: QMessageBox.StandardButton.Yes)
    window.start_flash()
    pump(app, lambda: not window.workers)
    assert len(window.batch['results']) == 4
    assert all(r['success'] for r in window.batch['results'])
    assert all(s.state.text() == '완료 · 검증 통과' for s in window.slots)
    window.close()
    assert not window.image.path.exists()


def test_slot_eject_and_duplicate_device_guard():
    app = QApplication.instance() or QApplication([])
    window = Window(demo=True)
    first, second = window.slots[:2]
    window.active_paths.add(first.device.path)
    window.busy = True
    window.pending = 1
    window.controls()
    assert not first.eject.isEnabled()
    assert second.eject.isEnabled()
    window.eject_slot(second)
    pump(app, lambda: not window.workers)
    assert second.state.text() == '제거 가능'
    assert not second.eject.isEnabled()
    # Completed medium cannot be selected again through a different slot.
    first.reset(second.device)
    window.controls()
    assert first.ejected
    assert not first.eject.isEnabled()
    window.busy = False
    window.pending = 0
    window.active_paths.clear()
    window.close()


def test_eject_failure_does_not_report_safe():
    app = QApplication.instance() or QApplication([])
    window = Window(demo=True)
    slot = window.slots[0]
    window.ejecting.add(slot.device.path)
    window.eject_done(slot.device, '장치 사용 중')
    assert slot.state.text() == '제거 실패'
    assert not slot.ejected
    assert slot.eject.isEnabled()
    window.close()


def test_eject_stays_available_while_a_scan_is_running(monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = Window(demo=True)
    slot = window.slots[0]
    device = slot.device
    window.demo = False
    monkeypatch.setattr('app.elevated', lambda: True)
    scan_started = threading.Event()
    finish_scan = threading.Event()
    ejected = []

    def discover():
        scan_started.set()
        assert finish_scan.wait(10)
        return []

    monkeypatch.setattr('app.discover', discover)
    monkeypatch.setattr('app.safely_eject', ejected.append)
    window.scan()
    try:
        pump(app, scan_started.is_set)
        assert slot.eject.isEnabled()
        slot.eject.click()
        assert slot.state.text() == '제거 중'
        assert not slot.eject.isEnabled()
        assert not ejected
    finally:
        finish_scan.set()
        pump(app, lambda: not window.workers)
        window.close()

    assert ejected == [device]
    assert slot.state.text() == '제거 가능'
    assert not slot.eject.isEnabled()


def test_native_picker_cancel_restores_controls():
    app = QApplication.instance() or QApplication([])
    window = Window(demo=True)
    window.choosing_image = True
    window.centralWidget().setEnabled(False)
    window.image_picked(1, None)
    assert not window.choosing_image
    assert window.centralWidget().isEnabled()
    assert window.image is None
    window.close()


def test_native_picker_selection_remembers_folder(tmp_path, monkeypatch):
    import json
    app = QApplication.instance() or QApplication([])
    window = Window(demo=True)
    source = tmp_path / '선택한 이미지.img'
    source.write_bytes(bytes(512))
    class Picker:
        def readAllStandardOutput(self):
            return json.dumps({'path': str(source)}).encode('utf-8')
    window.picker = Picker()
    window.choosing_image = True
    selected = []
    monkeypatch.setattr(window, 'load_image', selected.append)
    window.image_picked(0, None)
    assert selected == [source]
    assert window.last_image_directory == tmp_path
    assert not window.choosing_image
    window.close()
