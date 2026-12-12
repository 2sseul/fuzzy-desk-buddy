# Fuzzy Desk Buddy

책상 위에서 사용자의 상태와 주변 환경을 보고 표정을 바꾸는 LCD 데스크 펫입니다.
센서 값과 음성 감정 분류 결과를 **퍼지 추론**으로 합쳐 기분(mood)과 활력(energy)을 정합니다.

- **Arduino Uno**: 센서 입력, 퍼지 추론, LCD 표정, 부저 반응
- **Raspberry Pi 5**: 음성 인식(Vosk) → 소형 언어모델(Ollama `qwen2.5:1.5b`)로 감정 확률 분류 → 아두이노로 전송

## 구조

```
fuzzy-desk-buddy/
├── fuzzy_desk_buddy_v2/
│   └── fuzzy_desk_buddy_v2.ino   # 아두이노 스케치
└── pi/
    └── buddy_pi.py               # 라즈베리파이 음성·감정 분류 스크립트
```

## 부품과 배선

| 부품 | 핀 |
|---|---|
| I2C LCD 16x2 (0x27) | SDA A4, SCL A5 |
| DHT11 온습도 센서 | D2 (5V 전원) |
| 택트 버튼 (간지럼) | D3 (INPUT_PULLUP) |
| SW-520D 기울기 스위치 | D4 (INPUT_PULLUP) |
| 수동 부저 | D8 |
| HC-SR04 초음파 센서 | TRIG D9, ECHO D10 |
| 조도 센서 모듈 (AO) | A0 |
| 조이스틱 | X A1, Y A2 |

LED(D5~D7)는 코드에 남아 있지만 현재 하드웨어에서는 사용하지 않습니다.

## 퍼지 추론

| 입력 | 언어 변수 |
|---|---|
| 밝기 | 어두움 / 보통 / 밝음 |
| 거리 | 가까움(~30cm) / 중간(~60cm) / 멂(~100cm) |
| 관심도 (상호작용 누적, 0~10) | 낮음 / 중간 / 높음 |
| 온도 | 쾌적 / 더움 (26~29℃ 경계) |
| 사용자 감정 (파이에서 수신) | 기쁨 / 슬픔 / 화남 / 중립 |

- 삼각형·어깨형 소속함수, AND는 min, 비퍼지화는 가중평균
- 감정 확률을 그대로 소속도로 사용하고, 30초에 걸쳐 영향이 서서히 줄어듦
- 출력은 EMA(0.7 / 0.3)로 부드럽게 변화

규칙 예시
- 관심도 높음 AND 쾌적 → 기분 90
- 관심도 낮음 AND 멂 → 기분 15
- 사용자 기쁨 → 기분 95
- 어두움 → 활력 10 (졸림)

## 상호작용

| 동작 | 반응 |
|---|---|
| 40cm 안으로 다가가기 | `Oh! Hi!` |
| 버튼 누르기 | `HAHA!` (5초 안에 3번 넘게 누르면 `STOP IT!`) |
| 조이스틱 흔들기 | `purr~` |
| 기판 흔들기 (기울기 스위치) | `dizzy~~` |
| 파이에서 말을 듣는 중 | `listening...` |

## 시리얼 통신 (9600 baud)

| 방향 | 형식 | 의미 |
|---|---|---|
| 파이 → 아두이노 | `E,h,s,a,n` | 기쁨·슬픔·화남·중립 확률 |
| 파이 → 아두이노 | `L1` / `L0` | 듣기 시작 / 끝 |
| 아두이노 → 파이 (1초마다) | `S,light,dist,temp,interest,mood,energy` | 센서 값과 추론 결과 |

## 실행

### Arduino
Arduino IDE에서 `fuzzy_desk_buddy_v2.ino`를 열고 아래 라이브러리를 설치한 뒤 업로드합니다.
- LiquidCrystal I2C (Frank de Brabander)
- DHT sensor library (Adafruit), Adafruit Unified Sensor

### Raspberry Pi
```bash
sudo apt install libportaudio2
pip install vosk sounddevice pyserial requests

# Ollama 설치 후
ollama pull qwen2.5:1.5b

# Vosk 한국어 모델을 ~/models/vosk-model-small-ko-0.22 에 압축 해제

python pi/buddy_pi.py --text        # 키보드 입력으로 먼저 테스트
python pi/buddy_pi.py               # ReSpeaker 마이크로 음성 입력
python pi/buddy_pi.py --no-arduino  # 아두이노 없이 분류만 확인
```

실행 결과는 `logs/emotion_log.csv`(감정 분류, 지연시간)와 `logs/sensor_log.csv`(센서·추론 값)에 저장됩니다.
