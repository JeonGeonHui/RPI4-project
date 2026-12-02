
import cv2
import math
import time
import threading
import _dlib_pybind11 as dlib

from flask import Flask, Response
from gpiozero import LED, Buzzer, TonalBuzzer

# ==========================================
# 1. 설정
# ==========================================

kCameraIndex = 0
kWidth = 640
kHeight = 480
kPort = 5000

# BCM GPIO 번호 (물리 핀 번호와 다름)
kLedPin = 17
kBuzzerPin = 27

# active: 전압을 주면 소리가 나는 능동형
# passive: PWM 주파수가 필요한 수동형 피에조
kBuzzerType = "active"  # 버저 타입에 따라 "active 또는 passive"로 변경


# EAR 임계값
kClosedEAR = 0.19  # 눈을 감았을때
kOpenEAR = 0.25  # 눈을 떴을떄

# 상태 판정 시간 (초)
kLedStartSeconds = 3.0
kLedSlowHz = 1.0  # 초당 1회 점멸
kLedFastHz = 9.0  # 초당 9회 점멸
kSleepingSeconds = 10.0
kRecoverySeconds = 0.5

app = Flask(__name__)

# GPIO는 처음에 반드시 OFF 상태로 초기화
warning_led = LED(kLedPin, initial_value=False)
if kBuzzerType == "active":
    warning_buzzer = Buzzer(kBuzzerPin, initial_value=False)
elif kBuzzerType == "passive":
    warning_buzzer = TonalBuzzer(kBuzzerPin)
else:
    raise ValueError('kBuzzerType must be "active" or "passive"')

alarm_active = False
led_target = (False, 0.0)
led_lock = threading.Lock()
led_stop = threading.Event()


def blink_frequency(closed_time):
    progress = (closed_time - kLedStartSeconds) / (
        kSleepingSeconds - kLedStartSeconds
    )
    progress = max(0.0, min(1.0, progress))
    return kLedSlowHz + (kLedFastHz - kLedSlowHz) * progress


def led_worker():
    """영상 처리와 독립적으로 LED 점멸을 제어한다."""
    phase = 0.0
    previous_mode = None
    previous_time = time.monotonic()
    previous_hz = 0.0
    try:
        while not led_stop.is_set():
            now = time.monotonic()
            delta = now - previous_time
            previous_time = now
            with led_lock:
                sleeping, closed_time = led_target

            if sleeping:
                mode = "ON"
            elif closed_time >= kLedStartSeconds:
                mode = "BLINK"
            else:
                mode = "OFF"

            if mode == "BLINK":
                hz = blink_frequency(closed_time)
                if previous_mode != "BLINK":
                    phase = 0.0
                else:
                    phase = (phase + delta * previous_hz) % 1.0
                previous_hz = hz
                warning_led.value = phase < 0.5
            else:
                warning_led.value = mode == "ON"

            previous_mode = mode
            led_stop.wait(0.01)
    finally:
        warning_led.off()


def set_alarm(enabled, closed_time=0.0):
    """3초부터 LED 점멸, 10초부터 연속 점등 및 버저 작동."""
    global alarm_active, led_target
    with led_lock:
        led_target = (enabled, closed_time)

    # 버저는 상태가 바뀔 때만 제어
    if enabled == alarm_active:
        return

    if enabled:
        if kBuzzerType == "active":
            warning_buzzer.on()
        else:
            warning_buzzer.play(880.0)
        print("[GPIO] DANGER: LED FULL, BUZZER ON", flush=True)
    else:
        if kBuzzerType == "active":
            warning_buzzer.off()
        else:
            warning_buzzer.stop()
        print("[GPIO] BUZZER OFF", flush=True)

    alarm_active = enabled


# ==========================================
# 2. Dlib 초기화
# ==========================================

detector = dlib.get_frontal_face_detector()

predictor = dlib.shape_predictor(
    "shape_predictor_68_face_landmarks.dat"
)

