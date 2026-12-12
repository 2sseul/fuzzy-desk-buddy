/*
 * 퍼지 데스크 버디 v2 (아두이노 쪽)
 *  - 센서 + 상호작용 → 퍼지 감정 엔진 → LCD 표정 / 부저 / LED
 *  - 라즈베리파이 SLM이 보낸 "사용자 감정 확률"을 퍼지 소속도로 받아 함께 추론
 *
 * 파이 → 아두이노 (USB 시리얼, 9600bps, 한 줄씩)
 *   E,기쁨,슬픔,화남,중립\n   예) E,0.70,0.10,0.05,0.15
 *   L1\n  (말 듣는 중)   L0\n (듣기 끝)
 * 아두이노 → 파이 (1초마다)
 *   S,밝기,거리,온도,관심도,기분,에너지\n
 *
 * 라이브러리: LiquidCrystal I2C (Frank de Brabander), DHT sensor library (Adafruit)
 */

#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <DHT.h>

// ---------------- 핀 (배선표와 동일) ----------------
#define PIN_DHT      2
#define PIN_TICKLE   3
#define PIN_TILT     4
#define PIN_LED_Y    5   // 노랑: 말 듣는 중
#define PIN_LED_B    6   // 파랑: 기분 좋음
#define PIN_LED_R    7   // 빨강: 기분 나쁨
#define PIN_BUZZER   8
#define PIN_TRIG     9
#define PIN_ECHO     10
#define PIN_LIGHT    A0
#define PIN_JOY_X    A1
#define PIN_JOY_Y    A2

const bool LIGHT_INVERT = true;   // 손으로 가렸을 때 밝기가 올라가면 false로

LiquidCrystal_I2C lcd(0x27, 16, 2);
DHT dht(PIN_DHT, DHT11);

// ---------------- 상태 ----------------
float interest = 3;
float mood = 50, energy = 50;
float tempC = 24, lightLv = 0.5, distCm = 200;

// 파이(SLM)에서 받은 사용자 감정 확률
float pHappy = 0, pSad = 0, pAngry = 0, pNeutral = 0;
unsigned long lastEmotionAt = 0;
const unsigned long EMOTION_FADE_MS = 30000;   // 30초에 걸쳐 영향이 사라짐
bool listening = false;

unsigned long lastTickle = 0, tickleWindowStart = 0;
int tickleCount = 0;
unsigned long lastPet = 0, lastDht = 0, lastFuzzy = 0, lastDecay = 0, lastShake = 0;
unsigned long eventUntil = 0;
bool wasNear = false;
int lastTilt = HIGH;

// ======================================================
//                    퍼지 엔진
// ======================================================
float tri(float x, float a, float b, float c) {
  if (x <= a || x >= c) return 0;
  return x <= b ? (x - a) / (b - a) : (c - x) / (c - b);
}
float lowSh(float x, float a, float b) {
  if (x <= a) return 1;
  if (x >= b) return 0;
  return (b - x) / (b - a);
}
float highSh(float x, float a, float b) {
  if (x <= a) return 0;
  if (x >= b) return 1;
  return (x - a) / (b - a);
}

float L_dark, L_mid, L_bright;
float D_near, D_mid, D_far;
float I_low, I_mid, I_high;
float T_ok, T_hot;
float U_happy, U_sad, U_angry, U_neutral;   // 사용자 감정 (SLM 확률 × 시간 감쇠)

void fuzzify() {
  L_dark   = lowSh(lightLv, 0.2, 0.4);
  L_mid    = tri(lightLv, 0.2, 0.5, 0.8);
  L_bright = highSh(lightLv, 0.6, 0.8);

  D_near = lowSh(distCm, 30, 50);
  D_mid  = tri(distCm, 30, 60, 100);
  D_far  = highSh(distCm, 70, 100);

  I_low  = lowSh(interest, 2, 4);
  I_mid  = tri(interest, 2, 5, 8);
  I_high = highSh(interest, 6, 8);

  T_ok  = lowSh(tempC, 26, 29);
  T_hot = highSh(tempC, 26, 29);

  // SLM 확률을 그대로 소속도로 쓰되, 시간이 지나면 서서히 약해지게
  float w = 0;
  if (lastEmotionAt > 0) {
    unsigned long dt = millis() - lastEmotionAt;
    if (dt < EMOTION_FADE_MS) w = 1.0 - (float)dt / EMOTION_FADE_MS;
  }
  U_happy = pHappy * w;  U_sad = pSad * w;  U_angry = pAngry * w;  U_neutral = pNeutral * w;
}

float num, den;
void rule(float w, float out) { num += w * out; den += w; }
float AND2(float a, float b) { return min(a, b); }

