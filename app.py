from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal, QStandardPaths, QProcess, QProcessEnvironment
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                               QProgressBar, QVBoxLayout, QWidget)

from file_picker import portal_launch
from privileges import elevation_command, restriction_reason
from core import Cancelled, PreparedImage, flash_stream, prepare_image
from devices import Device, discover, elevated, open_device, require_same, safely_eject


def capacity(size):
    return f'{size / 1024 ** 3:.1f} GiB'


class Worker(QThread):
    result = Signal(object)
    error = Signal(str)
    progress = Signal(str, int, int)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.last = 0

    def report(self, phase, done, total):
        now = time.monotonic()
        if now - self.last >= .10 or done == total:
            # Qt int is 32-bit; transmit progress as basis points, not image bytes.
            self.progress.emit(phase, int(done * 10000 / total) if total else 0, 10000)
            self.last = now

    def run(self):
        try:
            self.result.emit(self.fn(self.report))
        except Exception as exc:
            logging.exception('Operation failed')
            self.error.emit(str(exc))


class CardGauge(QWidget):
    def __init__(self):
        super().__init__()
        self.value = 0
        self.connected = False
        self.failed = False
        self.setFixedHeight(180)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # microSD body dimensions: 11 mm wide by 15 mm tall.
        width = 110
        height = width * 15 / 11
        x, y = (self.width() - width) / 2, (self.height() - height) / 2
        p.setPen(QPen(QColor('#34383b' if self.connected else '#c9cdd0'), 1.5))
        p.setBrush(QColor('#34383b' if self.connected else '#f5f5f5'))
        outline = QPainterPath()
        radius, bevel = 5, 24
        outline.moveTo(x + radius, y)
        outline.lineTo(x + width - bevel, y)
        outline.lineTo(x + width, y + bevel)
        outline.lineTo(x + width, y + height - radius)
        outline.quadTo(x + width, y + height, x + width - radius, y + height)
        outline.lineTo(x + radius, y + height)
        outline.quadTo(x, y + height, x, y + height - radius)
        outline.lineTo(x, y + radius)
        outline.quadTo(x, y, x + radius, y)
        outline.closeSubpath()
        p.drawPath(outline)
        if self.connected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor('#d2a85a'))
            for i in range(5):
                p.drawRoundedRect(int(x + (width - 59) / 2 + i * 13), int(y + 12), 7, 20, 2, 2)
            color = '#da6262' if self.failed else '#188c7b'
            p.setBrush(QColor(color))
            fill = max(0, int((height - 50) * self.value / 100))
            p.drawRoundedRect(int(x + 8), int(y + height - 8 - fill), width - 16, fill, 5, 5)
        p.end()