camera = cv2.VideoCapture(
    kCameraIndex, cv2.CAP_V4L2
)

camera.set(
    cv2.CAP_PROP_FRAME_WIDTH, kWidth
)

camera.set(
    cv2.CAP_PROP_FRAME_HEIGHT, kHeight
)

if not camera.isOpened():
    raise RuntimeError("Camera connection failed")

# ==========================================
# 3. EAR 계산 함수
# ==========================================

def distance(p1, p2):
    return math.hypot(
        p1[0] - p2[0],
        p1[1] - p2[1]
    )


def calculate_ear(eye):
    vertical1 = distance(eye[1], eye[5])
    vertical2 = distance(eye[2], eye[4])
    horizontal = distance(eye[0], eye[3])

    if horizontal <= 0:
        return None

    return (
        (vertical1 + vertical2)
        / (2.0 * horizontal)
    )


# ==========================================
# 4. 졸음 상태 판정 클래스
# ==========================================

class DrowsinessDetector:

    def __init__(self):
        self.state = "OPEN"
        self.closed_time = 0.0
        self.last_update = None
        self.open_start = None

    def reset(self):
        self.state = "OPEN"
        self.closed_time = 0.0
        self.last_update = None
        self.open_start = None
    
    # 반쯤 감은 눈 확인하기
    def halfEAR_check(self, ear):
        return kOpenEAR > ear >= kClosedEAR
        
    def update(self, ear, now):

        if ear is None:
            self.reset()
            self.state = None
            return self.state, 0.0

        if self.last_update is None:
            self.last_update = now

        delta = now - self.last_update
        self.last_update = now
        
        if ear < kClosedEAR:
            self.closed_time += delta

        elif self.halfEAR_check(ear):
            # 반쯤 감겼다면 누적 시간 유지
            pass

        else:
            # 완전히 눈을 뜬 경우
            if self.open_start is None:
                self.open_start = now

            if now - self.open_start >= kRecoverySeconds:
                self.reset()
                self.state = "OPEN"
                return self.state, 0.0

        if ear < kOpenEAR:
            self.open_start = None

        if self.closed_time >= kSleepingSeconds:
            self.state = "SLEEPING"
        elif self.halfEAR_check(ear):
            self.state = "HALF_CLOSED"
        elif ear < kClosedEAR:
            self.state = "CLOSED"
        else:
            self.state = "OPEN"  # 눈을 뜬 상태 

        return self.state, self.closed_time


# 상태 판정 객체
drowsiness = DrowsinessDetector()

# ==========================================
# 5. 영상 텍스트 출력
# ==========================================

