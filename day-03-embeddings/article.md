---
title: "Embeddings Explained With 200 Sentences and One Chart"
seo_title: "Embeddings Explained: Semantic vs Keyword Search, Measured"
meta_description: "A senior engineer explains embeddings with 200 sentences, one cluster chart and real numbers: cosine similarity, normalization, and semantic search at 88% vs keyword at 20%."
slug: embeddings-explained-200-sentences-one-chart
primary_keyword: embeddings explained
secondary_keywords:
  - what is an embedding
  - semantic search vs keyword search
  - cosine similarity
  - vector embeddings
  - sentence transformers
  - all-MiniLM-L6-v2
  - embedding dimensions storage cost
  - normalize embeddings
  - RAG foundations
tags: [AI Architecture, Embeddings, Semantic Search, Python, RAG, GenAI]
series: "AI Architect in 60 Days"
day: 3
reading_time: "10 min"
---

# Embeddings Explained With 200 Sentences and One Chart

*Day 3 of **AI Architect in 60 Days**, a hands-on series where an engineer with 15+ years of building production systems learns AI architecture in public, one measured experiment a day.*

> **TL;DR**
> - An **embedding** turns a piece of text into a fixed-length list of numbers (here, **384**) that captures its meaning. Similar meanings land close together.
> - I searched 200 sentences for **"my claim got rejected"**. The word "claim" appears in **none** of them, yet the top 5 results were all billing: "payer rejected the submission", "filing an appeal", "wasn't covered", "auto-denied".
> - Over 5 queries, **semantic search put the right category in the top 5 88% of the time; keyword search managed 20%.**
> - The cluster chart shows clinical language forming its own island, while **billing and IT support overlap**: both are administrative talk about accounts, systems and IDs.
> - For architects: the embedding model is a long-term commitment. **Switch models and you re-embed everything.** Dimensions drive storage cost, and similarity scores don't transfer between models.

---

## Table of contents

