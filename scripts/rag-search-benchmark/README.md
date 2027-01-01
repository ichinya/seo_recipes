# Offline RAG search benchmark

See the [recipe](../../docs/hosting/testing/selectel-token-factory-rag-search.md) for sources, model experiment and limitations.

Python 3.11+ and Git are sufficient. This script makes no network requests and never loads credentials. Run from the repository root:

```sh
python3 -B -m unittest discover -s scripts/rag-search-benchmark -v
python3 -B scripts/rag-search-benchmark/benchmark.py baseline --output /tmp/seo-rag-baseline.json
python3 -B scripts/rag-search-benchmark/benchmark.py evaluate --run /tmp/seo-rag-baseline.json --output /tmp/seo-rag-evaluation.json
```

`manifest.json` pins 100 public Markdown articles to commit `21653a97fb41c45a22f35addc8d50ef1da803cee` and their byte checksums. `git show` reads that object even when the working tree has changed. A shallow checkout must first fetch the documented commit; the script does not silently substitute current files. Fifty target articles come from the draft questions; fifty distractors are selected by SHA-256 of their paths from the other articles in `docs/info`, `docs/cookbook`, and `docs/hosting/testing` (README files excluded).

`queries.json` contains 50 Russian questions with **incomplete editorial seed judgments**. There is one grade-3 target per query; all other articles are unjudged. Metrics use zero gain for unjudged results, and `judged_fraction@10` makes this limitation visible. These seed scores are not an independent quality benchmark. Pool and judge candidates before drawing model comparisons.

BM25 uses k1=1.2, b=0.75, Unicode word tokens, casefold and ё→е, without stemming. YAML frontmatter is removed. Markdown/code words remain. Rankings contain at most 20 articles with positive scores; ties use the document ID. This is not a reproduction of VuePress search.

Saved runs require `schema_version: 1`, the three identity fields produced by `identity`, a method name, and a `rankings` object of query ID to ordered document IDs. All JSON inputs reject duplicate keys, including repeated query IDs in `rankings` and repeated document IDs in `relevance`. The evaluator rejects foreign identities, unknown IDs and duplicates anywhere in the ranking. Missing query results count as zero and remain in the denominator. Article IDs must be deduplicated after chunk retrieval, before creating the run.

`baseline-summary.json` records one completed local run. Its latency excludes Git reading/index building and represents sequential queries on a warm index; it is not comparable to remote API end-to-end time. API calls, embeddings, rerankers, generated answers and billed cost remain NOTRUN.