def draw_text(frame, text, y, color):
    cv2.putText(
        frame,
        text,
        (10, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        color,
        2
    )


def get_state_color(state):

    if state == "OPEN":
        return (0, 255, 0)

    if state == "HALF_CLOSED":
        return (0, 255, 255)

    if state == "CLOSED":
        return (0, 165, 255)

    if state == "SLEEPING":
        return (0, 0, 255)

    return (180, 180, 180)


# ==========================================
# 6. 실시간 영상 처리
# ==========================================

def generate_frames():

    previous_state = None
    last_log_time = 0.0

    try:
        while True:
            ret, frame = camera.read()

            if not ret:
                print("[ERROR] Frame read failed", flush=True)
                break

            now = time.monotonic()

            gray = cv2.cvtColor(
                frame, cv2.COLOR_BGR2GRAY
            )

            faces = detector(gray, 0)

            avg_ear = None

            if len(faces) > 0:

                face = faces[0]
                shape = predictor(gray, face)

                # 얼굴 영역 표시
                cv2.rectangle(
                    frame,
                    (face.left(), face.top()),
                    (face.right(), face.bottom()),
                    (0, 255, 0),
                    2
                )

                # 양쪽 눈 좌표
                right_eye = [
                    (shape.part(i).x, shape.part(i).y)
                    for i in range(36, 42)
                ]

                left_eye = [
                    (shape.part(i).x, shape.part(i).y)
                    for i in range(42, 48)
                ]

                right_ear = calculate_ear(right_eye)
                left_ear = calculate_ear(left_eye)

                # 눈 특징점 표시
                for x, y in right_eye + left_eye:
                    cv2.circle(
                        frame,
                        (x, y),
                        2,
                        (0, 0, 255),
                        -1
                    )

                if right_ear is not None and left_ear is not None:

                    avg_ear = (
                        left_ear + right_ear
                    ) / 2.0

                    draw_text(
                        frame,
                        f"Left EAR : {left_ear:.3f}",
                        30,
                        (0, 255, 0)
                    )

                    draw_text(
                        frame,
                        f"Right EAR: {right_ear:.3f}",
                        60,
                        (0, 255, 0)
                    )

                    draw_text(
                        frame,
                        f"AVG EAR  : {avg_ear:.3f}",
                        90,
                        (0, 255, 0)
                    )

            else:
                draw_text(
                    frame,
                    "FACE NOT DETECTED",
                    30,
                    (180, 180, 180)
                )

            # ==================================
            # 7. 졸음 상태 판정
            # ==================================

            state, closed_time = drowsiness.update(
                avg_ear, now
            )

            # 기존 FSM의 SLEEPING(10초 이상)을 DANGER 경보로 사용
            set_alarm(state == "SLEEPING", closed_time)

            color = get_state_color(state)

            draw_text(
                frame,
                f"STATE: {state if state is not None else 'NO FACE'}",
                130,
                color
            )

            draw_text(
                frame,
                f"CLOSED TIME: {closed_time:.2f}s",
                160,
                color
            )

            # 상태 변화 시 로그 출력
            if state != previous_state:
                print(
                    f"[STATE] {previous_state} -> {state}",
                    flush=True
                )
                previous_state = state

            # 1초 간격 상태 출력
            if now - last_log_time >= 1.0:
                ear_text = (
                    f"{avg_ear:.3f}"
                    if avg_ear is not None
                    else "N/A"
                )

                print(
                    f"[EAR] {ear_text} | "
                    f"[TIME] {closed_time:.2f}s | "
                    f"[STATE] {state}",
                    flush=True
                )

                last_log_time = now

            # ==================================
            # 8. 웹 브라우저로 영상 전송
            # ==================================

            success, buffer = cv2.imencode(
                ".jpg",
                frame,
                [cv2.IMWRITE_JPEG_QUALITY, 75]
            )

            if not success:
                continue

            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + buffer.tobytes()
                + b"\r\n"
            )

    finally:
        drowsiness.reset()
        set_alarm(False)


# ==========================================
# 9. Flask 웹 서버
# ==========================================

@app.route("/")
def index():
    return """
    <html>
    <head>
        <title>Drowsiness Monitor</title>
    </head>
    <body style="text-align:center;">
        <h2>Raspberry Pi Drowsiness Monitor</h2>
        <img src="/video_feed" width="640">
    </body>
    </html>
    """


@app.route("/video_feed")
def video_feed():
    return Response(
        generate_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


# ==========================================
# 10. 프로그램 실행
# ==========================================

if __name__ == "__main__":
    led_thread = threading.Thread(target=led_worker, daemon=True)
    led_thread.start()
    try:
        print("[INFO] Drowsiness Monitor Started")

        app.run(
            host="0.0.0.0",
            port=kPort,
            threaded=False,
            use_reloader=False
        )

    finally:
        # 종료 시 GPIO를 반드시 OFF로 돌리고 리소스 해제
        try:
            set_alarm(False)
        finally:
            led_stop.set()
            led_thread.join()
            warning_led.close()
            warning_buzzer.close()
        camera.release()
        print("[INFO] Camera released")

