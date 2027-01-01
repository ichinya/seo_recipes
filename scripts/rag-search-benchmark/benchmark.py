"""Offline retrieval baseline and evaluation. No model/API/network calls."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORD = re.compile(r"[^\W_]+", re.UNICODE)


def load_json(path):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key!r}")
            result[key] = value
        return result

    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def tokenize(text):
    return WORD.findall(text.casefold().replace("ё", "е"))


def content(raw):
    # Keep headings and code words: this is a documented lexical baseline,
    # not a reproduction of VuePress search or a production Markdown parser.
    text = raw.decode("utf-8")
    if text.startswith("---\n"):
        parts = text.split("\n---\n", 1)
        if len(parts) == 2:
            text = parts[1]
    return text


def load_manifest(path=HERE / "manifest.json"):
    data = load_json(path)
    if not isinstance(data, dict):
        raise ValueError("manifest must be a JSON object")
    revision = data.get("source_revision")
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1 or not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("unsupported manifest or source revision")
    rows = data.get("documents")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("document count outside 1..1000")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("sha256"), str):
            raise ValueError("invalid document record")
        name = row.get("id", "")
        path = PurePosixPath(name)
        if not name.startswith("docs/") or path.suffix != ".md" or ".." in path.parts or str(path) != name or "\\" in name:
            raise ValueError("invalid document ID")
        if name in seen or not re.fullmatch(r"[a-f0-9]{64}", row.get("sha256", "")):
            raise ValueError("duplicate document ID or invalid checksum")
        seen.add(name)
    return data


def load_documents(manifest, root=ROOT):
    result, total = {}, 0
    for row in manifest["documents"]:
        # A fixed object is read even if another PR changes the working tree.
        obj = manifest["source_revision"] + ":" + row["id"]
        proc = subprocess.run(["git", "show", obj], cwd=root, capture_output=True, timeout=15)
        if proc.returncode:
            raise ValueError("source revision unavailable; fetch the documented commit first")
        raw = proc.stdout
        total += len(raw)
        if len(raw) > 2 * 1024 * 1024 or total > 32 * 1024 * 1024:
            raise ValueError("corpus byte limit exceeded")
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("source content checksum mismatch")
        result[row["id"]] = content(raw)
    return result


def load_queries(documents, path=HERE / "queries.json"):
    data = load_json(path)
    if not isinstance(data, dict):
        raise ValueError("query set must be a JSON object")
    rows = data.get("queries")
    if data.get("schema_version") != 1 or not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("invalid query set")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid query record")
        qid = row.get("id")
        if not isinstance(qid, str) or not qid or qid in seen or not isinstance(row.get("text"), str) or not tokenize(row["text"]):
            raise ValueError("duplicate or invalid query")
        labels = row.get("relevance")
        if not isinstance(labels, dict) or not labels or not any(type(v) is int and v > 0 for v in labels.values()):
            raise ValueError("query needs a known relevant document")
        for doc, grade in labels.items():
            if doc not in documents or type(grade) is not int or not 0 <= grade <= 3:
                raise ValueError("unknown judged document or invalid grade")
        seen.add(qid)
    return data


class BM25:
    def __init__(self, documents, k1=1.2, b=0.75):
        if not documents or k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("invalid BM25 input")
        self.freq = {key: Counter(tokenize(value)) for key, value in documents.items()}
        self.length = {key: sum(value.values()) for key, value in self.freq.items()}
        self.average = sum(self.length.values()) / len(self.length)
        self.df = Counter(word for terms in self.freq.values() for word in terms)
        self.k1, self.b = k1, b

    def rank(self, query, k=20):
        if type(k) is not int or k <= 0:
            raise ValueError("k must be positive")
        terms, scores = sorted(set(tokenize(query))), []
        if not self.average:
            return []
        for key, frequencies in self.freq.items():
            score = 0.0
            for term in terms:
                count = frequencies.get(term, 0)
                if not count:
                    continue
                df = self.df[term]
                idf = math.log1p((len(self.freq) - df + 0.5) / (df + 0.5))
                norm = count + self.k1 * (1 - self.b + self.b * self.length[key] / self.average)
                score += idf * count * (self.k1 + 1) / norm
            if score > 0:
                scores.append((key, score))
        return [key for key, _ in sorted(scores, key=lambda x: (-x[1], x[0]))[:k]]


def metrics(ranking, labels, k=10):
    if type(k) is not int or k <= 0 or len(set(ranking)) != len(ranking):
        raise ValueError("invalid cutoff or duplicate result")
    top = ranking[:k]
    relevant = {key for key, value in labels.items() if value > 0}
    if not relevant:
        raise ValueError("no relevant labels")
    recall = len(set(top) & relevant) / len(relevant)
    reciprocal = next((1 / rank for rank, key in enumerate(top, 1) if key in relevant), 0.0)
    dcg = sum((2 ** labels.get(key, 0) - 1) / math.log2(rank + 1) for rank, key in enumerate(top, 1))
    ideal = sum((2 ** grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(sorted(labels.values(), reverse=True)[:k], 1))
    return {f"recall@{k}": recall, f"mrr@{k}": reciprocal, f"ndcg@{k}": dcg / ideal,
            f"judged_fraction@{k}": sum(key in labels for key in top) / len(top) if top else 0.0}


def identity(manifest, queries):
    return {"source_revision": manifest["source_revision"], "corpus_digest": digest(manifest["documents"]),
            "query_set_digest": digest(queries["queries"])}


def evaluate(run, manifest, queries):
    if not isinstance(run, dict):
        raise ValueError("run must be a JSON object")
    if not isinstance(run.get("method"), str) or not run["method"].strip():
        raise ValueError("run needs a nonempty method name")
    if run.get("schema_version") != 1 or any(run.get(key) != value for key, value in identity(manifest, queries).items()):
        raise ValueError("run belongs to another corpus or query set")
    known_docs = {row["id"] for row in manifest["documents"]}
    known_queries = {row["id"] for row in queries["queries"]}
    rankings = run.get("rankings")
    if not isinstance(rankings, dict) or set(rankings) - known_queries:
        raise ValueError("unknown query in results")
    for ranking in rankings.values():
        if not isinstance(ranking, list) or any(not isinstance(key, str) or key not in known_docs for key in ranking):
            raise ValueError("unknown document in results")
        if len(set(ranking)) != len(ranking):
            raise ValueError("duplicate ranked document")
    per_query = {row["id"]: metrics(rankings.get(row["id"], []), row["relevance"]) for row in queries["queries"]}
    first = next(iter(per_query.values()))
    return {"schema_version": 1, **identity(manifest, queries), "method": run["method"],
            "judgment_status": queries.get("judgment_status", "unspecified"),
            "documents": len(known_docs), "queries": len(known_queries),
            "missing_queries": sorted(known_queries - set(rankings)),
            "metrics": {key: sum(row[key] for row in per_query.values()) / len(per_query) for key in first},
            "per_query": per_query}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("baseline", "evaluate"))
    parser.add_argument("--run", type=Path, help="saved result JSON for evaluate")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest()
        queries = load_queries({row["id"] for row in manifest["documents"]})
        if args.mode == "baseline":
            documents = load_documents(manifest)
            index = BM25(documents)
            rankings, latency = {}, []
            for row in queries["queries"]:
                start = time.perf_counter()
                rankings[row["id"]] = index.rank(row["text"])
                latency.append((time.perf_counter() - start) * 1000)
            run = {"schema_version": 1, **identity(manifest, queries), "method": "bm25-stdlib-v1",
                   "rankings": rankings, "local_query_latency_ms": latency,
                   "model_calls": 0, "remote_requests": 0}
            # Validate output with the same contract used for later model runs.
            evaluate(run, manifest, queries)
            output = run
        else:
            if args.run is None:
                raise ValueError("evaluate requires --run")
            output = evaluate(load_json(args.run), manifest, queries)
        args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({"status": "ok", "mode": args.mode, "queries": len(queries["queries"])}))
        return 0
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError) as error:
        print(f"Benchmark error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
