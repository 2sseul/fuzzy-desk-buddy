/*
 * 퍼지 데스크 버디 v3 — 키우는 LCD 데스크 펫
 *
 *  - 16x2 LCD에 커스텀 도트 캐릭터가 계속 살아 있음 (깜빡임, 두리번, 걸어다님)
 *  - 다마고치 요소: 배고픔·애정 게이지, 밥 주기, 돌봄 점수로 레벨업 (EEPROM에 저장)
 *  - 진화: 아기(Lv1~2, 새싹) → 어린이(Lv3~5) → 어른(Lv6~8, 방울) → 왕(Lv9, 왕관)
 *  - 센서(거리·밝기·불쾌지수) + 상호작용 + 배고픔 + 시간대 + 외로움 + 사용자 감정(SLM)을
 *    퍼지 추론해 기분·활력 결정, 소속도는 F 줄로 파이에 전송
 *  - 말풍선(LCD)과 효과음(부저)으로 반응, 파이에는 V,<이벤트> 로 알려 음성 출력에 활용 가능
 *
 * 화면 배치 (16칸 x 2줄)
 *   0~5칸: 캐릭터(3x2칸) + 효과 아이콘     6~15칸 윗줄: ♥ 기분, 🍙 배부름 게이지
 *                                          6~15칸 아랫줄: 말풍선 / 레벨
 *
 * 조작
 *   버튼(D3) 누르기         → 간지럼 (5초 안에 4번째부터는 싫어함)
 *   버튼(D3) 1.5초 꾹       → 소리 모드: 켬 → 알림만(배고픔·레벨업·진화) → 무음 (EEPROM 저장)
 *   조이스틱 좌우 흔들기     → 쓰다듬기
 *   조이스틱 위/아래로 꾹    → 밥 주기
 *   기판 흔들기 (기울기 스위치) → 어지러움
 *   40cm 안으로 다가가기     → 인사 / 잠에서 깸
 *   오래 앉아 있으면         → stand up? (퍼지로 시점 결정) → 1분 자리 비우고 오면 nice break! (돌봄 +3)
 *   조도 센서를 손으로 덮기   → 졸릴 때: 이불 덮고 재우기 / 안 졸릴 때: 깜깜해! / 잠깐 덮었다 떼면: 까꿍
 *
 * 파이 ↔ 아두이노 (USB 시리얼 9600bps, 한 줄씩)
 *   파이 → 아두이노:  E,기쁨,슬픔,화남,중립   L1(듣는 중) / L0(듣기 끝)   T,시,분 (현재 시각)
 *   아두이노 → 파이:  S,밝기,거리,온도,관심도,기분,활력,배고픔,레벨,습도,불쾌지수  (1초마다)
 *                     F,퍼지 소속도 17개 + 확신도 + 앉은 시간(분) + 쉬기 필요도  (2초마다, 순서는 sendFuzzy 참고)
 *   파이 → 아두이노:  M,0|1|2  (소리 모드)   S 줄 맨 끝에 소리 모드 추가
 *   파이 → 아두이노:  P,L,a,b,c,d,e  (적응형 밝기 소속함수 경계값, 파이가 센서 기록으로 계산)
 *
 * 불확실성 가중 융합: SLM 감정 확률 p의 엔트로피 H(p)로 확신도 c = 1 - H(p)/ln4 를 구하고
 *   사용자 감정 소속도 μ_k = p_k × c × (시간 감쇠) 로 퍼지 규칙에 넣음 → 애매한 분류는 덜 반영
 *                     V,<이벤트>  (hello, pet, laugh, eat, full, hungry, levelup, sleep 등)
 *
 * 라이브러리: LiquidCrystal I2C (Frank de Brabander), DHT sensor library (Adafruit)
 */

#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <DHT.h>
#include <EEPROM.h>
#include <avr/pgmspace.h>

// ---------------- 핀 ----------------
#define PIN_DHT      2
#define PIN_TICKLE   3
#define PIN_TILT     4
#define PIN_BUZZER   8
#define PIN_TRIG     9
#define PIN_ECHO     10
#define PIN_LIGHT    A0
#define PIN_JOY_X    A1
#define PIN_JOY_Y    A2

const bool LIGHT_INVERT = true;   // 손으로 가렸을 때 밝기가 올라가면 false로

// ---------------- 다마고치 설정 ----------------
const unsigned long HUNGER_STEP_MS = 180000; // 3분마다 배고픔 증가
const uint8_t HUNGER_AWAKE = 2;              // 깨어 있을 때 +2 (밥을 먹고 약 1시간 반 뒤에 배고파함)
const uint8_t HUNGER_SLEEP = 1;              // 잘 때 +1
const uint8_t FEED_AMOUNT  = 30;             // 밥 한 번에 -30
const uint8_t CARE_PER_LEVEL = 20;           // 돌봄 점수 20점마다 레벨업
const uint8_t MAX_LEVEL = 9;

LiquidCrystal_I2C lcd(0x27, 16, 2);
DHT dht(PIN_DHT, DHT11);

