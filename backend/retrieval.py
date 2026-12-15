import hashlib
import json
import math
import re
import sqlite3
from collections import Counter

from .vault import guarded


def tokens(text):
    return re.findall(r"\w+", text.casefold())


def rank(query, sources, vectors=None):
    docs = [Counter(tokens(s["path"] + " " + s["text"])) for s in sources]
    lengths = [sum(d.values()) for d in docs]
    average = sum(lengths) / max(1, len(docs)) or 1
    terms = set(tokens(query))
    idf = {
        t: math.log1p(
            (len(docs) - sum(t in d for d in docs) + 0.5)
            / (sum(t in d for d in docs) + 0.5)
        )
        for t in terms
    }
    scores = [
        sum(
            idf[t] * d[t] * 2.2 / (d[t] + 1.2 * (0.25 + 0.75 * n / average))
            for t in terms
        )
        for d, n in zip(docs, lengths)
    ]
    orders = [sorted(range(len(docs)), key=scores.__getitem__, reverse=True)]
    if vectors:
        q, *embeddings = vectors

        def cosine(i):
            e = embeddings[i]
            return sum(a * b for a, b in zip(q, e)) / (
                math.hypot(*q) * math.hypot(*e) or 1
            )

        orders.append(sorted(range(len(docs)), key=cosine, reverse=True))
    fusion = Counter()
    for order in orders:
        for position, index in enumerate(order):
            fusion[index] += 1 / (60 + position)
    return [sources[i] for i, _ in fusion.most_common()]


def cached_vectors(root, model, texts, embed):
    path = guarded(root, ".cerra/embeddings.sqlite")
    db = sqlite3.connect(path)
    try:
        db.execute(
            "CREATE TABLE IF NOT EXISTS vectors (model TEXT, hash TEXT, data TEXT, PRIMARY KEY(model,hash))"
        )
        results = []
        for text in texts:
            digest = hashlib.sha256(text.encode()).hexdigest()
            row = db.execute(
                "SELECT data FROM vectors WHERE model=? AND hash=?", (model, digest)
            ).fetchone()
            if row:
                vector = json.loads(row[0])
            else:
                vector = embed(text)
                db.execute(
                    "INSERT OR REPLACE INTO vectors VALUES(?,?,?)",
                    (model, digest, json.dumps(vector)),
                )
            results.append(vector)
        db.commit()
        return results
    finally:
        db.close()


def chunks(body):
    if "|" in body or len(body) <= 1900:
        yield body
        return
    for i in range(0, len(body), 1800):
        yield body[i : i + 1900]


def select(root, sources, query, budget, embedding=None):
    def cost(item):
        return len(json.dumps(item, ensure_ascii=False).encode()) + 40

    if sum(map(cost, sources)) <= budget:
        return "Integral", sources
    pieces = [dict(s, text=b) for s in sources for b in chunks(s["text"])]
    vectors = None
    if embedding:
        model, embed = embedding
        vectors = [
            embed(query),
            *cached_vectors(root, model, [s["text"] for s in pieces], embed),
        ]
    chosen = []
    for item in rank(query, pieces, vectors):
        n = cost(item)
        if n <= budget:
            chosen.append(item)
            budget -= n
    return "BM25 + embeddings" if vectors else "BM25", chosen
