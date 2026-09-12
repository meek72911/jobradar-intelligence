def render_diff(source_bullets: list[str], tailored_bullets: list[str]) -> dict:
    """Naive diff for review UI: kept / added / removed by exact match."""
    s, t = set(source_bullets), set(tailored_bullets)
    return {"kept": sorted(s & t), "added": sorted(t - s), "removed": sorted(s - t)}