// ======================================================
//            캐릭터 도트 (sprite_preview.py 로 디자인)
// ======================================================
// 진화 단계별 몸 모양: 아기(Lv1~2) / 어린이(Lv3~5) / 어른(Lv6~8) / 왕(Lv9)
const uint16_t BASE_ROWS[4][16] PROGMEM = {
  {0x0180, 0x0080, 0x07F0, 0x180C, 0x2002, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x2002, 0x180C, 0x07F0, 0x0000, 0x0000},  // baby
  {0x0000, 0x0000, 0x3006, 0x4FF9, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x2002, 0x180C, 0x07F0, 0x0000, 0x0000},  // kid
  {0x2002, 0x3006, 0x280A, 0x47F1, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x2002, 0x1FFC, 0x01C0, 0x0000, 0x0000},  // adult
  {0x22A2, 0x33E6, 0x280A, 0x47F1, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x4001, 0x2002, 0x1FFC, 0x01C0, 0x0000, 0x0000},  // king
};
const uint16_t FEET_ROWS[2] PROGMEM = {0x0C18, 0x0630};
enum Eye { E_OPEN, E_BLINK, E_HAPPY, E_SLEEP, E_SAD, E_ANGRY, E_WOW, E_LOVE, E_DIZZY, E_LOOKL, E_LOOKR };
const uint8_t EYE_PAT[][5] PROGMEM = {
  {0b000, 0b011, 0b011, 0b011, 0b000},  // open
  {0b000, 0b000, 0b000, 0b011, 0b000},  // blink
  {0b000, 0b010, 0b101, 0b000, 0b000},  // happy
  {0b000, 0b000, 0b101, 0b010, 0b000},  // sleep
  {0b001, 0b010, 0b000, 0b011, 0b011},  // sad
  {0b100, 0b010, 0b000, 0b011, 0b011},  // angry
  {0b111, 0b101, 0b101, 0b111, 0b000},  // wow
  {0b000, 0b101, 0b111, 0b010, 0b000},  // love
  {0b000, 0b101, 0b010, 0b101, 0b000},  // dizzy
  {0b000, 0b110, 0b110, 0b110, 0b000},  // lookL
  {0b000, 0b011, 0b011, 0b011, 0b000},  // lookR
};
const uint16_t EYE_NO_MIRROR = 0x0600;
enum Mouth { M_CAT, M_SMILE, M_GRIN, M_FROWN, M_O, M_FLAT, M_NOMA, M_NOMB, M_WAVY };
const uint8_t MOUTH_PAT[][3] PROGMEM = {
  {0b00000, 0b10101, 0b01010},  // cat
  {0b10001, 0b01110, 0b00000},  // smile
  {0b11111, 0b01110, 0b00000},  // grin
  {0b00000, 0b01110, 0b10001},  // frown
  {0b01110, 0b01010, 0b01110},  // o
  {0b00000, 0b01110, 0b00000},  // flat
  {0b01110, 0b10001, 0b01110},  // nomA
  {0b00000, 0b01110, 0b00000},  // nomB
  {0b00000, 0b01010, 0b10101},  // wavy
};
uint8_t ICON_HEART[8] = {0b00000, 0b01010, 0b11111, 0b11111, 0b01110, 0b00100, 0b00000, 0b00000};
uint8_t ICON_RICE[8] = {0b00000, 0b00100, 0b01110, 0b11111, 0b10001, 0b11111, 0b00000, 0b00000};

// 눈·입·볼터치·발 모양을 합쳐 캐릭터 6칸(3x2)의 글자 모양을 만든다
uint8_t bodyNew[6][8], bodyShown[6][8];

uint8_t rev3(uint8_t b) { return ((b & 1) << 2) | (b & 2) | ((b >> 2) & 1); }

void composeBody(uint8_t stage, uint8_t eye, uint8_t mouth, bool blush, uint8_t foot) {
  uint16_t rows[16];
  for (uint8_t r = 0; r < 16; r++) rows[r] = pgm_read_word(&BASE_ROWS[stage][r]);
  rows[14] = pgm_read_word(&FEET_ROWS[foot & 1]);
  bool mirror = !((EYE_NO_MIRROR >> eye) & 1);
  for (uint8_t r = 0; r < 5; r++) {
    uint8_t p = pgm_read_byte(&EYE_PAT[eye][r]);
    rows[3 + r] |= (uint16_t)p << 10;                         // 왼눈: 2~4열
    rows[3 + r] |= (uint16_t)(mirror ? rev3(p) : p) << 2;     // 오른눈: 10~12열
  }
  for (uint8_t r = 0; r < 3; r++)
    rows[9 + r] |= (uint16_t)pgm_read_byte(&MOUTH_PAT[mouth][r]) << 5;  // 입: 5~9열
  if (blush) rows[8] |= (1 << 12) | (1 << 11) | (1 << 3) | (1 << 2);
  for (uint8_t b = 0; b < 2; b++)
    for (uint8_t c = 0; c < 3; c++)
      for (uint8_t i = 0; i < 8; i++)
        bodyNew[b * 3 + c][i] = (rows[b * 8 + i] >> (10 - 5 * c)) & 0x1F;
}

// ======================================================
//                    화면 버퍼
// ======================================================
#define G_HEART 6
#define G_RICE  7
#define G_BLOCK 0xFF
#define G_DOT   0xA5    // 가운데 점 (빈 게이지 칸)

uint8_t scr[2][16], shown[2][16];

void clearScr() { memset(scr, ' ', sizeof(scr)); }

void putP(uint8_t row, uint8_t col, const char *pgm) {     // PROGMEM 문자열
  char c;
  while ((c = pgm_read_byte(pgm++)) && col < 16) scr[row][col++] = c;
}
void putR(uint8_t row, uint8_t col, const char *s) {       // 일반 문자열
  while (*s && col < 16) scr[row][col++] = *s++;
}

void flush() {
  // 캐릭터 모양이 바뀐 칸만 다시 등록 (등록하면 화면에 바로 반영됨)
  for (uint8_t k = 0; k < 6; k++) {
    if (memcmp(bodyNew[k], bodyShown[k], 8) != 0) {
      lcd.createChar(k, bodyNew[k]);
      memcpy(bodyShown[k], bodyNew[k], 8);
    }
  }
  for (uint8_t r = 0; r < 2; r++)
    for (uint8_t c = 0; c < 16; c++)
      if (scr[r][c] != shown[r][c]) {
        lcd.setCursor(c, r);
        lcd.write(scr[r][c]);
        shown[r][c] = scr[r][c];
      }
}

// ======================================================
//               소리 (멈추지 않고 재생)
// ======================================================
// {주파수, 길이ms}, 0 주파수 = 쉼표, {0,0} = 끝
const uint16_t SND_HELLO[]   PROGMEM = {1568, 80, 2093, 120, 0, 0};
const uint16_t SND_PET[]     PROGMEM = {2093, 60, 2637, 90, 0, 0};
const uint16_t SND_LAUGH[]   PROGMEM = {1760, 60, 2093, 60, 1760, 60, 2093, 60, 2637, 120, 0, 0};
const uint16_t SND_GRUMPY[]  PROGMEM = {400, 120, 300, 200, 0, 0};
const uint16_t SND_DIZZY[]   PROGMEM = {1400, 60, 1100, 60, 1400, 60, 1100, 60, 900, 100, 0, 0};
const uint16_t SND_EAT[]     PROGMEM = {900, 40, 0, 70, 900, 40, 0, 70, 900, 40, 0, 70, 1319, 90, 1760, 120, 0, 0};
const uint16_t SND_FULL[]    PROGMEM = {600, 150, 500, 200, 0, 0};
const uint16_t SND_HUNGRY[]  PROGMEM = {1200, 120, 1000, 220, 0, 0};
const uint16_t SND_LEVELUP[] PROGMEM = {1047, 90, 1319, 90, 1568, 90, 2093, 220, 0, 0};
const uint16_t SND_SING[]    PROGMEM = {1568, 110, 1760, 110, 1976, 110, 1568, 110, 1976, 110, 2349, 200, 0, 0};
const uint16_t SND_SAD[]     PROGMEM = {1319, 180, 1175, 180, 1047, 260, 0, 0};
const uint16_t SND_YAWN[]    PROGMEM = {880, 200, 660, 320, 0, 0};
const uint16_t SND_LULLABY[] PROGMEM = {784, 300, 659, 300, 784, 300, 659, 300, 523, 500, 0, 0};
const uint16_t SND_PEEKABOO[] PROGMEM = {1047, 60, 0, 40, 2093, 120, 0, 0};
const uint16_t SND_MHM[]     PROGMEM = {1319, 70, 0, 60, 1319, 70, 0, 0};
const uint16_t SND_EVOLVE[]  PROGMEM = {1047, 80, 1319, 80, 1568, 80, 2093, 120, 0, 60, 1568, 80, 2093, 80, 2637, 300, 0, 0};
const uint16_t SND_WOW[]     PROGMEM = {1047, 70, 1568, 70, 2093, 110, 0, 0};
const uint16_t SND_BREAK[]   PROGMEM = {1319, 90, 0, 60, 1568, 90, 0, 60, 2093, 140, 0, 0};