1. [Search that knows "rejected" and "denied" mean the same thing](#search-that-knows-rejected-and-denied-mean-the-same-thing)
2. [Embeddings in plain words: a point on a map of meaning](#embeddings-in-plain-words-a-point-on-a-map-of-meaning)
3. [The experiment: 200 sentences, 4 categories](#the-experiment-200-sentences-4-categories)
4. [Semantic search in one line of math](#semantic-search-in-one-line-of-math)
5. [The cluster chart, and what the overlaps tell you](#the-cluster-chart-and-what-the-overlaps-tell-you)
6. [Keyword vs semantic search: 20% vs 88%](#keyword-vs-semantic-search-20-vs-88)
7. [The architect's view: choosing and living with an embedding model](#the-architects-view-choosing-and-living-with-an-embedding-model)
8. [Production checklist](#production-checklist)
9. [FAQ](#faq)

---

## Search that knows "rejected" and "denied" mean the same thing

Every search box I've built in fifteen years has had the same weakness. Users type their words; documents contain someone else's words. A patient writes *"my claim got rejected."* The billing knowledge base says *"the payer denied the submission"* and *"the procedure wasn't covered."* A `LIKE '%claim%'` query returns nothing, and a human support agent would have found the answer in seconds.

We've patched this for decades with synonym lists, stemming and hand-tuned rules. They help, but they're brittle, and someone has to maintain them forever.

Embeddings fix the problem at its root: they compare **meaning** instead of **words**. Today I tested that claim with 200 sentences, a free model running on my laptop's CPU, and one chart. Every number below is from code I ran, linked at the end.

---

## Embeddings in plain words: a point on a map of meaning

Imagine a map where every sentence is a point, placed so that **sentences with similar meaning sit close together**. "My claim got rejected" and "the payer denied the bill" are neighbors. "Reset my password" is in a different region entirely. "The wound is healing well" is somewhere else again.

An **embedding** is a sentence's coordinates on that map. The map just has far more than two dimensions. The model I used, `all-MiniLM-L6-v2`, places every sentence at a point in **384 dimensions**:

```text
emb shape: (200, 384)
first 5 numbers of sentence 0: [ 0.006  0.025  0.068  0.031 -0.036]
length of vector 0: 1.0
```

Three facts worth knowing:

1. **Every text gets the same number of dimensions.** A five-word sentence and a paragraph both become 384 numbers. That's what makes vectors easy to store (one fixed-width column) and compare (any vector with any other).
2. **No single number means anything on its own.** There's no "billing dimension". Meaning is spread across all 384 together.
3. **Embedding models aren't chat models.** Claude generates text; it doesn't produce embeddings. Embeddings come from separate, specialized models, many of them free and small enough to run locally, like this one.

### Cosine similarity, and why you normalize

To measure "close", you compare the **direction** two vectors point in. That's **cosine similarity**: 1.0 means the same direction (same meaning), around 0 means unrelated.

If you scale every vector to **length 1** first (normalization), cosine similarity becomes a plain **dot product**: multiply matching numbers and add them up. That's why the output above shows `length of vector 0: 1.0`, and why the search below is a single line.

---

## The experiment: 200 sentences, 4 categories

I needed realistic sentences with known labels, and no real patient data. So I asked Claude to write **50 fictional sentences in each of 4 categories**: billing, clinical, scheduling and IT support. I also asked it to **vary the vocabulary**, so the test wouldn't be rigged in favor of keyword matching.

It worked better than I expected. Across all 200 sentences:

| Word | Sentences containing it |
|---|---:|
| claim | **0** |
| denied | 1 |
| rejected | 1 |
| password | **0** |

Real users and real documents are like this. People say the same thing in many ways, and the "obvious" keyword is often missing.

---

## Semantic search in one line of math

Here's the whole search engine:

```python
from sentence_transformers import SentenceTransformer
import numpy as np

model = SentenceTransformer("all-MiniLM-L6-v2")          # 384 dimensions, runs on CPU
emb   = model.encode(texts, normalize_embeddings=True)   # normalized, so dot product = cosine

def search(query, k=5):
    q = model.encode([query], normalize_embeddings=True)[0]
    scores = emb @ q                                     # similarity to all 200 at once
    for i in np.argsort(-scores)[:k]:
        print(f"{scores[i]:.2f}  [{cats[i]}] {texts[i]}")
```

`emb @ q` is a matrix multiply: one dot product against every sentence at once. Then sort and take the top 5.

**Query: "my claim got rejected"**

| Score | Category | Sentence |
|---:|---|---|
| 0.46 | billing | The payer **rejected** the submission because of a missing referral number. |
| 0.38 | billing | I'm filing an **appeal** with the carrier this afternoon. |
| 0.37 | billing | The explanation of benefits says this procedure **wasn't covered**. |
| 0.34 | billing | Let me verify your eligibility before we proceed. |
| 0.33 | billing | The system **auto-denied** it because the subscriber ID had a typo. |

All five are billing. Only one shares a word with the query. The model connected "rejected" with "appeal" (what you do after a rejection), "wasn't covered" and "auto-denied". That's the whole promise of embeddings in one table.

Two honest notes:

- **The scores look low, and that's normal.** Small models rarely go above 0.6–0.7, even for strong matches. What matters is the **ranking**. If you copy a "similarity > 0.8" threshold from a blog post that used a different model, this search returns nothing. **Thresholds are model-specific; calibrate them on your own data.**
- **Result #4 is the right category but not the right intent.** "Verify your eligibility" is billing, but it's not about a rejection. Embeddings capture *topic* strongly and *precise intent* less reliably.

---

## The cluster chart, and what the overlaps tell you

You can't plot 384 dimensions, but **PCA** (principal component analysis) can project them down to the 2 directions where the points spread out most. Here are all 200 sentences:

![200 sentences: 384 dimensions squeezed to 2](clusters.png)

```python
from sklearn.decomposition import PCA
xy = PCA(n_components=2).fit_transform(emb)
```

What the chart shows:

- **Clinical (orange) is an island.** Symptoms, wounds and medications use distinctive language, so they're easy to separate.
- **Scheduling (red) mostly has its own region** at the top, with a few strays toward the middle.
- **Billing (blue) and IT support (green) overlap heavily.** Both are administrative language: accounts, systems, IDs, submissions, errors. A sentence like *"The system auto-denied it because the subscriber ID had a typo"* is billing, but it reads like an IT incident.

The overlap is the useful part. It predicts exactly where search and classification will struggle, and it showed up again in the next experiment.

**One caution:** this is 2 dimensions out of 384, a shadow of the real geometry. Points that overlap here can be well separated in the other 382. Use the chart for intuition, and measure with search.

---

## Keyword vs semantic search: 20% vs 88%

I ran 5 queries through two searches:

- **Keyword search:** rank sentences by how many words they share with the query, after removing stop words like "my" and "the". It returns only sentences with at least one shared word, like a real search box.
- **Semantic search:** the embedding search above.

The score is how many of the top 5 results are in the expected category.

| Query | Expected | Keyword | Semantic |
|---|---|---:|---:|
| my claim got rejected | billing | 1/5 *(only 1 result)* | **5/5** |
| I can't sign in to the portal | it_support | 3/5 | **5/5** |
| push my visit to Friday | scheduling | 0/5 | **3/5** |
| side effects from the new pills | clinical | 1/5 *(only 2 results)* | **5/5** |
| why is my bill so high | billing | 0/5 *(only 1 result)* | **4/5** |
| **Total** | | **5/25 (20%)** | **22/25 (88%)** |

The numbers are clear, but the failures are more instructive. Keyword search failed in three different ways:

1. **No shared words, no results.** "my claim got rejected" returned a single sentence, the only one containing "rejected", while 49 relevant billing sentences went unseen. The user gets an almost-empty page.
2. **Same word, different meaning.** For "I can't sign in to the portal", keyword search returned *"The wound edges are closing nicely with no **sign** of pus."* Keywords can't tell which meaning you intend.
3. **Common word, missing intent.** "push my visit to Friday" scored 0/5. "Visit" appears in billing ("copay at the last visit"), IT ("telehealth visit") and clinical sentences. The intent word, **"push"** (reschedule), appears in no scheduling sentence.

Semantic search wasn't perfect, and its misses are worth reading too:

- **"push my visit to Friday" scored 3/5.** The two misses were billing sentences about a visit. Small models still lean on topic words; larger models usually capture intent better, which is a cost trade-off.
- **"why is my bill so high" scored 4/5, and the "miss" is debatable.** It returned *"I can see my bill online, but the pay button does nothing,"* which is labeled IT support but is plainly about a bill. **Labels are imperfect too.** It's the billing/IT overlap from the chart, showing up in search results.

### Where keyword search still wins

Embeddings blur exact details. If a user searches for a claim number, a CPT code, an error code or a person's name, exact matching is what you want. Most production systems use **hybrid search**: keyword and semantic results combined and re-ranked. That's coming in the RAG weeks.

---

## The architect's view: choosing and living with an embedding model

Today's code took twenty lines. The decisions behind it last for years.

### 1. Model choice is a quality, cost and privacy decision
`all-MiniLM-L6-v2` is small, free and fast on a CPU, and it got 88% here. Larger embedding models usually capture intent better (they'd likely fix the "push my visit" misses), but they cost more per text, either in API fees or in hardware. There's a privacy angle too: **a local model means the text never leaves your infrastructure.** In healthcare, with protected health information, that alone can decide the architecture. Evaluate candidates on **your** queries and **your** documents, the way I did here, before committing.

### 2. Dimensions drive storage cost
Each dimension is typically stored as a 4-byte float:

| Dimensions | Per vector | 1 million vectors | 10 million vectors |
|---:|---:|---:|---:|
| 384 | 1.5 KB | ~1.5 GB | ~15 GB |
| 1,536 | 6 KB | ~6 GB | ~61 GB |
| 3,072 | 12 KB | ~12 GB | ~123 GB |

That's raw vectors only. Vector indexes add overhead, and you often keep more than one copy. More dimensions can mean better quality, but they also mean more storage, memory and search latency, at every scale.

### 3. Switching models means re-embedding everything
Vectors from different models live on **different maps**. A query embedded with model B can't be compared to documents embedded with model A, even if both have 384 dimensions; the numbers mean different things. Change models and you must **re-embed the entire corpus**, and every query, before switching traffic. So:

- **Store the model name and version alongside every vector.**
- **Pin the model version.** A silent upgrade breaks search.
- **Plan migrations like database migrations:** backfill new vectors in parallel, compare quality, then cut over.

### 4. This is the foundation for RAG
Retrieval-augmented generation (week 3) is this exact search, followed by handing the top results to an LLM as context. **If retrieval finds the wrong sentences, the LLM answers from the wrong facts.** The 88% vs 20% gap you saw today is the quality ceiling of every RAG system built on top of it.

---

## Production checklist

- [ ] **Evaluate embedding models on your own data,** with labeled queries like these, before choosing one.
- [ ] **Normalize vectors** and use dot product (or use cosine directly), consistently at index time and query time.
- [ ] **Calibrate similarity thresholds per model.** Never copy one from another model.
- [ ] **Store model name and version with every vector,** and pin the version in code.
- [ ] **Budget storage:** dimensions × 4 bytes × number of chunks, plus index overhead.
- [ ] **Plan for re-embedding** when the model changes: it's a migration, not a config flip.
- [ ] **Keep keyword search for exact terms** (IDs, codes, names) and consider hybrid search.
- [ ] **Decide where text may go.** For sensitive data, prefer models you can run on your own infrastructure.

---

## FAQ

### What is an embedding in simple terms?
An embedding is a list of numbers that represents the meaning of a piece of text, like coordinates on a map of meaning. Texts with similar meanings get coordinates that are close together, even when they use different words.

### What is cosine similarity?
Cosine similarity measures how closely two vectors point in the same direction: 1.0 means identical direction (very similar meaning), around 0 means unrelated. If vectors are normalized to length 1, cosine similarity equals the dot product, which makes search a fast matrix multiply.

### Why normalize embeddings?
Normalizing scales every vector to length 1, so only direction (meaning) matters, not magnitude. It also lets you use a simple dot product instead of the full cosine formula, which is faster and is what most vector databases optimize for.

### What is the difference between keyword search and semantic search?
Keyword search matches the same words; semantic search matches the same meaning. In my test with 200 sentences and 5 queries, semantic search put the right category in the top 5 results 88% of the time, compared with 20% for keyword search.

### How many dimensions should an embedding have?
It depends on the model. Small models like `all-MiniLM-L6-v2` use 384; larger ones commonly use 768 to 3,072. More dimensions can capture more nuance, but they increase storage and search cost. Evaluate quality on your own data rather than assuming bigger is better.

### Can I switch embedding models later?
Yes, but you must re-embed every document and query with the new model, because vectors from different models aren't comparable. Treat it as a data migration and store the model version with each vector.

### Does Claude create embeddings?
No. Claude is a text generation model. Embeddings come from dedicated embedding models, either via an API or run locally like the free `all-MiniLM-L6-v2` used here.

---

## Key takeaways

1. **An embedding is a point on a map of meaning:** 384 numbers here, the same length for every text.
2. **Semantic search beat keyword search 88% to 20%** on the same 5 queries.
3. **Similarity scores are model-specific.** Rank by them; don't hard-code thresholds from elsewhere.
4. **Overlapping clusters predict where search will struggle.** Billing and IT overlapped in the chart and in the results.
5. **Your embedding model is a long-term commitment:** changing it means re-embedding everything.

---

**Code for this article:** [`day-03-embeddings/`](.) in the [AI Architect in 60 Days](https://github.com/hitendra1851/ai-architect-60-days) repo.
**Cost of today's experiments:** a few cents for the 4 Claude calls that generated the dataset. The embeddings, search and chart ran locally for free.

*If you're an experienced engineer moving into AI architecture, follow along. Every day is one concept, one experiment and real numbers.*
