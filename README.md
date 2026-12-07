



# Raspberry Pi 기반 웹캠 졸음 감지 시스템

https://github.com/user-attachments/assets/03795d15-e50e-4681-a983-90b6524934cc

USB 웹캠 영상에서 Dlib의 얼굴 특징점을 검출하고 양쪽 눈의 평균 EAR를 계산한다. 눈 감김 누적 시간에 따라 LED와 버저로 경고하며 Flask를 통해 웹 브라우저에서 영상과 상태를 확인할 수 있다.

## 실행 환경

- Raspberry Pi 4 (4GB), Raspberry Pi OS Lite 64-bit (aarch64)
- Python 3.13.5 (개발 환경 기준)
- USB 웹캠 (Logitech C270), LED 및 330Ω 저항, 버저
- LED: BCM GPIO 17 (물리 핀 11), 버저 제어: BCM GPIO 27 (물리 핀 13)
- 패시브, 액티브 버저에 상관없이 해당 코드를 사용할 수 있다. GPIO는 3.3V 논리이며 5V를 인가하지 않는다.

## 1. 저장소 다운로드

```bash
git clone https://github.com/JeonGeonHui/RPI4-project
cd RPI-4project
```

## 2. 시스템 패키지 및 가상환경 설치

```bash
sudo apt update
sudo apt install -y python3-venv python3-dev build-essential cmake swig liblgpio-dev wget bzip2
python3 -m venv .dlib-venv
source .dlib-venv/bin/activate
python -m pip install --upgrade pip
```

## 3. Python 라이브러리 설치

```bash
sudo apt install python3-opencv &&
sudo apt install python3-opencv python3-lgpio &&
python -m pip install -r requirements.txt
```

- `opencv 4.10.0`: 카메라 및 영상 처리
- `dlib 20.0.1`: 얼굴 및 눈 특징점 검출
- `Flask 3.1.3`: 실시간 웹 영상 전송
- `gpiozero 2.0.1 `, `lgpio 0.6`: GPIO 제어

Dlib은 Raspberry Pi에서 소스 빌드가 필요할 수 있으며 시간이 오래 걸릴 수 있다. 그러므로 미리 ARM64/Python 3.13용 `_dlib_pybind11.cpython-313-aarch64-linux-gnu.so`를 준비해두었다. 호환되는 해당 바이너리가 이미 있는 경우 프로젝트 폴더에 넣고 다음 명령으로 나머지 의존성만 설치할 수 있다.

```bash
python -m pip install opencv-python-headless Flask gpiozero lgpio
```

바이너리는 대상 CPU 아키텍처, CPython 버전, glibc 및 libstdc++ 버전과 호환되어야 한다. 설치 확인:

```bash
python -c "import cv2, _dlib_pybind11, flask, gpiozero, lgpio; print('OK')"
```

## 4. 얼굴 특징점 모델 다운로드

프로젝트 폴더에서 다음 명령을 실행한다. 모델이 이미 있다면 생략한다.

```bash
wget https://dlib.net/files/shape_predictor_68_face_landmarks.dat.bz2
bzip2 -d shape_predictor_68_face_landmarks.dat.bz2
```

`shape_predictor_68_face_landmarks.dat` 파일을 실행 시 현재 작업 폴더에 둔다.

## 5. 실행

```bash
cd ~/프로젝트폴더
source .dlib-venv/bin/activate
python camera_web.py
```

 패시브 버저를 사용할 경우 그대로 실행하면 된다. 액티브 버저의 경우 실행하기 앞서 코드의 `kBuzzerType`을 `passive`로 설정한다.

```bash
hostname -I
```

노트북 브라우저에서 `http://라즈베리파이_IP:5000`으로 접속한다. 브라우저 영상 스트리밍 요청이 시작되면 졸음 감지가 실행된다. Flask 개발 서버는 신뢰할 수 있는 로컬 네트워크에서만 사용한다.

## 6. 상태 및 경고

| 상태 | 기본 기준 |
| --- | --- |
| OPEN | 평균 EAR 0.25 이상 |
| HALF_CLOSED | 평균 EAR 0.19 이상 0.25 미만 |
| CLOSED | 평균 EAR 0.19 미만 |
| SLEEPING | 누적 감김 시간 10초 이상 |

반쯤 감긴 상태에서는 누적 시간을 유지한다. 눈을 완전히 뜬 상태가 기본 0.5초 이상 지속되면 초기화한다.  누적 3초부터 LED의 점멸 빈도가 증가하며 10초부터 LED가 계속 켜지고 버저가 작동한다. 수면 상태는 EAR 기반 추정이며 실제 수면을 확증하지 않는다. 또한 얼굴 검출 실패 시 누적된 눈 감은 시간이 초기화한다

## 참고

- [Dlib 설치 안내](https://dlib.net/compile.html)
- [GPIO Zero 설치 안내](https://gpiozero.readthedocs.io/en/latest/installing.html)
- [Dlib 모델](https://dlib.net/files/shape_predictor_68_face_landmarks.dat.bz2)