const uint16_t *sndPtr = NULL;
unsigned long sndNext = 0;

// 소리 모드: 0 켬, 1 알림만(배고픔·레벨업·진화), 2 무음 — 회사·도서관에서는 무음으로
uint8_t soundMode = 0;
const int SND_ADDR = 64;             // EEPROM: [0x5D, 모드]
bool isAlert(const uint16_t *s) { return s == SND_HUNGRY || s == SND_LEVELUP || s == SND_EVOLVE || s == SND_BREAK; }
void play(const uint16_t *s) {
  if (soundMode == 2 || (soundMode == 1 && !isAlert(s))) return;
  sndPtr = s; sndNext = 0;
}
void loadSoundMode() {
  if (EEPROM.read(SND_ADDR) == 0x5D) soundMode = min(EEPROM.read(SND_ADDR + 1), (uint8_t)2);
}

void updateSound(unsigned long now) {
  if (!sndPtr || now < sndNext) return;
  uint16_t f = pgm_read_word(sndPtr), d = pgm_read_word(sndPtr + 1);
  if (d == 0) { sndPtr = NULL; noTone(PIN_BUZZER); return; }
  if (f) tone(PIN_BUZZER, f, d); else noTone(PIN_BUZZER);
  sndNext = now + d + 15;
  sndPtr += 2;
}

// ======================================================
//                 상태 (펫 + 퍼지)
// ======================================================
float interest = 3;
float mood = 60, energy = 60;
float tempC = 24, humid = 50, discomfort = 65, lightLv = 0.5, distCm = 200;
float hourBase = -1;                 // 파이가 알려준 시각 (모르면 -1)
unsigned long hourSetAt = 0, lastNearAt = 0;
// 일어나기 게임 상태
unsigned long sitMs = 0, lastSitTick = 0, lastBreakAsk = 0;
bool breakAsked = false, breakEarned = false, wasSeated = true;
const unsigned long BREAK_AWAY_MS = 60000;    // 1분 넘게 자리 비우면 미션 성공
const unsigned long REST_RESET_MS = 180000;   // 3분 넘게 비우면 앉은 시간 초기화
const unsigned long BREAK_GAP_MS  = 300000;   // 조르기는 5분에 한 번
bool lonelyShown = false;

float hourNow() {                    // 아두이노엔 시계가 없어 파이가 준 시각에 경과시간을 더함
  if (hourBase < 0) return -1;
  float h = hourBase + (millis() - hourSetAt) / 3600000.0;
  while (h >= 24) h -= 24;
  return h;
}
float pHappy = 0, pSad = 0, pAngry = 0, pNeutral = 0;
float certainty = 0;                 // SLM 분류 확신도 (0: 완전히 헷갈림, 1: 확실)

// 정규화 엔트로피로 확신도 계산: c = 1 - H(p) / ln(4)
float calcCertainty(float a, float b, float c, float d) {
  float p[4] = {a, b, c, d}, sum = a + b + c + d, h = 0;
  if (sum <= 0) return 0;
  for (uint8_t i = 0; i < 4; i++) {
    float q = p[i] / sum;
    if (q > 0.0001) h -= q * log(q);
  }
  return constrain(1.0 - h / log(4.0), 0.0, 1.0);
}
unsigned long lastEmotionAt = 0;
const unsigned long EMOTION_FADE_MS = 30000;
bool listening = false;
bool sleeping = false;

uint8_t hunger = 30;        // 0 = 배부름, 100 = 매우 배고픔
uint16_t care = 0;          // 돌봄 점수
uint8_t level = 1;

// 레벨 → 진화 단계
uint8_t stageOf(uint8_t lv) { return lv >= 9 ? 3 : lv >= 6 ? 2 : lv >= 3 ? 1 : 0; }

// EEPROM 저장 (전원을 꺼도 키운 기록 유지)
struct Save { uint16_t magic; uint16_t care; uint8_t hunger; };

// 밝기 소속함수 경계값: 어두움 lowSh(a,b), 보통 tri(a,c,e), 밝음 highSh(d,e)  — 파이가 P,L 로 보정
struct LightMF { uint16_t magic; float a, b, c, d, e; };
LightMF lmf = {0xA11E, 0.10, 0.25, 0.35, 0.45, 0.65};
const int LMF_ADDR = 32;
void loadLightMF() {
  LightMF t; EEPROM.get(LMF_ADDR, t);
  if (t.magic == 0xA11E && t.a < t.b && t.b < t.c && t.c <= t.d && t.d <= t.e) lmf = t;
}
const uint16_t SAVE_MAGIC = 0xB0D1;

void loadPet() {
  Save s; EEPROM.get(0, s);
  if (s.magic == SAVE_MAGIC) { care = s.care; hunger = min(s.hunger, (uint8_t)100); }
  level = min(1 + care / CARE_PER_LEVEL, (int)MAX_LEVEL);
}
void savePet() {
  Save s = {SAVE_MAGIC, care, hunger};
  EEPROM.put(0, s);   // 바뀐 바이트만 실제로 기록됨
}

