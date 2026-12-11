import csv, re, numpy as np
from sentence_transformers import SentenceTransformer

rows  = list(csv.DictReader(open("day-03-embeddings/sentences.csv", encoding="utf-8")))
texts = [r["text"] for r in rows]
cats  = [r["category"] for r in rows]

QUERIES = [  # (query, expected category)
    ("my claim got rejected",              "billing"),
    ("I can't sign in to the portal",      "it_support"),
    ("push my visit to Friday",            "scheduling"),
    ("side effects from the new pills",    "clinical"),
    ("why is my bill so high",             "billing"),
]

STOP = {"my", "i", "the", "to", "a", "an", "is", "so", "from", "in", "why", "can't", "got"}

def words(t):
    return set(re.findall(r"[a-z']+", t.lower())) - STOP

def keyword_search(query, k=5):
    q = words(query)
    scores = [len(q & words(t)) for t in texts]          # shared-word count
    ranked = [i for i in np.argsort(scores)[::-1] if scores[i] > 0]
    return ranked[:k]                                     # may return fewer than k

model = SentenceTransformer("all-MiniLM-L6-v2")
emb   = model.encode(texts, normalize_embeddings=True)

def semantic_search(query, k=5):
    q = model.encode([query], normalize_embeddings=True)[0]
    return list(np.argsort(-(emb @ q))[:k])

print(f"{'query':35} {'expected':11} {'keyword':>8} {'semantic':>9}")
for query, expected in QUERIES:
    kw  = keyword_search(query)
    sem = semantic_search(query)
    kw_hits  = sum(cats[i] == expected for i in kw)
    sem_hits = sum(cats[i] == expected for i in sem)
    print(f"{query:35} {expected:11} {kw_hits:>5}/5 {sem_hits:>6}/5"
        f"   (keyword returned {len(kw)} results)")