float inferMood() {
  num = den = 0;
  // 환경·상호작용 규칙
  rule(AND2(I_high, T_ok),  90);
  rule(AND2(I_mid, D_near), 75);
  rule(AND2(I_mid, D_mid),  60);
  rule(AND2(I_mid, D_far),  50);
  rule(AND2(I_low, D_near), 50);
  rule(AND2(I_low, D_mid),  35);
  rule(AND2(I_low, D_far),  15);
  rule(AND2(I_high, T_hot), 25);
  // 사용자 감정(SLM) 규칙 — 사용자의 감정에 공감
  rule(U_happy, 95);                  // 사용자가 기쁘면 같이 행복
  rule(AND2(U_sad, D_near), 30);      // 가까이서 슬퍼하면 같이 시무룩
  rule(U_sad, 35);
  rule(U_angry, 20);                  // 화내면 위축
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
  rule(AND2(T_hot, highSh(lightLv, 0.2, 0.4)), 25);
  rule(U_happy, 90);
  rule(U_sad, 25);
  rule(U_angry, 75);                  // 놀라서 깨어 있음
  return den == 0 ? 50 : num / den;
}

void runFuzzy() {
  fuzzify();
  float m = inferMood();
  float e = inferEnergy();
  mood   = mood   * 0.7 + m * 0.3;
  energy = energy * 0.7 + e * 0.3;
}

// ======================================================
//                    소리
// ======================================================
void playNotes(const int *notes, const int *durs, int n) {
  for (int i = 0; i < n; i++) {
    if (notes[i] > 0) tone(PIN_BUZZER, notes[i], durs[i]);
    delay(durs[i] * 1.2);
  }
  noTone(PIN_BUZZER);
}
const int laughN[] = {880, 988, 880, 988, 1047}; const int laughD[] = {80, 80, 80, 80, 150};
const int angryN[] = {300, 250, 200};             const int angryD[] = {150, 150, 300};
const int petN[]   = {1319, 1568};                const int petD[]   = {70, 120};
const int hiN[]    = {784, 1047};                 const int hiD[]    = {100, 150};
const int dizzyN[] = {600, 500, 600, 500, 400};   const int dizzyD[] = {60, 60, 60, 60, 120};
const int sleepN[] = {523, 392, 330};             const int sleepD[] = {300, 300, 500};
const int singN[]  = {523, 587, 659, 523, 659, 784}; const int singD[] = {150, 150, 150, 150, 150, 300};
const int sadN[]   = {440, 392, 349};             const int sadD[]   = {250, 250, 400};

// ======================================================
//                    얼굴
// ======================================================
String lastFace = "", lastMsg = "";
void show(const String &face, const String &msg) {
  if (face == lastFace && msg == lastMsg) return;
  lcd.clear();
  lcd.setCursor((16 - face.length()) / 2, 0); lcd.print(face);
  lcd.setCursor((16 - msg.length()) / 2, 1);  lcd.print(msg);
  lastFace = face; lastMsg = msg;
}
void eventFace(const String &face, const String &msg, unsigned long ms) {
  show(face, msg);
  eventUntil = millis() + ms;
}

void moodFace() {
  if (listening)                       show("( o.o )", "listening...");
  else if (energy < 25)                show("( -_- ) zZ", "sleepy...");
  else if (mood >= 70 && energy >= 60) show("( ^o^ )", "Yay! Play!");
  else if (mood >= 70)                 show("( ^_^ )", "I'm happy");
  else if (mood >= 45)                 show("( o_o )", "Hmm?");
  else if (tempC >= 28)                show("( >_< )", "Too hot!!");
  else                                 show("( T_T )", "So lonely...");
}

void updateLeds() {
  digitalWrite(PIN_LED_Y, listening ? HIGH : LOW);
  digitalWrite(PIN_LED_B, mood >= 60 ? HIGH : LOW);
  digitalWrite(PIN_LED_R, mood < 40 ? HIGH : LOW);
}