// ======================================================
//                    퍼지 엔진
// ======================================================
float tri(float x, float a, float b, float c) {
  if (x <= a || x >= c) return 0;
  return x <= b ? (x - a) / (b - a) : (c - x) / (c - b);
}
float lowSh(float x, float a, float b)  { return x <= a ? 1 : x >= b ? 0 : (b - x) / (b - a); }
float highSh(float x, float a, float b) { return x <= a ? 0 : x >= b ? 1 : (x - a) / (b - a); }

float L_dark, L_mid, L_bright, D_near, D_mid, D_far, I_low, I_mid, I_high;
float C_comfy, C_muggy, H_full, H_hungry, N_night, A_lonely, U_happy, U_sad, U_angry, U_neutral;

void fuzzify() {
  // 실측: 어두운 방 0.25 안팎, 손으로 덮으면 0.05 근처
  L_dark   = lowSh(lightLv, lmf.a, lmf.b);
  L_mid    = tri(lightLv, lmf.a, lmf.c, lmf.e);
  L_bright = highSh(lightLv, lmf.d, lmf.e);
  D_near = lowSh(distCm, 30, 50);
  D_mid  = tri(distCm, 30, 60, 100);
  D_far  = highSh(distCm, 70, 100);
  I_low  = lowSh(interest, 2, 4);
  I_mid  = tri(interest, 2, 5, 8);
  I_high = highSh(interest, 6, 8);
  // 불쾌지수 (온도+습도): 68 미만 쾌적, 75 이상 대부분 불쾌
  C_comfy = lowSh(discomfort, 68, 75);
  C_muggy = highSh(discomfort, 70, 78);
  // 시간대 (파이가 알려준 시각): 22~24시에 걸쳐 밤이 되고 6~8시에 걸쳐 아침이 됨
  float h = hourNow();
  N_night = h < 0 ? 0 : max(highSh(h, 22, 24), lowSh(h, 6, 8));
  // 외로움: 사람이 1분 넘게 없으면 서서히, 5분이면 완전히
  A_lonely = breakEarned ? 0 : highSh((millis() - lastNearAt) / 1000.0, 60, 300);   // 쉬러 간 건 외로움 아님
  H_full   = lowSh(hunger, 30, 50);
  H_hungry = highSh(hunger, 55, 80);
  float w = 0;
  if (lastEmotionAt > 0) {
    unsigned long dt = millis() - lastEmotionAt;
    if (dt < EMOTION_FADE_MS) w = 1.0 - (float)dt / EMOTION_FADE_MS;
  }
  w *= certainty;                     // 불확실성 가중: 애매하게 분류됐으면 덜 반영
  U_happy = pHappy * w;  U_sad = pSad * w;  U_angry = pAngry * w;  U_neutral = pNeutral * w;
}

float num, den;
void rule(float w, float out) { num += w * out; den += w; }
float AND2(float a, float b) { return min(a, b); }

float inferMood() {
  num = den = 0;
  rule(AND2(I_high, C_comfy), 90);
  rule(AND2(I_mid, D_near), 75);
  rule(AND2(I_mid, D_mid),  60);
  rule(AND2(I_mid, D_far),  50);
  rule(AND2(I_low, D_near), 50);
  rule(AND2(I_low, D_mid),  35);
  rule(AND2(I_low, D_far),  15);
  rule(AND2(I_high, C_muggy), 35);   // 놀아줘도 끈적하면 별로
  rule(AND2(C_muggy, I_low), 20);    // 덥고 습한데 혼자면 짜증
  rule(A_lonely, 15);                 // 오래 혼자 있으면 외로움
  rule(AND2(H_full, I_mid), 80);      // 배부르고 놀아주면 행복
  rule(H_hungry, 15);                 // 배고프면 시무룩
  rule(U_happy, 95);
  rule(AND2(U_sad, D_near), 30);
  rule(U_sad, 35);
  rule(U_angry, 20);
  rule(U_neutral, 55);
  return den == 0 ? 50 : num / den;
}

float inferEnergy() {
  num = den = 0;
  rule(L_dark, 10);
  rule(AND2(L_mid, I_low), 40);
  rule(AND2(L_mid, I_high), 70);
  rule(AND2(L_bright, I_low), 50);
  rule(AND2(L_bright, I_mid), 70);
  rule(AND2(L_bright, I_high), 95);
  rule(AND2(C_muggy, highSh(lightLv, 0.1, 0.2)), 25);  // 불쾌하면 축 처짐
  rule(N_night, 5);                   // 밤이면 졸림
  rule(AND2(H_hungry, L_bright), 35); // 배고프면 기운 없음
  rule(U_happy, 90);
  rule(U_sad, 25);
  rule(U_angry, 75);
  return den == 0 ? 50 : num / den;
}

// ---------- 일어나기 게임: 언제 쉬자고 할지 퍼지로 결정 ----------
// 앉은 시간 + 불쾌지수 + 활력 + 밤 → 쉬기 필요도 (0~1). 0.6 이상이면 조름
// 쾌적·보통 활력이면 약 45분, 덥고 습하면 약 30분 만에 조름 (고정 타이머는 늘 같은 시간)
float S_short, S_mid, S_long, E_low, breakUrge = 0;
float inferBreak() {
  float m = sitMs / 60000.0;
  S_short = lowSh(m, 15, 30);
  S_mid   = tri(m, 20, 35, 50);
  S_long  = highSh(m, 40, 60);
  E_low   = lowSh(energy, 25, 45);
  num = den = 0;
  rule(S_short, 0.10);
  rule(S_mid, 0.40);
  rule(AND2(S_mid, C_muggy), 0.85);   // 오래 앉았고 후텁지근 → 빨리 쉬자
  rule(AND2(S_mid, E_low), 0.75);     // 오래 앉았고 지침 → 쉬자
  rule(AND2(S_mid, N_night), 0.80);   // 밤늦게 오래 앉음 → 쉬자
  rule(S_long, 0.95);                 // 아주 오래 앉음 → 꼭 쉬자
  return den == 0 ? 0 : num / den;
}

void runFuzzy() {
  fuzzify();
  mood   = mood   * 0.7 + inferMood()   * 0.3;
  energy = energy * 0.7 + inferEnergy() * 0.3;
}

// ======================================================
//                 반응 이벤트
// ======================================================
enum Anim { A_NONE, A_LAUGH, A_EAT, A_LOVE, A_DIZZY, A_HOP };

struct Event {
  uint8_t eye, mouth; bool blush;
  const char *text;          // PROGMEM, 10자 이내
  uint8_t anim;
  unsigned long start, until;
} ev = {0, 0, false, NULL, A_NONE, 0, 0};

