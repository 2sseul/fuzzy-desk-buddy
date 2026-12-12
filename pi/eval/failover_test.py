"""맥 협업 추론 → 파이 자동 대체(failover) 시간 측정 (파이에서 실행)

1. 맥이 살아 있을 때: 맥에서 판정한 지연시간 (네트워크 왕복 포함)
2. 맥 앱이 꺼졌을 때(포트 닫힘)  : 첫 요청이 파이로 넘어가기까지 걸린 시간
3. 맥이 잠들거나 와이파이가 끊겼을 때(응답 없음): 첫 요청이 파이로 넘어가기까지 걸린 시간
4. 대체 이후 요청: 맥을 건너뛰고 바로 파이에서 판정
사용법: ~/buddy-venv/bin/python eval/failover_test.py [--n 10]
결과: eval/results/failover.csv
"""
import argparse
import csv
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import buddy_pi  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=10)
ap.add_argument("--model", default=buddy_pi.DEFAULT_MODEL)
args = ap.parse_args()
texts = [r["text"] for r in csv.DictReader(open(os.path.join(HERE, "data", "buddy_eval.csv"), encoding="utf-8"))]
texts = texts[::max(1, len(texts) // args.n)][:args.n]
rows = []


def run(label, accel, force_alive):
    lats, backs = [], []
    for i, t in enumerate(texts):
        if force_alive and i == 0:
            accel.alive = True          # 방금 전까지 맥이 살아 있던 상황에서 끊김 발생
        p, lat, b = buddy_pi.classify_auto(t, args.model, accel)
        lats.append(lat); backs.append(b)
        rows.append({"case": label, "i": i, "backend": b, "latency_s": round(lat, 3)})
    first = lats[0]
    rest = statistics.mean(lats[1:]) if len(lats) > 1 else float("nan")
    print(f"  {label:28s} 첫 요청 {first:5.2f}s ({backs[0]})  이후 평균 {rest:5.2f}s ({backs[-1]})")


buddy_pi.classify("안녕", args.model)          # 파이 모델 미리 올려두기
real = buddy_pi.ACCEL
time.sleep(2)
real.alive = real._ping()
print("[1] 맥 살아 있음" if real.alive else "[1] 맥 서버에 연결 안 됨 (serve_mac.sh 실행 확인) — 건너뜀")
if real.alive:
    real.classify("안녕")
    run("mac_alive", real, False)

dead_port = buddy_pi.Accelerator(real.url.rsplit(":", 1)[0] + ":9", watch=False)
dead_port.alive = True
print("[2] 맥 앱 꺼짐 (연결 거부)")
run("mac_app_closed", dead_port, True)

blackhole = buddy_pi.Accelerator("http://10.255.255.1:8080", watch=False)
blackhole.alive = True
print("[3] 맥 응답 없음 (잠자기·와이파이 끊김)")
run("mac_unreachable", blackhole, True)

os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
with open(os.path.join(HERE, "results", "failover.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
print("결과 저장: eval/results/failover.csv")
