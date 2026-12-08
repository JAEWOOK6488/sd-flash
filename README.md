# SD Flash

Windows / Ubuntu 생산 현장에서 최대 4개의 SD 카드를 동시에 기록하는 PySide6 데스크톱 앱입니다. 여러 리더기에 연결된 카드를 한 화면에서 기록하고 검증합니다.

![SD Flash](preview.png)

## 제공 기능

- 4개의 슬롯, 장치 모델·경로·용량·시리얼, 연결 상태 표시
- 5초 간격 자동 검색, 수동 새로고침, 슬롯별 대상 선택
- `.img` 및 `.img.zst` 불러오기, 임시 파일 준비, SHA-256 계산
- 최대 4개 병렬 기록, 슬롯별 기록 / 동기화 / 검증 / 완료 / 실패 표시
- 기록 직전 대상 목록과 데이터 삭제 확인, 기본 응답은 취소
- 전체 이미지 범위를 다시 읽어 SHA-256 비교. 검증을 생략할 수 없음
- 슬롯별 안전하게 제거, 작업 취소 및 JSON 결과 로그
- 실제 장치를 건드리지 않는 `--demo` 모드

슬롯은 논리적인 작업 슬롯입니다. 물리적 USB 포트 번호와 자동으로 일치하지 않습니다. 리더기를 하나씩 연결해 장치 경로와 시리얼을 확인하고 슬롯을 지정하세요. 다중 슬롯 리더기는 OS에 각 카드가 별도 디스크로 노출되어야 합니다. USB SSD·HDD·NVMe·고정 디스크는 기록에서 차단합니다. USB 장치는 이동식 속성과 카드 리더기 모델명이 함께 확인되어야 합니다. 불명확한 USB 어댑터는 기록을 허용하지 않습니다. 장치 정보는 하드웨어가 제공하므로 종류를 잘못 보고하는 어댑터까지 완벽히 판별할 수는 없습니다.

## AppImage 실행 (Ubuntu 24.04 x86-64)

