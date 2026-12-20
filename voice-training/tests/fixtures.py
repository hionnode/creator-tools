"""One valid form per bank-backed test, and helpers to build a judge envelope."""

W1 = {"passage": ("In order to be able to improve the overall performance of our API, the team made the decision to introduce "
                  "a caching layer that sits in front of the database. Basically, what this does is that it stores the results "
                  "of queries that are frequently run, so that they don't have to be run again and again every single time a "
                  "request comes in. The cache uses a hash map, which gives us an O(n) lookup for each key. After we rolled it "
                  "out, the p95 latency went down from 200 s to about 20 ms, which is a really significant improvement. However, "
                  "its important to note that cached data can become stale. The logs shows that roughly 2% of reads returned "
                  "data older than the configured TTL of 60 seconds, due to the fact that invalidation was not being triggered "
                  "on writes to certain tables."),
      "errors": [{"kind": "grammar", "wrong": "its important", "right": "it's important", "why": "its/it's"},
                 {"kind": "grammar", "wrong": "The logs shows", "right": "The logs show", "why": "agreement"},
                 {"kind": "technical", "wrong": "an O(n) lookup", "right": "an O(1) lookup", "why": "hash map"},
                 {"kind": "technical", "wrong": "from 200 s to", "right": "from 200 ms to", "why": "units"}],
      "facts": ["cache in front of the database", "stores frequent query results", "p95 dropped to about 20 ms",
                "about 2% of reads were stale", "TTL is 60 seconds", "invalidation missed writes to some tables"]}
W2 = {"concept": "backpressure", "reader": "a new product manager",
      "key_points": ["a producer can send faster than a consumer handles", "without it queues grow and systems fall over",
                     "backpressure lets the consumer slow the producer", "the cost is waiting or dropping work"],
      "terms": ["producer", "consumer", "queue"]}
W3 = {"title": "The deploy that took an hour",
      "paragraphs": [" ".join(["Our deploys used to take eight minutes from merge to production, and nobody thought about them."] * 3),
                     " ".join(["Then, over one sprint, the same deploy started taking almost an hour on every merge."] * 3),
                     " ".join(["We traced the slowdown to the Docker build, which had stopped using its layer cache."] * 3),
                     " ".join(["That cache broke because a new step copied the whole repo before installing dependencies."] * 3),
                     " ".join(["Moving the dependency install above that copy brought the build back to eight minutes."] * 3),
                     " ".join(["The lesson: order Dockerfile steps from least to most frequently changing, always."] * 3)],
      "tldr_points": ["deploys slowed from 8 min to an hour", "a copy step broke the layer cache", "reordering fixed it"]}
W4 = {"scenario": ("You need a store for user sessions before the launch in three weeks. Redis is fast and the team knows it, "
                   "but it needs a new cluster and on-call. Postgres is already run by the platform team and is slower for "
                   "this pattern but good enough at your expected load of 2,000 requests per second. Your lead asks which "
                   "one to use by end of day."),
      "options": [{"name": "Redis", "summary": "fast, familiar, new cluster to run"},
                  {"name": "Postgres", "summary": "already operated, slower, fine at current load"}],
      "considerations": ["launch deadline", "operational load", "performance headroom", "migration later"]}
W5 = {"topic": "why our deploys got slower", "fact": "a single Dockerfile line order change cut deploys from 60 to 8 minutes"}
S2 = {"paragraph": ("An idempotent endpoint returns the same result no matter how many times a client retries the request. "
                    "In a distributed system running on Kubernetes, retries are common, because pods restart and networks "
                    "drop packets without warning. Asynchronous consumers make this harder: a message might be delivered "
                    "twice, and the consumer has to recognise the duplicate. The usual fix is an idempotency key, stored "
                    "with the result, so a repeated request is answered from storage instead of being processed a second time by the service.")}
S3 = {"sentence": "I didn't say the build failed yesterday", "targets": [0, 4, 6]}
S4 = {"prompt": "Tabs or spaces, and what does your answer say about how you work?"}
S5 = {"title": "Cache-aside",
      "nodes": [{"id": "app", "label": "App", "sub": "GET /profile/42", "x": 12, "y": 40},
                {"id": "cache", "label": "Cache", "sub": "fast · small", "x": 50, "y": 18},
                {"id": "db", "label": "Database", "sub": "slow · complete", "x": 85, "y": 70}],
      "edges": [{"from": "app", "to": "cache", "label": "1 · look here first"},
                {"from": "app", "to": "db", "label": "2 · miss: ask the DB"}],
      "key_points": ["check the cache first", "on a miss read the database", "write the result into the cache",
                     "the cache is small and forgets", "stale data when the DB changes"]}
S6 = {"prompt": "One thing every developer should know about DNS"}
S7 = {"scenario": "Your manager asks in stand-up: why did the release slip to Thursday?"}

FORMS = {"W1": W1, "W2": W2, "W3": W3, "W4": W4, "W5": W5, "S2": S2, "S3": S3, "S4": S4, "S5": S5, "S6": S6, "S7": S7}


def envelope(dims: list[str], quotes: dict[str, tuple[str, str]], focus: list[str], levels: dict | None = None) -> dict:
    """A valid judge envelope. `quotes[dim] = (test, quote)`."""
    levels = levels or {}
    D = {}
    for d in dims:
        t, q = quotes[d]
        D[d] = {"level": levels.get(d, 3), "value": "measured thing", "band": "what good looks like",
                "evidence": [{"test": t, "quote": q, "note": "why it matters here"}]}
    days = [{"focus": focus[i % 2] if i % 7 != 6 else "light", "title": f"Day {i + 1}",
             "steps": [{"text": "Do one small exercise on your own draft.", "minutes": 5}]} for i in range(14)]
    return {"headline": "Solid overall; two habits to work on.", "dimensions": D, "focus": focus,
            "roadmap": {"why": "They scored lowest and cost readers most.", "not_the_goal": "Shorter at any cost.",
                        "next": [], "days": days}}