// ======================================================
//                    센서
// ======================================================
float readDistance() {
  digitalWrite(PIN_TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  long us = pulseIn(PIN_ECHO, HIGH, 25000);
  if (us == 0) return 400;
  return us / 58.0;
}
void addInterest(float v) { interest = constrain(interest + v, 0, 10); }

// ======================================================
//                    파이와 통신
// ======================================================
char lineBuf[48];
byte lineLen = 0;

void handleLine(char *s) {
  if (s[0] == 'L') {                         // L1 / L0
    listening = (s[1] == '1');
    return;
  }
  if (s[0] == 'E' && s[1] == ',') {          // E,h,s,a,n
    float v[4] = {0, 0, 0, 0};
    int idx = 0;
    char *tok = strtok(s + 2, ",");
    while (tok && idx < 4) { v[idx++] = atof(tok); tok = strtok(NULL, ","); }
    if (idx < 4) return;
    pHappy = v[0]; pSad = v[1]; pAngry = v[2]; pNeutral = v[3];
    lastEmotionAt = millis();
    listening = false;
    addInterest(1.0);                          // 말을 걸어준 것도 관심

    // 가장 큰 감정에 즉시 반응
    float mx = max(max(pHappy, pSad), max(pAngry, pNeutral));
    if (mx == pHappy)      { eventFace("( ^o^ )/", "Yay! Me too!", 2500); playNotes(singN, singD, 6); }
    else if (mx == pSad)   { eventFace("( ;_; )", "It's okay...", 2500);  playNotes(sadN, sadD, 3); }
    else if (mx == pAngry) { eventFace("( O_O; )", "S-sorry...", 2500);   playNotes(angryN, angryD, 3); }
    else                   { eventFace("( o_o )", "Mhm, I see", 2000);    playNotes(petN, petD, 2); }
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
  Serial.println(energy, 0);
}

// ======================================================
void setup() {
  Serial.begin(9600);
  pinMode(PIN_TICKLE, INPUT_PULLUP);
  pinMode(PIN_TILT, INPUT_PULLUP);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_LED_Y, OUTPUT); pinMode(PIN_LED_B, OUTPUT); pinMode(PIN_LED_R, OUTPUT);
  lcd.init(); lcd.backlight();
  dht.begin();
  lastTilt = digitalRead(PIN_TILT);
  randomSeed(analogRead(A3));
  eventFace("( ^o^ )/", "Hello!", 1500);
  playNotes(hiN, hiD, 2);
}

void loop() {
  unsigned long now = millis();
  readPi();

  // --- 센서 ---
  float lv = analogRead(PIN_LIGHT) / 1023.0;
  lightLv = LIGHT_INVERT ? 1.0 - lv : lv;
  distCm = readDistance();
  if (now - lastDht > 2000) {
    float t = dht.readTemperature();
    if (!isnan(t)) tempC = t;
    lastDht = now;
  }

  // --- 간지럼 버튼 ---
  if (digitalRead(PIN_TICKLE) == LOW && now - lastTickle > 300) {
    lastTickle = now;
    if (now - tickleWindowStart > 5000) { tickleWindowStart = now; tickleCount = 0; }
    tickleCount++;
    if (tickleCount <= 3) { addInterest(1.5); eventFace("( >v< )", "HAHA!", 1200); playNotes(laughN, laughD, 5); }
    else { addInterest(-1); eventFace("( `^' )", "STOP IT!", 1500); playNotes(angryN, angryD, 3); }
  }

  // --- 조이스틱 쓰다듬기 ---
  int jx = analogRead(PIN_JOY_X) - 512, jy = analogRead(PIN_JOY_Y) - 512;
  if ((abs(jx) > 300 || abs(jy) > 300) && now - lastPet > 800) {
    lastPet = now;
    addInterest(1);
    eventFace("( ^ ^ ) <3", "purr~", 1000);
    playNotes(petN, petD, 2);
  }

  // --- 흔들기 ---
  int tilt = digitalRead(PIN_TILT);
  bool tiltChanged = (tilt != lastTilt);
  lastTilt = tilt;
  if (tiltChanged && now - lastShake > 2000) {
    lastShake = now;
    eventFace("( @_@ )", "dizzy~~", 1200);
    playNotes(dizzyN, dizzyD, 5);
  }

  // --- 사람이 다가옴 ---
  bool near = distCm < 40;
  if (near && !wasNear && now > eventUntil) {
    addInterest(0.5);
    eventFace("( o_o )!", "Oh! Hi!", 1200);
    playNotes(hiN, hiD, 2);
  }
  wasNear = near;

  // --- 방치하면 관심도 감소 ---
  if (now - lastDecay > 1000) { interest *= 0.97; lastDecay = now; }

  // --- 1초마다 퍼지 추론 + 상태 전송 ---
  if (now - lastFuzzy > 1000) {
    runFuzzy();
    sendStatus();
    lastFuzzy = now;

    if (mood > 70 && energy > 60 && random(100) < 4 && now > eventUntil) {
      eventFace("( ^o^ ) ~", "LA LA LA~", 1500);
      playNotes(singN, singD, 6);
    }
    static bool wasSleepy = false;
    bool sleepy = energy < 25;
    if (sleepy && !wasSleepy) playNotes(sleepN, sleepD, 3);
    wasSleepy = sleepy;
  }

  updateLeds();
  if (now > eventUntil) moodFace();
  delay(30);
}