bool inEvent(unsigned long now) { return now < ev.until; }

void sendVoice(const char *key) { Serial.print(F("V,")); Serial.println(key); }

void startEvent(uint8_t eye, uint8_t mouth, bool blush, const char *text,
                uint8_t anim, unsigned int ms, const uint16_t *snd, const char *voice) {
  unsigned long now = millis();
  ev.eye = eye; ev.mouth = mouth; ev.blush = blush; ev.text = text; ev.anim = anim;
  ev.start = now; ev.until = now + ms;
  if (snd) play(snd);
  if (voice) sendVoice(voice);
  sleeping = false;
}

const char T_HELLO[]   PROGMEM = "oh! hi!";
const char T_SND0[]    PROGMEM = "sound on";
const char T_SND1[]    PROGMEM = "beep only";
const char T_SND2[]    PROGMEM = "shh~";
const char T_BREAK[]   PROGMEM = "stand up?";
const char T_NAG[]     PROGMEM = "pls move~";
const char T_GOOD[]    PROGMEM = "nice break";

void setSoundMode(uint8_t m) {
  soundMode = min(m, (uint8_t)2);
  EEPROM.update(SND_ADDR, 0x5D);
  EEPROM.update(SND_ADDR + 1, soundMode);
  const char *t = soundMode == 0 ? T_SND0 : soundMode == 1 ? T_SND1 : T_SND2;
  startEvent(E_OPEN, soundMode == 2 ? M_FLAT : M_SMILE, false, t, A_NONE, 1500, SND_MHM, NULL);
  Serial.print(F("V,sound_")); Serial.println(soundMode);
}
const char T_LAUGH[]   PROGMEM = "hahaha!";
const char T_STOP[]    PROGMEM = "stop it!";
const char T_PURR[]    PROGMEM = "purr~";
const char T_DIZZY[]   PROGMEM = "dizzy~~";
const char T_NOM[]     PROGMEM = "nom nom!";
const char T_FULL[]    PROGMEM = "too full..";
const char T_LVUP[]    PROGMEM = "level up!";
const char T_EVOLVE[]  PROGMEM = "evolved!";
const char T_YAY[]     PROGMEM = "yay! me2!";
const char T_OK[]      PROGMEM = "it's ok..";
const char T_SORRY[]   PROGMEM = "s-sorry..";
const char T_MHM[]     PROGMEM = "mhm mhm!";
const char T_LISTEN[]  PROGMEM = "listening";
const char T_HUNGRY[]  PROGMEM = "hungry..";
const char T_FEEDME[]  PROGMEM = "feed me!";
const char T_HOT[]     PROGMEM = "so muggy..";
const char T_WHERE[]   PROGMEM = "where r u?";
const char T_BACK[]    PROGMEM = "u r back!";
const char T_MORNING[] PROGMEM = "good morn!";
const char T_NIGHT[]   PROGMEM = "good nite";
const char T_DARK[]    PROGMEM = "so dark!";
const char T_PEEK[]    PROGMEM = "peekaboo!";
const char T_TUCKME[]  PROGMEM = "tuck me in";
const char T_LONELY[]  PROGMEM = "play w/me";
const char T_LALA[]    PROGMEM = "la la la~";
const char T_HEHE[]    PROGMEM = "hehe :)";
const char T_SLEEPY[]  PROGMEM = "sleepy..";
const char T_BORED[]   PROGMEM = "hmm...";

void addInterest(float v) { interest = constrain(interest + v, 0, 10); }

unsigned long lastCareAt = 0;
void addCare(uint8_t pts) {
  unsigned long now = millis();
  if (now - lastCareAt < 4000) return;      // 연타로 점수 올리기 방지
  lastCareAt = now;
  care += pts;
  uint8_t newLv = min(1 + care / CARE_PER_LEVEL, (int)MAX_LEVEL);
  if (newLv > level) {
    bool evolved = stageOf(newLv) != stageOf(level);
    level = newLv;
    if (evolved) startEvent(E_WOW, M_GRIN, true, T_EVOLVE, A_HOP, 3500, SND_EVOLVE, "evolve");
    else         startEvent(E_WOW, M_GRIN, true, T_LVUP,   A_HOP, 2500, SND_LEVELUP, "levelup");
  }
  savePet();
}

void feed() {
  if (hunger < 15) {
    addInterest(-0.5);
    startEvent(E_SAD, M_FLAT, false, T_FULL, A_NONE, 1800, SND_FULL, "full");
    return;
  }
  hunger = hunger > FEED_AMOUNT ? hunger - FEED_AMOUNT : 0;
  addInterest(1);
  startEvent(E_HAPPY, M_NOMA, true, T_NOM, A_EAT, 2200, SND_EAT, "eat");
  addCare(2);
  savePet();
}

