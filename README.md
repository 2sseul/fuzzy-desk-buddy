# Fuzzy Desk Buddy

16x2 LCD 안에 사는, 직접 키우는 데스크 펫입니다.
센서 값, 배고픔, 음성 감정 분류 결과를 **퍼지 추론**으로 합쳐 기분(mood)과 활력(energy)을 정하고,
도트 캐릭터의 표정·움직임·말풍선·효과음으로 반응합니다.

![캐릭터 미리보기](docs/preview.png)

- **Arduino Uno**: 센서 입력, 퍼지 추론, LCD 표정, 부저 반응
- **Raspberry Pi 5**: 음성 인식(Vosk) → 소형 언어모델(Ollama `qwen2.5:1.5b`)로 감정 확률 분류 → 아두이노로 전송

## 구조

```
fuzzy-desk-buddy/
├── fuzzy_desk_buddy_v3/
│   └── fuzzy_desk_buddy_v3.ino   # 아두이노 스케치 (현재 버전)
├── fuzzy_desk_buddy_v2/
│   └── fuzzy_desk_buddy_v2.ino   # 이전 버전 (텍스트 이모티콘 얼굴)
├── pi/
│   └── buddy_pi.py               # 라즈베리파이 음성·감정 분류 스크립트
├── tools/
│   └── sprite_preview.py         # 캐릭터 도트 디자인·미리보기 생성
└── docs/
    ├── preview.png               # 진화 단계 미리보기
    └── screens.png               # 반응별 화면 (스케치 코드로 그린 시뮬레이션)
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

## 화면 구성

```
[ 캐릭터 3x2칸 + 효과 ] [ ♥ 기분 게이지 ][ 🍙 배부름 게이지 ]
[                     ] [ 말풍선 / 레벨                     ]
```

- 캐릭터는 커스텀 문자 6칸으로 그리고, 눈·입·볼터치·발 모양을 조합해 표정을 만듭니다.
- 평소에도 깜빡이고, 두리번거리고, 활력이 있으면 좌우로 걸어다닙니다. 가끔 혼잣말을 합니다.
- 어두워져 활력이 떨어지면 잠들고(zzZ), 다가가거나 만지면 깹니다.

## 키우기

| 항목 | 내용 |
|---|---|
| 배고픔 | 1분마다 +2 (자는 중 +1). 70 이상이면 시무룩해지고 밥을 달라고 함 |
| 밥 주기 | 배고픔 -30. 너무 배부를 때 주면 싫어함 |
| 돌봄 점수 | 밥 +2, 쓰다듬기·간지럼 +1, 말 걸기 +2 (4초에 한 번까지) |
| 레벨 | 돌봄 20점마다 레벨업 (최대 Lv9) |
| 진화 | 아기(Lv1~2, 새싹) → 어린이(Lv3~5) → 어른(Lv6~8, 방울) → 왕(Lv9, 왕관) |
| 저장 | 돌봄 점수와 배고픔을 EEPROM에 저장해 전원을 꺼도 유지 |

## 퍼지 추론

| 입력 | 언어 변수 |
|---|---|
| 밝기 | 어두움 / 보통 / 밝음 |
| 거리 | 가까움(~30cm) / 중간(~60cm) / 멂(~100cm) |
| 관심도 (상호작용 누적, 0~10) | 낮음 / 중간 / 높음 |
| 온도 | 쾌적 / 더움 (26~29℃ 경계) |
| 배고픔 | 배부름 / 배고픔 |
| 사용자 감정 (파이에서 수신) | 기쁨 / 슬픔 / 화남 / 중립 |

- 삼각형·어깨형 소속함수, AND는 min, 비퍼지화는 가중평균
- 감정 확률을 그대로 소속도로 사용하고, 30초에 걸쳐 영향이 서서히 줄어듦
- 출력은 EMA(0.7 / 0.3)로 부드럽게 변화

규칙 예시
- 관심도 높음 AND 쾌적 → 기분 90
- 관심도 낮음 AND 멂 → 기분 15
- 배고픔 → 기분 15
- 사용자 기쁨 → 기분 95
- 어두움 → 활력 10 (졸림)

## 상호작용

| 동작 | 반응 |
|---|---|
| 40cm 안으로 다가가기 | 놀란 눈 + `oh! hi!` |
| 버튼 누르기 | 웃음 + `hahaha!` (5초 안에 4번째부터는 `stop it!`) |
| 조이스틱 좌우로 흔들기 | 하트 눈 + `purr~` |
| 조이스틱 위/아래로 꾹 | 밥 먹기 `nom nom!` |
| 기판 흔들기 (기울기 스위치) | 어지러운 눈 + `dizzy~~` |
| 파이에서 말을 듣는 중 | `listening` |
| 말을 걸면 (SLM 감정 분류) | 기쁨 `yay! me2!` / 슬픔 `it's ok..` / 화남 `s-sorry..` / 중립 `mhm mhm!` |

## 시리얼 통신 (9600 baud)

| 방향 | 형식 | 의미 |
|---|---|---|
| 파이 → 아두이노 | `E,h,s,a,n` | 기쁨·슬픔·화남·중립 확률 |
| 파이 → 아두이노 | `L1` / `L0` | 듣기 시작 / 끝 |
| 아두이노 → 파이 (1초마다) | `S,light,dist,temp,interest,mood,energy,hunger,level` | 센서 값과 추론 결과 |
| 아두이노 → 파이 | `V,<event>` | 반응 이벤트 (hello, pet, laugh, eat, hungry, levelup, sleep 등) — 음성 출력용 |

## 실행

### Arduino
Arduino IDE에서 `fuzzy_desk_buddy_v3.ino`를 열고 아래 라이브러리를 설치한 뒤 업로드합니다.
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
