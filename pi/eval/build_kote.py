"""KOTE(한국어 온라인 댓글 감정 데이터셋, MIT 라이선스)를 버디의 4가지 감정으로 묶어
평가셋(kote_eval.csv)과 파인튜닝용 학습 데이터(kote_train.csv)를 만듦.

출처: Jeon, Lee, Kim (2024). User Guide for KOTE: Korean Online That-gul Emotions Dataset. LREC-COLING 2024.
      https://github.com/searle-j/KOTE
라벨 묶기: 43개 감정 중 기쁨·슬픔·화남 계열을 4가지로 묶고, '없음'만 있는 문장은 중립.
          한 문장의 라벨 중 한 그룹이 75% 이상이고 라벨이 2개 이상일 때만 사용 (애매한 문장 제외).
사용법: python build_kote.py <KOTE 폴더>   (train.tsv, val.tsv, test.tsv)
"""
import collections
import csv
import random
import sys

L = ["불평/불만", "환영/호의", "감동/감탄", "지긋지긋", "고마움", "슬픔", "화남/분노", "존경", "기대감", "우쭐댐/무시함",
     "안타까움/실망", "비장함", "의심/불신", "뿌듯함", "편안/쾌적", "신기함/관심", "아껴주는", "부끄러움", "공포/무서움", "절망",
     "한심함", "역겨움/징그러움", "짜증", "어이없음", "없음", "패배/자기혐오", "귀찮음", "힘듦/지침", "즐거움/신남", "깨달음",
     "죄책감", "증오/혐오", "흐뭇함(귀여움/예쁨)", "당황/난처", "경악", "부담/안_내킴", "서러움", "재미없음", "불쌍함/연민", "놀람",
     "행복", "불안/걱정", "기쁨", "안심/신뢰"]
GROUPS = {
    "happy": ["환영/호의", "감동/감탄", "고마움", "기대감", "뿌듯함", "편안/쾌적", "즐거움/신남", "흐뭇함(귀여움/예쁨)", "행복", "기쁨", "안심/신뢰"],
    "sad": ["슬픔", "안타까움/실망", "절망", "패배/자기혐오", "힘듦/지침", "서러움", "불쌍함/연민", "죄책감"],
    "angry": ["불평/불만", "지긋지긋", "화남/분노", "짜증", "어이없음", "증오/혐오", "역겨움/징그러움", "한심함"],
}
GROUP_OF = {L.index(l): g for g, ls in GROUPS.items() for l in ls}
NONE = L.index("없음")


def label_of(labels):
    if labels == [NONE]:
        return "neutral"
    groups = collections.Counter(GROUP_OF[x] for x in labels if x in GROUP_OF)
    if not groups or len(labels) < 2:
        return None
    g, n = groups.most_common(1)[0]
    return g if n / sum(groups.values()) >= 0.75 else None


def load(path):
    out = []
    for row in csv.reader(open(path, encoding="utf-8"), delimiter="\t"):
        labs = [int(x) for x in row[2].split(",") if x.strip()]
        g = label_of(labs)
        text = row[1].strip()
        if g and 4 <= len(text) <= 120:
            out.append((text, g))
    return out


def main(folder, per_class=40, cap=600):
    """평가셋: 클래스당 40문장 (기쁨·슬픔·화남은 test+val에서, 중립은 문장이 적어 전체에서 뽑고 학습셋에서 제외)
    학습셋: train에서 클래스당 최대 600문장 (불균형 완화)"""
    random.seed(42)
    held = load(f"{folder}/test.tsv") + load(f"{folder}/val.tsv")
    train = load(f"{folder}/train.tsv")
    by_held, by_train = collections.defaultdict(list), collections.defaultdict(list)
    for t, g in held:
        by_held[g].append(t)
    for t, g in train:
        by_train[g].append(t)

    neutral_pool = by_held["neutral"] + by_train["neutral"]
    random.shuffle(neutral_pool)
    eval_rows = [(t, "neutral") for t in neutral_pool[:per_class]]
    for g in ["happy", "sad", "angry"]:
        eval_rows += [(t, g) for t in random.sample(by_held[g], per_class)]
    eval_texts = {t for t, _ in eval_rows}
    with open("data/kote_eval.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text", "label"])
        w.writerows(eval_rows)
    print("평가셋", collections.Counter(g for _, g in eval_rows), "→ data/kote_eval.csv")

    by_train["neutral"] = [t for t in neutral_pool[per_class:]]
    rows = []
    for g, v in by_train.items():
        v = [t for t in v if t not in eval_texts]
        rows += [(t, g) for t in random.sample(v, min(cap, len(v)))]
    random.shuffle(rows)
    with open("data/kote_train.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text", "label"])
        w.writerows(rows)
    print("학습셋", collections.Counter(g for _, g in rows), "→ data/kote_train.csv")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "kote")