class Slot(QFrame):
    def __init__(self, number):
        super().__init__()
        self.setObjectName('slot')
        self.setMinimumHeight(464)
        self.device = None
        self.ejected = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        row = QHBoxLayout()
        title = QLabel(f'{number:02d}')
        title.setObjectName('slotTitle')
        self.check = QCheckBox('선택')
        self.check.setChecked(True)
        row.addWidget(title)
        row.addStretch()
        row.addWidget(self.check)
        layout.addLayout(row)
        self.combo = QComboBox()
        self.combo.setMinimumWidth(190)
        layout.addWidget(self.combo)
        self.gauge = CardGauge()
        layout.addWidget(self.gauge)
        self.percent = QLabel('—')
        self.percent.setObjectName('percent')
        self.percent.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.percent)
        self.state = QLabel('연결 대기')
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state.setObjectName('state')
        layout.addWidget(self.state)
        self.detail = QLabel('')
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(48)
        self.detail.setObjectName('muted')
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.detail)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 10000)
        self.progress.setValue(0)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        self.eject = QPushButton('제거')
        self.eject.setObjectName('danger')
        self.eject.setToolTip('이 카드 안전하게 제거')
        self.eject.setEnabled(False)
        layout.addWidget(self.eject, 0, Qt.AlignmentFlag.AlignHCenter)

    def reset(self, device):
        self.device = device
        self.ejected = False
        self.gauge.connected = bool(device and device.size)
        self.gauge.value = 0
        self.gauge.failed = False
        self.gauge.update()
        self.percent.setText('0%' if device and device.size else '—')
        self.state.setText(('카드 없음' if not device.size else ('사용 불가' if device.blocked else '준비')) if device else '연결 대기')
        if device:
            self.detail.setText(device.blocked if device.blocked and device.size else (f'{device.path}  ·  {capacity(device.size)}' if device.size else device.path))
            self.detail.setToolTip(f'{device.model}\n{device.path}\n{device.serial or "시리얼 없음"}\n{device.blocked}')
        else:
            self.detail.setText('')
            self.detail.setToolTip('')
        self.state.setStyleSheet('color: #525252;')
        self.progress.setValue(0)
        self.check.setEnabled(bool(device and not device.blocked))

    def update_progress(self, phase, value, total):
        percentage = value / 100
        self.state.setText(phase)
        self.state.setStyleSheet('color: #16705b;' if phase.startswith('완료') else 'color: #25282b;')
        self.percent.setText(f'{percentage:.0f}%')
        self.progress.setValue(value)
        self.gauge.value = percentage
        self.gauge.update()

    def error(self, message):
        self.state.setText('취소됨' if '취소' in message else '실패')
        self.state.setStyleSheet('color: #b43b32;')
        self.detail.setText(message)
        self.detail.setToolTip(message)
        self.gauge.failed = True
        self.gauge.update()


STYLE = '''
QMainWindow, QWidget { background: #fafafa; color: #25282b; font-family: "Noto Sans CJK KR", "Malgun Gothic", sans-serif; font-size: 13px; }
QFrame#slot { background: transparent; border: none; border-right: 1px solid #dedfe0; }
QFrame#slot[last="true"] { border-right: none; }
QFrame#imageBox { background: #f1f2f2; border: none; border-radius: 4px; }
QFrame#slot QLabel, QFrame#slot QCheckBox, QFrame#imageBox QLabel { background: transparent; border: none; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#muted { color: #6a6d70; }
QLabel#slotTitle { font-size: 16px; font-weight: 500; color: #6a6d70; }
QLabel#percent { font-size: 28px; font-weight: 500; }
QLabel#state { font-weight: 500; color: #525252; }
QPushButton { padding: 8px 16px; border: 1px solid #d3d5d6; border-radius: 4px; background: #fafafa; font-weight: 500; }
QPushButton:hover { background: #eceeee; }
QPushButton:focus, QComboBox:focus { border: 1px solid #62696d; }
QPushButton#primary { background: #187348; border: 1px solid #187348; color: white; padding: 12px 28px; }
QPushButton#primary:hover { background: #125c39; }
QPushButton#danger { background: #b83d35; border: 1px solid #b83d35; color: white; }
QPushButton#danger:hover { background: #9b302a; }
QPushButton#primary:focus, QPushButton#danger:focus { border-color: #171717; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled { background: #eeeeef; color: #929698; border-color: #e2e3e4; }
QComboBox { padding: 8px; background: #fafafa; border: 1px solid #dedfe0; border-radius: 4px; }
QProgressBar { background: #e4e6e6; border: none; border-radius: 2px; }
QProgressBar::chunk { background: #188c7b; border-radius: 2px; }
QCheckBox:disabled { color: #929698; }
QCheckBox::indicator { width: 16px; height: 16px; }
'''