// ======================================================
//                    센서
// ======================================================
float readDistance() {
  digitalWrite(PIN_TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  long us = pulseIn(PIN_ECHO, HIGH, 25000);
  return us == 0 ? 400 : us / 58.0;
}

// ======================================================
//                    파이와 통신
// ======================================================
char lineBuf[48];
uint8_t lineLen = 0;

void handleLine(char *s) {
  if (s[0] == 'L') { listening = (s[1] == '1'); if (listening) sleeping = false; return; }
  if (s[0] == 'P' && s[1] == ',' && s[2] == 'L' && s[3] == ',') {   // P,L,a,b,c,d,e
    float v[5]; uint8_t n = 0;
    char *tok = strtok(s + 4, ",");
    while (tok && n < 5) { v[n++] = atof(tok); tok = strtok(NULL, ","); }
    if (n == 5 && v[0] >= 0 && v[0] < v[1] && v[1] < v[2] && v[2] <= v[3] && v[3] <= v[4] && v[4] <= 1) {
      lmf.a = v[0]; lmf.b = v[1]; lmf.c = v[2]; lmf.d = v[3]; lmf.e = v[4];
      EEPROM.put(LMF_ADDR, lmf);
      Serial.println(F("A,P,ok"));
    } else {
      Serial.println(F("A,P,bad"));
    }
    return;
  }
  if (s[0] == 'M' && s[1] == ',') {          // M,0|1|2 소리 모드
    uint8_t m = s[2] - '0';
    if (m <= 2) setSoundMode(m);
    return;
  }
  if (s[0] == 'T' && s[1] == ',') {          // T,시,분
    char *hh = strtok(s + 2, ","), *mm = strtok(NULL, ",");
    if (hh && mm) { hourBase = atoi(hh) + atoi(mm) / 60.0; hourSetAt = millis(); }
    return;
  }
  if (s[0] == 'E' && s[1] == ',') {
    float v[4] = {0, 0, 0, 0};
    uint8_t idx = 0;
    char *tok = strtok(s + 2, ",");
    while (tok && idx < 4) { v[idx++] = atof(tok); tok = strtok(NULL, ","); }
    if (idx < 4) return;
    pHappy = v[0]; pSad = v[1]; pAngry = v[2]; pNeutral = v[3];
    certainty = calcCertainty(pHappy, pSad, pAngry, pNeutral);
    lastEmotionAt = millis();
    listening = false;
    addInterest(1.0);
    addCare(2);
    float mx = max(max(pHappy, pSad), max(pAngry, pNeutral));
    if (certainty < 0.15)  startEvent(E_OPEN,  M_CAT,  false, T_MHM,   A_NONE, 2000, SND_MHM,  "user_neutral");  // 너무 애매하면 그냥 끄덕
    else if (mx == pHappy) startEvent(E_HAPPY, M_GRIN, true,  T_YAY,   A_HOP,  2500, SND_SING, "user_happy");
    else if (mx == pSad)   startEvent(E_SAD,   M_FLAT, false, T_OK,    A_NONE, 2500, SND_SAD,  "user_sad");
    else if (mx == pAngry) startEvent(E_WOW,   M_O,    false, T_SORRY, A_NONE, 2500, SND_GRUMPY, "user_angry");
    else                   startEvent(E_OPEN,  M_CAT,  false, T_MHM,   A_NONE, 2000, SND_MHM,  "user_neutral");
  }
}

void readPi() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (lineLen > 0) { lineBuf[lineLen] = 0; handleLine(lineBuf); lineLen = 0; }
    } else if (lineLen < sizeof(lineBuf) - 1) {
      lineBuf[lineLen++] = c;
    }
  }
}

void sendStatus() {
  Serial.print(F("S,"));
  Serial.print(lightLv, 2);  Serial.print(',');
  Serial.print(distCm, 0);   Serial.print(',');
  Serial.print(tempC, 1);    Serial.print(',');
  Serial.print(interest, 1); Serial.print(',');
  Serial.print(mood, 0);     Serial.print(',');
  Serial.print(energy, 0);   Serial.print(',');
  Serial.print(hunger);      Serial.print(',');
  Serial.print(level);       Serial.print(',');
  Serial.print(humid, 0);    Serial.print(',');
  Serial.print(discomfort, 1); Serial.print(',');
  Serial.println(soundMode);
}

// 퍼지 소속도 (앱의 '마음' 화면용)
void sendFuzzy() {
  float v[] = {D_near, D_mid, D_far, L_dark, L_bright, I_low, I_high, C_comfy, C_muggy,
               H_full, H_hungry, N_night, A_lonely, U_happy, U_sad, U_angry, U_neutral, certainty,
               sitMs / 60000.0f, breakUrge};
  Serial.print(F("F"));
  for (uint8_t i = 0; i < sizeof(v) / sizeof(v[0]); i++) { Serial.print(','); Serial.print(v[i], 2); }
  Serial.println();
}

// ======================================================
//                 그리기 (매 프레임)
// ======================================================
int8_t posX = 1, walkDir = 1;
uint8_t foot = 0;
unsigned long nextBlink = 0, blinkUntil = 0, nextStep = 0, lookUntil = 0, nextChat = 0, chatUntil = 0;
int8_t lookDir = 0;
const char *chatText = NULL;

void gauge(uint8_t col, uint8_t icon, uint8_t val100) {
  scr[0][col] = icon;
  uint8_t n = (val100 + 12) / 25;           // 0~4칸
  for (uint8_t i = 0; i < 4; i++) scr[0][col + 1 + i] = i < n ? G_BLOCK : G_DOT;
}

void drawFrame(unsigned long now) {
  clearScr();
  uint8_t eye = E_OPEN, mouth = M_CAT; bool blush = false;
  const char *text = NULL;
  int8_t x = posX;
  uint8_t effRow = 0xFF, effCol = 0, effGlyph = 0;
  bool ev_on = inEvent(now);
  unsigned long t = now - ev.start;

  if (ev_on) {
    eye = ev.eye; mouth = ev.mouth; blush = ev.blush; text = ev.text;
    switch (ev.anim) {
      case A_LAUGH: mouth = (t / 120) % 2 ? M_GRIN : M_SMILE; break;
      case A_EAT:
        mouth = (t / 200) % 2 ? M_NOMB : M_NOMA;
        if (t < 1100) { effRow = 1; effCol = x + 3; effGlyph = G_RICE; }
        break;
      case A_LOVE:
        effRow = (t / 300) % 2; effCol = x + 3; effGlyph = G_HEART; break;
      case A_DIZZY: x = (t / 150) % 2 ? 0 : 2; break;
      case A_HOP:
        x = posX + ((t / 200) % 2 ? 1 : 0); if (x > 2) x = 1;
        effRow = (t / 250) % 2; effCol = x + 3; effGlyph = G_HEART; break;
    }
  } else {
    // 평소 상태: 퍼지 결과(기분·활력)와 배고픔으로 결정
    if (listening)            { eye = E_LOOKR; mouth = M_O; text = T_LISTEN; }
    else if (sleeping)        { eye = E_SLEEP; mouth = M_O; }
    else if (hunger >= 70)    { eye = E_SAD;  mouth = M_WAVY; }
    else if (discomfort >= 75) { eye = E_OPEN; mouth = M_WAVY; }
    else if (mood >= 70)      { eye = E_OPEN; mouth = M_SMILE; blush = true; }
    else if (mood >= 45)      { eye = E_OPEN; mouth = M_CAT; }
    else                      { eye = E_SAD;  mouth = M_FROWN; }

    // 살아 있는 느낌: 깜빡임, 두리번
    if (eye == E_OPEN || eye == E_LOOKR) {
      if (now > nextBlink) { blinkUntil = now + 140; nextBlink = now + random(1800, 5000); }
      if (now < lookUntil) eye = lookDir < 0 ? E_LOOKL : E_LOOKR;
      if (now < blinkUntil) eye = E_BLINK;
    }
    if (chatText && now < chatUntil) text = chatText;
  }

  composeBody(stageOf(level), eye, mouth, blush, foot);
  for (uint8_t k = 0; k < 3; k++) { scr[0][x + k] = k; scr[1][x + k] = 3 + k; }
  if (effRow != 0xFF && effCol < 6) scr[effRow][effCol] = effGlyph;

  gauge(6, G_HEART, (uint8_t)constrain(mood, 0, 100));
  gauge(11, G_RICE, 100 - hunger);

  if (text) putP(1, 6, text);
  else if (sleeping) {
    uint8_t n = 1 + (now / 600) % 3;
    for (uint8_t i = 0; i < n; i++) scr[1][7 + i] = i == 2 ? 'Z' : 'z';
  } else {
    char lv[5] = {'L', 'v', (char)('0' + level), 0};
    putR(1, 6, lv);
  }
  flush();
}

