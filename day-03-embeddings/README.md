# Day 3: Embeddings and similarity

Embeddings turn meaning into numbers, so "my claim got rejected" finds "the payer rejected the submission" and "the system auto-denied it" without relying on shared words.

Article: [Embeddings Explained With 200 Sentences and One Chart](article.md)

## Scripts

| Script | What it does | API cost |
|---|---|---|
| [`make_data.py`](make_data.py) | Asks Claude for 50 fictional sentences in each of 4 categories, saves [`sentences.csv`](sentences.csv) (`text,category`) | 4 Claude calls, a few cents |
| [`embed_and_search.py`](embed_and_search.py) | Embeds all 200 sentences locally with `all-MiniLM-L6-v2` (384 dims), runs a search, saves [`clusters.png`](clusters.png) | Free (runs on CPU) |
| [`keyword_vs_semantic.py`](keyword_vs_semantic.py) | Runs 5 queries through a word-overlap search and through embeddings, counts top-5 results in the right category | Free |

Run from the repo root:

```powershell
uv add sentence-transformers scikit-learn matplotlib numpy   # once
$env:PYTHONPATH = "."
uv run python day-03-embeddings/make_data.py                  # only to regenerate the data
uv run python day-03-embeddings/embed_and_search.py
uv run python day-03-embeddings/keyword_vs_semantic.py
```

The first run downloads the embedding model (~90 MB) from Hugging Face. After that it runs offline.

## 1. The data

200 fictional sentences, 50 per category: billing, clinical, scheduling, it_support. No real patients.

- 0 duplicates, 0 stray lines, 31–86 characters each (average 57).
- The prompt asked for varied wording, so obvious keywords are rare: **"claim" appears in 0 sentences**, "denied" and "rejected" in 1 each, "password" in 0.

## 2. Embeddings and search

```text
emb shape: (200, 384)
first 5 numbers of sentence 0: [ 0.006  0.025  0.068  0.031 -0.036]
length of vector 0: 1.0
```

Query: **"my claim got rejected"**

| Score | Category | Sentence |
|---:|---|---|
| 0.46 | billing | The payer rejected the submission because of a missing referral number. |
| 0.38 | billing | I'm filing an appeal with the carrier this afternoon. |
| 0.37 | billing | The explanation of benefits says this procedure wasn't covered. |
| 0.34 | billing | Let me verify your eligibility before we proceed. |
| 0.33 | billing | The system auto-denied it because the subscriber ID had a typo. |

5 of 5 are billing, although "claim" appears nowhere in the data. Scores are modest (0.33–0.46): with this model, ranking matters, not the absolute number.

## 3. Cluster chart

![200 sentences: 384 dimensions squeezed to 2](clusters.png)

- **Clinical** forms a tight, separate cluster.
- **Scheduling** mostly occupies its own region.
- **Billing and IT support overlap heavily**: both are administrative language about accounts, systems, IDs and errors.
- The chart is PCA down to 2 of 384 dimensions: good for intuition, not proof.

## 4. Keyword vs semantic search

Top-5 results in the expected category. Keyword search = shared-word count after removing stop words; it returns only sentences with at least one shared word.

| Query | Expected | Keyword | Semantic |
|---|---|---:|---:|
| my claim got rejected | billing | 1/5 (1 result) | **5/5** |
| I can't sign in to the portal | it_support | 3/5 | **5/5** |
| push my visit to Friday | scheduling | 0/5 | **3/5** |
| side effects from the new pills | clinical | 1/5 (2 results) | **5/5** |
| why is my bill so high | billing | 0/5 (1 result) | **4/5** |
| **Total** | | **5/25 (20%)** | **22/25 (88%)** |

What the misses showed:

- **No shared words, no results:** "my claim got rejected" matched only the single sentence containing "rejected".
- **Same word, different meaning:** "sign in" matched "no **sign** of pus" (clinical).
- **Common word, missing intent:** "visit" appears in billing, IT and clinical sentences; the intent word "push" (reschedule) appears nowhere.
- **Semantic misses:** "push my visit to Friday" pulled two billing sentences about a visit (small models lean on topic words). The "why is my bill so high" miss was *"I can see my bill online, but the pay button does nothing."*, labeled IT support but arguably about billing: labels are imperfect too.

## Key findings

- Semantic search matched the right category **88%** of the time vs **20%** for keyword search.
- Embeddings match meaning: "rejected" ≈ "denied" ≈ "wasn't covered" ≈ "appeal".
- Cosine scores are model-specific; never copy a similarity threshold from another model.
- Keyword search still wins on exact terms (IDs, codes, names). Production search is usually hybrid.

## What I learned (in my own words)

- TODO
- TODO
- TODO
