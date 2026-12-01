---
name: search-quality-evaluation
description: Run and extend the people benchmark. Use before claiming accuracy.
---
Run `python -m benchmarks.people_benchmark`; exit 1 on any wrong person, fabricated item, unevidenced email or missing recall. Add a fixture and a hand-written golden entry for each new edge case, then mutation-check that the benchmark fails when the guard is removed. Add real manually reviewed pages before quoting real-world accuracy.
