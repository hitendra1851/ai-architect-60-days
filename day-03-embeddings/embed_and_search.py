import csv, numpy as np, matplotlib.pyplot as plt
from sentence_transformers import SentenceTransformer
from sklearn.decomposition import PCA

rows  = list(csv.DictReader(open("day-03-embeddings/sentences.csv", encoding="utf-8")))
texts = [r["text"] for r in rows]
cats  = [r["category"] for r in rows]

model = SentenceTransformer("all-MiniLM-L6-v2")          # 384 dimensions, runs on CPU
emb   = model.encode(texts, normalize_embeddings=True)   # normalised, so dot product = cosine

print("emb shape:", emb.shape)                                    # NEW: (sentences, dimensions)
print("first 5 numbers of sentence 0:", np.round(emb[0][:5], 3))  # NEW: what a vector looks like
print("length of vector 0:", round(float(np.linalg.norm(emb[0])), 3), "\n")  # NEW: should be 1.0

def search(query, k=5):
    q = model.encode([query], normalize_embeddings=True)[0]
    scores = emb @ q
    for i in np.argsort(-scores)[:k]:
        print(f"{scores[i]:.2f}  [{cats[i]}] {texts[i]}")

search("my claim got rejected")

xy = PCA(n_components=2).fit_transform(emb)
for c in sorted(set(cats)):
    idx = [i for i, x in enumerate(cats) if x == c]
    plt.scatter(xy[idx, 0], xy[idx, 1], label=c, s=12)
plt.legend(); plt.title("200 sentences: 384 dimensions squeezed to 2")
plt.savefig("day-03-embeddings/clusters.png", dpi=150)