[Releases](https://github.com/JAEWOOK6488/sd-flash/releases)에서 `SD-Flash-x86_64.AppImage`를 받습니다.

```bash
chmod +x SD-Flash-x86_64.AppImage
./SD-Flash-x86_64.AppImage
```

실행 시 관리자 인증을 요청합니다. 인증 취소·권한 상승 제한·인증 도구 미설치 시에는 관리자 인증 안내창이 표시됩니다. 명시적으로 `보기 전용`을 선택하거나 `관리자로 실행`으로 재시도할 수 있습니다. 비밀번호는 운영체제 인증창에서만 입력합니다. 실제 카드 기록·안전한 제거에는 관리자 권한이 필요합니다. 데모는 `./SD-Flash-x86_64.AppImage --demo`로 실행하며 실제 장치를 변경하지 않습니다.

FUSE가 없는 환경은 `APPIMAGE_EXTRACT_AND_RUN=1 ./SD-Flash-x86_64.AppImage`로 실행할 수 있습니다. 그래픽 데스크톱, X11/XWayland, polkit 인증 에이전트, `eject`가 필요합니다. GNOME 기본 파일 선택창은 시스템의 `python3-gi`, `xdg-desktop-portal`, `xdg-desktop-portal-gnome`을 사용합니다(일반 Ubuntu GNOME 설치에 포함). 관리자 실행 중에도 로그인 사용자의 다운로드 폴더에서 시작하고 마지막 선택 폴더를 기억합니다. Ubuntu 22.04용은 해당 환경에서 다시 빌드해야 합니다. AppImage는 Windows에서 실행되지 않습니다.

## 개발 실행

Python 3.10 이상이 필요합니다.

Ubuntu:

```bash
cd sd_flasher
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py --demo
# 실제 장치: polkit 관리자 인증창을 통해 실행
./run-ubuntu.sh
```

Ubuntu 데스크톱 환경과 X11/XWayland가 필요합니다. Qt xcb 관련 라이브러리가 없다면 `sudo apt install libxcb-cursor0 libxkbcommon-x11-0`으로 설치하세요. 디스플레이 접근이 거부되는 환경에서는 관리자가 X11 세션/인증 설정을 점검해야 합니다.

Windows PowerShell:

```powershell
cd sd_flasher
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --demo
```

실제 기록은 관리자 권한 PowerShell에서 같은 명령을 `--demo` 없이 실행하세요. 관리자 권한이 아니어도 장치 목록과 이미지 준비는 가능하지만 기록 버튼은 비활성화됩니다.

## 생산자용 배포 빌드

각 OS에서 직접 빌드해야 합니다. Linux에서 Windows EXE를 만드는 방식은 지원하지 않습니다.

Ubuntu x86-64 (권장 빌드 기준 Ubuntu 22.04/24.04, 배포할 가장 오래된 OS에서 빌드):

```bash
./build-appimage.sh
```

`dist/SD-Flash-x86_64.AppImage` 한 파일을 전달합니다. Python 설치는 필요 없습니다. 폴더형 빌드는 `./build-ubuntu.sh`로 만들 수 있습니다.

Windows 10/11 x64, Python이 설치된 빌드 PC:

```powershell
.\build-windows.ps1
```

`dist/SD-Flash-Windows.zip`을 전달합니다. 압축을 모두 푼 뒤 `SD-Flash.exe`를 실행합니다. UAC 관리자 권한 요청이 표시됩니다. 서명되지 않은 사내 앱이므로 조직의 배포 정책에 맞춰 코드 서명을 추가할 수 있습니다. 의존 라이선스(PySide6/Qt LGPL 등)는 실제 배포 시 함께 검토·제공해야 합니다.

## 작업 흐름

1. SD 카드와 리더기를 연결합니다. 연결된 장치가 슬롯에 표시됩니다.
2. `이미지 선택`에서 `system.img.zst` 같은 파일을 선택합니다.
3. 이미지 준비가 끝날 때까지 기다립니다. 압축 해제된 이미지 크기만큼 로컬 임시 공간이 필요합니다. raw `.img`도 변경 방지를 위해 복사합니다.
4. 기록할 슬롯의 체크박스를 선택합니다. 중복 장치 지정은 거부됩니다.
5. `N개 기록`을 누르고 대상 목록을 확인합니다.
6. 각 슬롯이 `완료 · 검증 통과`가 되면 해당 슬롯의 `제거`를 누릅니다.
7. `제거 가능` 표시를 확인하고 카드를 분리합니다. 다른 슬롯의 작업은 계속됩니다.

제거는 동기화와 마운트 해제 후 OS의 미디어 제거 명령을 사용합니다. 기록·검증 중인 카드는 제거할 수 없습니다. 리더기가 제거 명령을 지원하지 않거나 장치 사용 중이면 `제거 실패`로 표시합니다. USB 허브/부모 장치 전원을 끄는 명령은 사용하지 않습니다. Windows와 실제 리더기의 제거 동작은 하드웨어 검증이 필요합니다.

진행률은 기록과 검증 단계별로 각각 0–100%입니다. 한 장치가 실패해도 다른 장치의 작업은 계속됩니다. 기록 버튼은 초록색, 제거·중지 버튼은 빨간색입니다. 중지 버튼은 작업 중에 표시되며 진행 중인 전체 작업을 중지합니다. 취소된 카드는 정상 이미지로 간주하지 말고 다시 기록하세요. OS I/O가 멈춘 경우 취소는 해당 I/O가 반환된 다음 처리됩니다. USB 허브의 대역폭을 공유하므로 4개 병렬이 항상 4배 빠르지는 않습니다.

## 장치 보호와 제한

- USB / SD / MMC 후보 중 카드로 확인된 장치만 기록할 수 있습니다. SSD·HDD·NVMe·고정 디스크, 불명확한 USB 저장장치, 읽기 전용 장치는 차단합니다. Ubuntu 내장 슬롯은 sysfs에서 SD로 식별된 장치만 허용하며 eMMC와 부트 영역은 제외합니다. 보호 조건은 실제 장치 핸들을 열기 직전에도 다시 검사합니다.
- Ubuntu: 시스템·swap 마운트와 LVM/RAID를 차단합니다. `/media/`, `/run/media/`, `/mnt/` 아래 일반 마운트만 자동 해제합니다. 디스크 재연결을 확인하기 위해 Linux `diskseq`를 요구합니다(최신 Ubuntu 커널 권장).
- Windows: 부팅/시스템/오프라인 디스크를 차단합니다. 볼륨을 잠근 뒤 해제하고, 잠금 실패 시 기록하지 않습니다. 탐색기·백신 등 다른 프로세스가 사용 중이면 실패할 수 있습니다.
- 쓰기 직전 장치 ID와 크기를 재확인하고, Linux에서는 배타적 블록 장치 핸들을 사용합니다.
- 장치 용량은 압축 파일 크기가 아니라 압축 해제된 이미지 크기와 비교합니다.
- 이미지 크기가 논리 섹터 크기의 배수가 아니면 거부합니다. Zstandard 최대 윈도우는 512 MiB이며, 잘린 프레임/손상/후행 쓰레기 데이터는 거부합니다.
- 검증은 기록된 이미지 범위의 일치 여부입니다. 카드 전체 수명 검사나 이미지 자체의 부팅 가능성 검사는 아닙니다. 이미지 SHA-256은 외부의 공인 체크섬과 비교하는 기능이 아닙니다.
- 정상 종료 시 임시 이미지를 삭제합니다. 강제 종료 후 남은 `sd-flash-image-*.img`는 앱이 실행 중이지 않을 때 임시 폴더에서 정리할 수 있습니다.

## 작업 로그

Qt의 `AppLocalDataLocation` 아래 `logs/batch-*.json`에 이미지 SHA-256, 장치 ID, 시리얼, 시작/종료 시각 및 성공/실패 원인을 기록합니다. 작업 종료 상태에 마우스를 올리면 해당 로그 경로가 표시됩니다. 일반적으로 Ubuntu는 `~/.local/share/SD Flash/SD Flash`, Windows는 `%LOCALAPPDATA%/SD Flash/SD Flash`입니다. 관리자 계정 실행 시 그 계정의 저장 위치를 사용합니다.

## 검증 및 현재 배포 상태

```bash
.venv/bin/python -m pip install pytest
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
QT_QPA_PLATFORM=offscreen .venv/bin/python app.py --screenshot preview.png
```

파일 기반 자동 테스트는 압축/원본 이미지, 다중 Zstd 프레임, 손상/잘림, 부족한 용량, 섹터 불일치, 부분 쓰기, 취소, 검증 실패, 시스템 장치 제외, 재연결 감지 및 4슬롯 데모 병렬 작업을 다룹니다.

실제 SD 카드를 덮어쓰는 테스트는 수행하지 않았습니다. Windows Win32 I/O 및 Windows 패키징은 Windows 장비에서 검증이 필요합니다. 생산 배포 전에 폐기 가능한 카드로 양 OS에서 단일/4개 동시 기록, 리더기 분리, 사용 중인 볼륨, 취소, 재기록 및 대상 장비 부팅을 확인하세요. 현재 구현은 하드웨어 인수 시험 전 시험 배포 버전입니다. 이 작업에서 생성한 Ubuntu 바이너리는 Ubuntu 24.04 x86-64 / glibc 2.39 환경에서 빌드했고, offscreen GUI 실행을 확인했습니다. Ubuntu 22.04용은 해당 환경에서 다시 빌드하세요. 연결된 UHSII uSD Reader 4개를 읽기 전용 검색으로 확인했습니다.

Win32 볼륨 잠금 구현 참고: [Microsoft FSCTL_LOCK_VOLUME](https://learn.microsoft.com/en-us/windows/win32/api/winioctl/ni-winioctl-fsctl_lock_volume), [FSCTL_DISMOUNT_VOLUME](https://learn.microsoft.com/en-us/windows/win32/api/winioctl/ni-winioctl-fsctl_dismount_volume).

미디어 제거 API 참고: [Microsoft IOCTL_STORAGE_EJECT_MEDIA](https://learn.microsoft.com/en-us/windows/win32/api/winioctl/ni-winioctl-ioctl_storage_eject_media), [util-linux eject](https://kernel.googlesource.com/pub/scm/utils/util-linux/util-linux/+/master/sys-utils/eject.1.adoc).