class Window(QMainWindow):
    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.image: PreparedImage | None = None
        self.devices = []
        self.workers = set()
        self.busy = False
        self.scanning = False
        self.choosing_image = False
        self.last_image_directory = None
        self.closing = False
        self.cancel = threading.Event()
        self.pending = 0
        self.active_paths = set()
        self.ejecting = set()
        self.pending_eject = None
        self.ejected_ids = set()
        self.batch = None
        self.setWindowTitle('SD Flash' + (' — 데모' if demo else ''))
        self.resize(1080, 760)
        self.setMinimumSize(1020, 760)
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(24, 24, 24, 24)
        main.setSpacing(24)
        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel('SD Flash')
        title.setObjectName('title')
        titles.addWidget(title)
        header.addLayout(titles)
        header.addStretch()
        self.refresh = QPushButton('새로고침')
        self.refresh.clicked.connect(self.scan)
        header.addWidget(self.refresh)
        main.addLayout(header)
        self.mode = QPushButton('관리자로 실행') if not demo and not elevated() else QLabel('데모' if demo else '')
        if isinstance(self.mode, QPushButton):
            self.mode.clicked.connect(self.request_admin)
        self.mode.setObjectName('muted')
        self.mode.setToolTip('실제 장치에는 기록하지 않습니다' if demo else '실제 기록은 관리자 권한으로 실행하세요')
        header.insertWidget(1, self.mode)
        box = QFrame()
        box.setObjectName('imageBox')
        img = QHBoxLayout(box)
        img.setContentsMargins(16, 12, 16, 12)
        info = QVBoxLayout()
        self.image_name = QLabel('이미지 미선택')
        self.image_name.setStyleSheet('font-size: 14px; font-weight: 500;')
        self.image_info = QLabel('')
        self.image_info.setObjectName('muted')
        self.image_info.hide()
        self.image_bar = QProgressBar()
        self.image_bar.setRange(0, 10000)
        self.image_bar.setFixedHeight(4)
        self.image_bar.setTextVisible(False)
        self.image_bar.hide()
        info.addWidget(self.image_name)
        info.addWidget(self.image_info)
        info.addWidget(self.image_bar)
        img.addLayout(info, 1)
        self.load = QPushButton('이미지 선택')
        self.load.clicked.connect(self.choose_image)
        img.addWidget(self.load)
        main.addWidget(box)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.slots = [Slot(i + 1) for i in range(4)]
        self.slots[-1].setProperty('last', True)
        for slot in self.slots:
            row.addWidget(slot, 1)
            slot.combo.currentIndexChanged.connect(lambda index, s=slot: self.change_device(s))
            slot.check.toggled.connect(self.controls)
            slot.eject.clicked.connect(lambda checked=False, s=slot: self.eject_slot(s))
        main.addLayout(row, 1)
        footer = QHBoxLayout()
        self.status = QLabel('장치 검색 중')
        self.status.setWordWrap(True)
        self.status.setObjectName('muted')
        footer.addWidget(self.status, 1)
        self.stop = QPushButton('중지')
        self.stop.setObjectName('danger')
        self.stop.setToolTip('진행 중인 전체 작업 중지')
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self.cancel_work)
        footer.addWidget(self.stop)
        self.flash = QPushButton('선택한 카드 기록')
        self.flash.setObjectName('primary')
        self.flash.clicked.connect(self.start_flash)
        footer.addWidget(self.flash)
        main.addLayout(footer)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.scan)
        self.timer.start(5000)
        self.scan()
        self.controls()

    def prompt_admin(self):
        if self.demo or elevated():
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle('관리자 인증')
        reason = restriction_reason()
        dialog.setText('SD 카드 기록에는 관리자 인증이 필요합니다')
        dialog.setInformativeText(reason or '관리자로 실행하면 운영체제 인증창에서 비밀번호를 입력합니다. 보기 전용에서는 기록할 수 없습니다.')
        retry = dialog.addButton('관리자로 실행', QMessageBox.ButtonRole.AcceptRole)
        retry.setEnabled(not bool(reason))
        view = dialog.addButton('보기 전용', QMessageBox.ButtonRole.RejectRole)
        quit_button = dialog.addButton('종료', QMessageBox.ButtonRole.DestructiveRole)
        dialog.setDefaultButton(view if reason else retry)
        dialog.exec()
        if dialog.clickedButton() == retry:
            self.request_admin()
        elif dialog.clickedButton() == quit_button:
            self.close()

    def request_admin(self):
        if self.busy or self.ejecting:
            return
        if getattr(self, 'auth_process', None) and self.auth_process.state() != QProcess.ProcessState.NotRunning:
            return
        try:
            command = elevation_command()
        except RuntimeError as exc:
            QMessageBox.warning(self, '관리자 실행 불가', str(exc))
            return
        self.auth_process = QProcess(self)
        self.auth_output = b''
        self.auth_ready = False
        self.auth_process.readyReadStandardOutput.connect(self.auth_started)
        self.auth_process.finished.connect(self.auth_finished)
        self.auth_process.errorOccurred.connect(lambda error: self.auth_failed(self.auth_process.errorString()))
        self.mode.setEnabled(False)
        self.status.setText('관리자 인증 대기')
        self.auth_process.start(command[0], command[1:])

    def auth_started(self):
        self.auth_output += bytes(self.auth_process.readAllStandardOutput())
        if b'SD_FLASH_ADMIN_READY' in self.auth_output and not self.auth_ready:
            self.auth_ready = True
            self.timer.stop()
            self.hide()
            if self.image:
                self.image.cleanup()
                self.image = None

    def auth_failed(self, message):
        if self.auth_ready:
            return
        self.mode.setEnabled(True)
        self.status.setText('관리자 인증 실패 · 보기 전용')
        QMessageBox.warning(self, '관리자 인증 실패', message or '인증이 취소되었거나 거부되었습니다.')

    def auth_finished(self, code, status):
        if self.auth_ready:
            self.close()
        else:
            self.auth_failed(bytes(self.auth_process.readAllStandardError()).decode('utf-8', errors='replace').strip())

    def launch(self, fn, result, error, progress=None):
        worker = Worker(fn)
        self.workers.add(worker)
        worker.result.connect(result)
        worker.error.connect(error)
        if progress:
            worker.progress.connect(progress)
        worker.finished.connect(lambda: self.worker_done(worker))
        worker.start()

    def worker_done(self, worker):
        self.workers.discard(worker)
        worker.deleteLater()
        if self.closing and not self.workers:
            self.close()

    def controls(self):
        for slot in self.slots:
            if slot.device and slot.device.identity in self.ejected_ids and not slot.ejected:
                self.mark_ejected(slot)
        selected = [s for s in self.slots if s.device and not s.ejected and not s.device.blocked and s.check.isChecked()]
        self.flash.setText(f'{len(selected)}개 기록' if selected else '기록')
        self.flash.setEnabled(bool(self.image and selected and not self.busy and not self.scanning and not self.ejecting and (self.demo or elevated())))
        self.load.setEnabled(not self.busy and not self.ejecting)
        self.refresh.setEnabled(not self.busy and not self.scanning and not self.ejecting)
        self.stop.setEnabled(self.busy and not self.cancel.is_set())
        self.stop.setVisible(self.busy)
        for s in self.slots:
            s.combo.setEnabled(not self.busy and not self.ejecting)
            s.check.setEnabled(not self.busy and not self.ejecting and bool(s.device and not s.ejected and not s.device.blocked))
            s.eject.setEnabled(bool(s.device and s.device.size and not s.device.blocked and not s.ejected
                                   and s.device.path not in self.active_paths and not self.ejecting
                                   and not self.closing
                                   and (not self.busy or self.pending > 0) and (self.demo or elevated())))

    def scan(self):
        if self.busy or self.scanning or self.ejecting or self.closing:
            return
        self.scanning = True
        self.controls()
        if self.demo:
            devices = [Device(f'DEMO:{i}', f'Virtual SD Reader {i+1}', 32 * 1024**3,
                              f'DEMO-{i+1:04}', f'demo-{i}') for i in range(4)]
            self.on_devices(devices)
        else:
            self.launch(lambda report: discover(), self.on_devices, self.scan_failed)

    def finish_scan(self):
        self.scanning = False
        if self.pending_eject is None:
            return True
        device = self.pending_eject
        self.pending_eject = None
        if self.closing:
            self.ejecting.discard(device.path)
        else:
            # Finish the scan before opening the device. The eject worker
            # revalidates the originally selected device before removing it.
            self.launch_eject(device)
        return False

    def scan_failed(self, message):
        if not self.finish_scan():
            return
        self.devices = []
        for slot in self.slots:
            slot.combo.blockSignals(True)
            slot.combo.clear()
            slot.combo.addItem('장치 확인 실패', None)
            slot.combo.blockSignals(False)
            slot.reset(None)
        self.status.setText(f'장치 검색 실패: {message}')
        self.controls()

    def on_devices(self, devices):
        if not self.finish_scan():
            return
        self.devices = devices
        self.ejected_ids.intersection_update(d.identity for d in devices)
        assigned = {s.device.identity for s in self.slots if s.device and any(d.identity == s.device.identity for d in devices)}
        available = [d for d in devices if d.identity not in assigned]
        for slot in self.slots:
            old = slot.device
            device = next((d for d in devices if old and d.identity == old.identity), None)
            if device is None and available:
                device = available.pop(0)
            slot.combo.blockSignals(True)
            slot.combo.clear()
            slot.combo.addItem('장치 선택', None)
            for d in devices:
                slot.combo.addItem(f'{d.model} · {d.path}', d)
            slot.combo.setCurrentIndex(next((i + 1 for i, d in enumerate(devices) if d == device), 0))
            slot.combo.blockSignals(False)
            if old != device:
                keep_removed = slot.ejected and (device is None or (old and device.path == old.path and not device.size))
                slot.reset(device)
                if keep_removed:
                    self.mark_ejected(slot)
        if not self.batch:
            self.status.setText(f'카드 {sum(bool(d.size) and not d.blocked for d in devices)} / 리더기 {len(devices)}')
        self.controls()

    def change_device(self, slot):
        device = slot.combo.currentData()
        if slot.ejected and slot.device == device:
            return
        slot.reset(device)
        self.controls()

    def choose_image(self):
        if self.busy or self.ejecting or self.choosing_image:
            return
        if sys.platform != 'linux':
            folder = str(self.last_image_directory or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))
            name, _ = QFileDialog.getOpenFileName(self, '이미지 선택', folder, 'Disk images (*.img.zst *.img)')
            if name:
                self.last_image_directory = Path(name).parent
                self.load_image(Path(name))
            return
        try:
            command, env, home = portal_launch(int(self.winId()), self.last_image_directory)
        except Exception as exc:
            QMessageBox.warning(self, '파일 선택창 오류', str(exc))
            return
        self.choosing_image = True
        self.centralWidget().setEnabled(False)
        self.picker = QProcess(self)
        environment = QProcessEnvironment()
        for key, value in env.items():
            environment.insert(key, value)
        self.picker.setProcessEnvironment(environment)
        self.picker.setWorkingDirectory(str(home))
        self.picker.finished.connect(self.image_picked)
        self.picker.errorOccurred.connect(lambda error: self.picker_failed(self.picker.errorString()))
        self.picker.start(command[0], command[1:])

    def picker_failed(self, message):
        if not self.choosing_image:
            return
        self.choosing_image = False
        self.centralWidget().setEnabled(True)
        QMessageBox.warning(self, '파일 선택창 오류',
                            'GNOME 파일 선택창을 열지 못했습니다. python3-gi와 xdg-desktop-portal-gnome 설치를 확인하세요.\n\n' + message)

    def image_picked(self, code, status):
        if not self.choosing_image:
            return
        if code not in (0, 1):
            self.picker_failed(bytes(self.picker.readAllStandardError()).decode('utf-8', errors='replace').strip())
            return
        self.choosing_image = False
        self.centralWidget().setEnabled(True)
        if code == 0:
            try:
                name = json.loads(bytes(self.picker.readAllStandardOutput()))['path']
                path = Path(name)
                if not path.is_absolute() or not path.is_file():
                    raise ValueError('선택한 파일을 읽을 수 없습니다.')
            except (ValueError, KeyError, TypeError) as exc:
                QMessageBox.warning(self, '이미지 선택 오류', str(exc))
                return
            self.last_image_directory = path.parent
            self.load_image(path)

    def load_image(self, path):
        self.busy = True
        self.cancel.clear()
        self.image_bar.show()
        self.image_bar.setValue(0)
        self.image_name.setText(path.name)
        self.image_info.setText('준비 중')
        self.image_info.show()
        self.status.setText('이미지 준비 중')
        self.controls()
        self.launch(lambda report: prepare_image(path, self.cancel, report), self.image_ready,
                    self.image_failed, lambda phase, value, total: self.image_bar.setValue(value))

    def image_ready(self, image):
        if self.image:
            self.image.cleanup()
        self.image = image
        self.busy = False
        self.image_name.setText(image.name)
        self.image_name.setToolTip(image.name)
        self.image_info.setText(f'{capacity(image.size)}')
        self.image_info.setToolTip(f'SHA-256: {image.sha256}')
        self.image_info.show()
        self.image_bar.hide()
        self.status.setText('준비 완료')
        self.controls()

    def image_failed(self, message):
        self.busy = False
        if self.image:
            self.image.cleanup()
            self.image = None
        self.image_name.setText('이미지 준비 실패')
        self.image_info.hide()
        self.image_bar.hide()
        self.status.setText(message)
        self.controls()

    def start_flash(self):
        slots = [s for s in self.slots if s.device and not s.ejected and s.check.isChecked() and not s.device.blocked]
        if self.busy or self.choosing_image or self.ejecting or self.scanning or not self.image or not slots:
            return
        if len({s.device.path for s in slots}) != len(slots):
            QMessageBox.warning(self, '중복 장치', '한 장치를 여러 슬롯에 지정할 수 없습니다.')
            return
        if any(s.device.size < self.image.size or self.image.size % s.device.sector for s in slots):
            QMessageBox.warning(self, '용량 / 섹터 확인', '선택한 카드 중 이미지보다 작거나 섹터 크기가 맞지 않는 장치가 있습니다.')
            return
        details = '\n'.join(f'• {s.device.path} / {s.device.model} / {capacity(s.device.size)} / {s.device.serial or "시리얼 없음"}' for s in slots)
        answer = QMessageBox.warning(self, '기록 대상 확인',
            f'{self.image.name}\n\n{details}\n\n' +
            ('데모 파일에 기록합니다. 실제 장치는 변경하지 않습니다.' if self.demo else '위 장치의 모든 기존 데이터가 삭제됩니다. 기록하시겠습니까?'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.busy = True
        self.cancel.clear()
        self.pending = len(slots)
        self.active_paths = {s.device.path for s in slots}
        self.batch = {'started': datetime.now().astimezone().isoformat(), 'demo': self.demo,
                      'image': self.image.name, 'sha256': self.image.sha256, 'bytes': self.image.size, 'results': []}
        self.status.setText(f'{self.pending}개 작업 중')
        self.controls()
        for slot in slots:
            slot.reset(slot.device)
            slot.check.setEnabled(False)
            slot.state.setText('장치 확인 중')
            self.launch(lambda report, d=slot.device: self.flash_one(d, report),
                        lambda result, s=slot: self.slot_done(s, None),
                        lambda message, s=slot: self.slot_done(s, message), slot.update_progress)

    def flash_one(self, device, report):
        if self.demo:
            with tempfile.TemporaryFile('w+b') as target:
                flash_stream(self.image, target, device.size, device.sector, self.cancel, report)
        else:
            with open_device(device) as target:
                flash_stream(self.image, target, device.size, device.sector, self.cancel, report)

    def slot_done(self, slot, error):
        self.active_paths.discard(slot.device.path)
        if error:
            slot.error(error)
        else:
            slot.update_progress('완료 · 검증 통과', 10000, 10000)
        self.batch['results'].append({'device': slot.device.path, 'serial': slot.device.serial,
                                      'identity': slot.device.identity, 'success': not error, 'error': error})
        self.pending -= 1
        self.controls()
        if self.pending == 0:
            self.busy = False
            self.batch['finished'] = datetime.now().astimezone().isoformat()
            good = sum(r['success'] for r in self.batch['results'])
            self.status.setText(f'작업 종료 · 성공 {good}개 / 실패·취소 {len(self.batch["results"]) - good}개')
            try:
                log_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)) / 'logs'
                log_dir.mkdir(parents=True, exist_ok=True)
                log = log_dir / f'batch-{datetime.now():%Y%m%d-%H%M%S-%f}.json'
                log.write_text(json.dumps(self.batch, ensure_ascii=False, indent=2), encoding='utf-8')
                self.status.setToolTip(f'작업 기록: {log}')
            except OSError as exc:
                self.status.setText(self.status.text() + f' · 로그 저장 실패: {exc}')
            self.controls()

    def eject_slot(self, slot):
        self.controls()
        if not slot.eject.isEnabled():
            return
        device = slot.device
        self.ejecting.add(device.path)
        slot.state.setText('제거 중')
        self.controls()
        if self.scanning:
            self.pending_eject = device
        else:
            self.launch_eject(device)

    def launch_eject(self, device):
        self.launch(lambda report: None if self.demo else safely_eject(device),
                    lambda result: self.eject_done(device, None),
                    lambda message: self.eject_done(device, message))

    def mark_ejected(self, slot):
        if slot.device and slot.device.size:
            self.ejected_ids.add(slot.device.identity)
        slot.ejected = True
        slot.state.setText('제거 가능')
        slot.state.setStyleSheet('color: #16705b;')
        slot.gauge.connected = False
        slot.gauge.value = 0
        slot.gauge.update()
        slot.percent.setText('—')
        slot.eject.setEnabled(False)

    def eject_done(self, device, error):
        self.ejecting.discard(device.path)
        for slot in self.slots:
            if slot.device and slot.device.path == device.path:
                if error:
                    slot.state.setText('제거 실패')
                    slot.state.setStyleSheet('color: #b43b32;')
                    slot.detail.setText(error)
                    slot.detail.setToolTip(error)
                else:
                    self.mark_ejected(slot)
        self.controls()

    def cancel_work(self):
        self.cancel.set()
        self.status.setText('중지 중')
        self.controls()

    def closeEvent(self, event):
        if self.choosing_image:
            self.choosing_image = False
            self.picker.terminate()
            if not self.picker.waitForFinished(1000):
                self.picker.kill()
                self.picker.waitForFinished(1000)
            self.centralWidget().setEnabled(True)
        if self.workers:
            if not self.closing:
                result = QMessageBox.question(self, '종료', '진행 중인 작업을 취소하고 종료하시겠습니까? 기록 중인 카드는 다시 기록해야 합니다.',
                                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
                if result != QMessageBox.StandardButton.Yes:
                    event.ignore()
                    return
            self.closing = True
            self.timer.stop()
            self.cancel_work()
            event.ignore()
            return
        self.timer.stop()
        if self.image:
            self.image.cleanup()
        event.accept()


def main():
    parser = argparse.ArgumentParser(description='SD Flash')
    parser.add_argument('--demo', action='store_true', help='Use virtual devices; never write physical devices')
    parser.add_argument('--screenshot', type=Path, help='Save a demo screenshot and exit')
    parser.add_argument('--elevated-child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('JAEWOOK6488.SDFlash')

    app = QApplication(sys.argv[:1])
    app.setApplicationName('SD Flash')
    app.setDesktopFileName('sd-flash')
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / 'packaging' / 'sd-flash.svg')))
    app.setOrganizationName('SD Flash')
    app.setStyleSheet(STYLE)
    window = Window(demo=args.demo or bool(args.screenshot))
    window.show()
    if args.elevated_child and elevated():
        print('SD_FLASH_ADMIN_READY', flush=True)
    elif not args.demo and not args.screenshot and not elevated():
        QTimer.singleShot(0, window.prompt_admin)
    if args.screenshot:
        def capture():
            window.grab().save(str(args.screenshot))
            window.close()
        QTimer.singleShot(700, capture)
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
