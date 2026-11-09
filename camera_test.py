import cv2
import time

# 웹캠 연결
camera = cv2.VideoCapture(0, cv2.CAP_V4L2)

# 해상도 설정
camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

if not camera.isOpened():
    print("카메라 연결 실패")
    raise SystemExit(1)

# 프레임 측정 시작
count = 0
start = time.monotonic()

while count < 100:
    ret, frame = camera.read()

    if not ret:
        print("프레임 읽기 실패")
        break

    count += 1

end = time.monotonic()

# FPS 계산
elapsed = end - start
fps = count / elapsed if elapsed > 0 else 0

print(f"총 프레임: {count}")
print(f"소요 시간: {elapsed:.2f}초")
print(f"평균 FPS: {fps:.2f}")