// 걷기·혼잣말 같은 평소 행동
void idleBehavior(unsigned long now) {
  if (inEvent(now) || listening) return;

  if (!sleeping && energy > 40 && now > nextStep) {
    if (posX + walkDir < 0 || posX + walkDir > 2 || random(4) == 0) walkDir = -walkDir;
    posX += walkDir;
    foot ^= 1;
    lookDir = walkDir; lookUntil = now + 400;
    nextStep = now + random(2500, 6000);
  } else if (!sleeping && now > nextStep) {
    if (random(3) == 0) { lookDir = random(2) ? 1 : -1; lookUntil = now + 900; }
    nextStep = now + random(3000, 7000);
  }

  if (now > nextChat) {
    nextChat = now + random(15000, 35000);
    chatText = NULL;
    if (sleeping) return;
    const uint16_t *snd = NULL;
    if (hunger >= 70)                 { chatText = random(2) ? T_HUNGRY : T_FEEDME; snd = SND_HUNGRY; sendVoice("hungry"); }
    else if (discomfort >= 75)        { chatText = T_HOT; }
    else if (energy < 35)             { chatText = T_SLEEPY; }
    else if (mood >= 70)              { chatText = random(2) ? T_LALA : T_HEHE; if (chatText == T_LALA) snd = SND_SING; }
    else if (mood < 45)               { chatText = random(2) ? T_LONELY : T_BORED; }
    if (chatText) { chatUntil = now + 3500; if (snd) play(snd); }
  }
}

// ======================================================
unsigned long lastTickle = 0, tickleWindowStart = 0, lastPet = 0, lastDht = 0, btnDownAt = 0;
bool btnLongDone = false;
// 조도 센서 덮기 (이불·까꿍)
float lightBase = -1;                // 평소 밝기 (천천히 따라감)
unsigned long coverStart = 0, lastSleepyAsk = 0;
bool covered = false, coverHandled = false, tucked = false;
float coverEnergy = 50;              // 덮기 시작할 때의 활력 (덮으면 어두워져 활력이 바로 떨어지므로)
unsigned long lastFuzzy = 0, lastDecay = 0, lastShake = 0, lastHunger = 0, feedHoldStart = 0;
uint8_t tickleCount = 0;
bool wasNear = false, fedThisHold = false;
int lastTilt = HIGH;

void setup() {
  Serial.begin(9600);
  pinMode(PIN_TICKLE, INPUT_PULLUP);
  pinMode(PIN_TILT, INPUT_PULLUP);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  lcd.init(); lcd.backlight(); lcd.clear();
  lcd.createChar(G_HEART, ICON_HEART);
  lcd.createChar(G_RICE, ICON_RICE);
  memset(shown, ' ', sizeof(shown));
  memset(bodyShown, 0, sizeof(bodyShown));
  dht.begin();
  lastTilt = digitalRead(PIN_TILT);
  randomSeed(analogRead(A3));
  loadPet();
  loadLightMF();
  loadSoundMode();
  startEvent(E_HAPPY, M_GRIN, true, T_HELLO, A_HOP, 1800, SND_HELLO, "hello");
}

