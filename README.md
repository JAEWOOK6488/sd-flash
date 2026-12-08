# SD Flash

SD 카드 최대 4개에 `.img` 또는 `.img.zst` 이미지를 동시에 기록합니다.

## 다운로드

[Releases](https://github.com/JAEWOOK6488/sd-flash/releases)

- **Windows 10/11 x64:** `SD-Flash.exe`
- **Ubuntu 24.04 x64:** `SD-Flash-x86_64.AppImage`

Windows는 실행 후 관리자 권한을 허용합니다. Ubuntu는 아래 명령으로 실행합니다.

```bash
chmod +x SD-Flash-x86_64.AppImage
APPIMAGE_EXTRACT_AND_RUN=1 ./SD-Flash-x86_64.AppImage
```

## 사용

1. SD 카드를 연결하고 이미지를 선택합니다.
2. 준비가 끝나면 대상을 확인하고 **기록**을 누릅니다.
3. 검증 완료 후 카드별 **제거**를 누르고 분리합니다.

**중지**는 진행 중인 전체 작업에 적용됩니다. 중지한 카드는 다시 기록하세요.
SSD·고정 디스크·종류가 불분명한 USB 장치는 기록에서 제외합니다.

현재 시험 배포 버전입니다. 생산 투입 전 실제 카드와 대상 장비에서 확인하세요.

## 빌드

Python 3.12 기준입니다.

- Windows: `./build-windows.ps1`
- Ubuntu: `./build-appimage.sh`

버전 태그를 올리면 GitHub Actions에서 두 OS를 빌드해 릴리스에 첨부합니다.