void loop() {
  unsigned long now = millis();
  readPi();
  updateSound(now);

  // --- 센서 ---
  float lv = analogRead(PIN_LIGHT) / 1023.0;
  lightLv = LIGHT_INVERT ? 1.0 - lv : lv;

  // --- 조도 센서를 손으로 덮었는지 (평소 밝기의 절반 아래로 뚝 떨어짐) ---
  if (lightBase < 0) lightBase = lightLv;
  bool coverNow = lightBase > 0.08 && lightLv < lightBase * 0.5;
  if (!coverNow && !covered) lightBase = lightBase * 0.995 + lightLv * 0.005;
  if (coverNow && !covered) { covered = true; coverStart = now; coverHandled = false; coverEnergy = energy; }
  if (covered && coverNow && !coverHandled && now - coverStart > 1500) {
    coverHandled = true;
    bool sleepy = coverEnergy < 35 || N_night > 0.5;
    if (sleepy && !sleeping) {                 // 졸릴 때 덮어주면 이불 덮고 잠듦
      startEvent(E_SLEEP, M_SMILE, true, T_NIGHT, A_NONE, 2500, SND_LULLABY, "tuckin");
      addCare(2);
      sleeping = true;
      tucked = true;
      energy = min(energy, 20.0f);
    } else if (!sleeping) {                    // 안 졸린데 깜깜해짐
      startEvent(E_WOW, M_O, false, T_DARK, A_NONE, 1500, SND_WOW, "dark");
    }
  }
  if (!coverNow && covered) {
    covered = false;
    if (!coverHandled && now - coverStart > 200 && !sleeping) {   // 잠깐 가렸다 떼면 까꿍
      addInterest(1);
      startEvent(E_HAPPY, M_GRIN, true, T_PEEK, A_LAUGH, 1300, SND_PEEKABOO, "peekaboo");
      addCare(1);
    }
  }
  distCm = readDistance();
  if (now - lastDht > 2000) {
    float t = dht.readTemperature(), hu = dht.readHumidity();
    if (!isnan(t)) tempC = t;
    if (!isnan(hu)) humid = hu;
    discomfort = 0.81 * tempC + 0.01 * humid * (0.99 * tempC - 14.3) + 46.3;   // 불쾌지수
    lastDht = now;
  }

  // --- 간지럼 버튼 ---
  // 짧게 누르기 = 간지럼, 1.5초 꾹 = 소리 모드 바꾸기 (켬 → 알림만 → 무음)
  bool btn = digitalRead(PIN_TICKLE) == LOW;
  if (btn && btnDownAt == 0) { btnDownAt = now; btnLongDone = false; }
  if (btn && !btnLongDone && now - btnDownAt > 1500) { btnLongDone = true; setSoundMode((soundMode + 1) % 3); }
  bool tickle = !btn && btnDownAt != 0 && !btnLongDone && now - btnDownAt > 30;
  if (!btn) btnDownAt = 0;
  if (tickle && now - lastTickle > 300) {
    lastTickle = now;
    if (now - tickleWindowStart > 5000) { tickleWindowStart = now; tickleCount = 0; }
    tickleCount++;
    if (tickleCount <= 3) { addInterest(1.5); startEvent(E_HAPPY, M_GRIN, true, T_LAUGH, A_LAUGH, 1300, SND_LAUGH, "laugh"); addCare(1); }
    else { addInterest(-1); startEvent(E_ANGRY, M_FROWN, false, T_STOP, A_NONE, 1600, SND_GRUMPY, "stop"); }
  }

  // --- 조이스틱: 좌우 = 쓰다듬기, 위/아래로 꾹 = 밥 ---
  int jx = analogRead(PIN_JOY_X) - 512, jy = analogRead(PIN_JOY_Y) - 512;
  if (abs(jy) > 350) {
    if (feedHoldStart == 0) feedHoldStart = now;
    if (!fedThisHold && now - feedHoldStart > 600) { feed(); fedThisHold = true; }
  } else { feedHoldStart = 0; fedThisHold = false; }

  if (abs(jx) > 300 && abs(jy) < 350 && now - lastPet > 900) {
    lastPet = now;
    addInterest(1);
    startEvent(E_LOVE, M_SMILE, true, T_PURR, A_LOVE, 1500, SND_PET, "pet");
    addCare(1);
  }

  // --- 흔들기 ---
  int tilt = digitalRead(PIN_TILT);
  if (tilt != lastTilt && now - lastShake > 2000) {
    lastShake = now;
    startEvent(E_DIZZY, M_WAVY, false, T_DIZZY, A_DIZZY, 1500, SND_DIZZY, "dizzy");
  }
  lastTilt = tilt;

  // --- 다가오면 인사 (자고 있었으면 깸) ---
  bool near = distCm < 40;
  if (near && !wasNear && !inEvent(now)) {
    addInterest(0.5);
    if (lonelyShown) startEvent(E_HAPPY, M_GRIN, true, T_BACK, A_HOP, 1800, SND_HELLO, "welcome_back");
    else             startEvent(E_WOW, M_O, false, T_HELLO, A_NONE, 1400, SND_WOW, "hello");
    lonelyShown = false;
  }
  wasNear = near;
  if (distCm < 80) lastNearAt = now;           // 책상 근처에 사람이 있음

  // --- 일어나기 게임: 앉은 시간 누적, 자리 비우면 성공 ---
  bool seated = now - lastNearAt < 10000;      // 10초 안에 감지됐으면 앉아 있는 걸로 봄 (센서 튐 방지)
  if (seated) {
    if (!wasSeated && breakEarned) {           // 쉬고 돌아옴 → 칭찬 + 돌봄 점수
      breakEarned = false;
      addInterest(2);
      mood = min(mood + 15, 100.0f);
      startEvent(E_HAPPY, M_GRIN, true, T_GOOD, A_HOP, 2500, SND_HELLO, "break_ok");
      lastCareAt = 0;
      addCare(3);
    }
    if (lastSitTick) sitMs += now - lastSitTick;
  } else {
    unsigned long away = now - lastNearAt;
    if (breakAsked && away > BREAK_AWAY_MS) { breakAsked = false; breakEarned = true; sitMs = 0; }
    if (away > REST_RESET_MS) sitMs = 0;       // 알아서 오래 쉬었으면 초기화
  }
  wasSeated = seated;
  lastSitTick = now;
  if (!lonelyShown && !breakEarned && !sleeping && now - lastNearAt > 180000UL && !inEvent(now)) {
    lonelyShown = true;                        // 3분 넘게 아무도 없음
    startEvent(E_SAD, M_FLAT, false, T_WHERE, A_NONE, 2500, SND_SAD, "lonely");
  }

  // --- 관심도는 서서히 줄어듦 ---
  if (now - lastDecay > 1000) { interest *= 0.97; lastDecay = now; }

  // --- 시간이 지나면 배고파짐 ---
  if (now - lastHunger > HUNGER_STEP_MS) {
    lastHunger = now;
    uint8_t before = hunger;
    hunger = min(100, hunger + (sleeping ? HUNGER_SLEEP : HUNGER_AWAKE));
    if (before < 70 && hunger >= 70 && !sleeping) {
      startEvent(E_SAD, M_WAVY, false, T_HUNGRY, A_NONE, 2500, SND_HUNGRY, "hungry");
    }
    if (hunger % 10 == 0) savePet();
  }

  // --- 1초마다 퍼지 추론 + 잠들기/깨기 + 상태 전송 ---
  if (now - lastFuzzy > 1000) {
    lastFuzzy = now;
    runFuzzy();
    sendStatus();
    static bool oddSec = false;
    oddSec = !oddSec;
    if (oddSec) sendFuzzy();
    breakUrge = inferBreak();
    if (breakUrge >= 0.6 && wasSeated && !sleeping && !inEvent(now) && !listening && now - lastBreakAsk > BREAK_GAP_MS) {
      lastBreakAsk = now;
      if (!breakAsked) { breakAsked = true; startEvent(E_WOW, M_O, false, T_BREAK, A_HOP, 3000, SND_BREAK, "break_ask"); }
      else             startEvent(E_SAD, M_FLAT, false, T_NAG, A_NONE, 3000, SND_BREAK, "break_nag");
    }
    if (!sleeping && energy < 35 && !inEvent(now) && !listening && now - lastSleepyAsk > 300000UL) {
      lastSleepyAsk = now;                    // 졸리면 재워달라고 함 (5분에 한 번)
      startEvent(E_SLEEP, M_O, false, T_TUCKME, A_NONE, 2500, SND_YAWN, "sleepy");
    } else if (!sleeping && energy < 25 && !inEvent(now) && !listening) {
      sleeping = true;
      play(SND_YAWN);
      sendVoice("sleep");
    } else if (sleeping && energy > 35 && !(tucked && covered)) {
      sleeping = false;
      tucked = false;
      float h = hourNow();
      if (h >= 6 && h < 11) startEvent(E_HAPPY, M_SMILE, true, T_MORNING, A_HOP, 2500, SND_HELLO, "morning");
    }
  }

  idleBehavior(now);
  drawFrame(now);
  delay(20);
}
