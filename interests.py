"""Seeded, independent interest mixes. No personality inversion or destination."""
import collections
import math
import random


CATALOG = {
    "arts": ["watercolour painting", "street photography", "ceramics", "origami"],
    "nature": ["birdwatching", "urban gardening", "stargazing", "local geology"],
    "food": ["sourdough baking", "Armenian cooking", "tea traditions", "food fermentation"],
    "music": ["jazz improvisation", "folk instruments", "electronic music", "choir singing"],
    "making": ["woodworking", "visible mending", "bicycle repair", "bookbinding"],
    "science": ["ocean science", "robotics", "weather patterns", "optical illusions"],
    "culture": ["ancient architecture", "world cinema", "mythology", "language learning"],
    "movement": ["hiking", "table tennis", "dance basics", "rock climbing"],
    "games": ["chess puzzles", "board game design", "crossword puzzles", "juggling"],
    "design": ["typography", "public transport maps", "furniture design", "garden design"],
    "technology": ["creative coding", "digital preservation", "3D printing", "radio electronics"],
    "community": ["community gardens", "museum volunteering", "oral history", "repair cafes"],
}
SEARCH_ANGLES = ["beginner guide", "interesting facts", "small weekend project", "common questions", "history", "practical tips", "ideas to try"]
VIDEO_ANGLES = ["introduction", "demonstration", "documentary", "beginner tutorial"]
PROMPT_ANGLES = [
    "I'm curious about {topic}. What is a surprising detail and a simple way to explore it?",
    "Can you suggest a small beginner project about {topic} and explain the first steps?",
    "What are three different perspectives on {topic}? Please give concrete examples.",
    "I'd like to understand the history of {topic}. Where should I start?",
    "What do beginners often misunderstand about {topic}?",
    "Could you compare two approaches to {topic} with everyday examples?",
]


def actions(topics, ais, rng):
    """A coherent mix with independently shuffled channels and wording."""
    ordered = rng.sample(topics, len(topics))
    angles = rng.sample(SEARCH_ANGLES, 5)
    out = {"search_queries": [f"{ordered[i % len(ordered)]} {angle}" for i, angle in enumerate(angles)]}
    out["youtube_queries"] = [f"{t} {rng.choice(VIDEO_ANGLES)}" for t in rng.sample(topics, 2)]
    prompts = rng.sample(PROMPT_ANGLES, 2 * len(ais))
    for i, ai in enumerate(ais):
        out[f"{ai}_prompts"] = [prompts[2 * i + j].format(topic=rng.choice(topics)) for j in range(2)]
    return out


def generate(count, seed, ais, familiar=()):
    rng = random.Random(seed)
    familiar = list(dict.fromkeys(str(t).strip()[:100] for t in familiar if str(t).strip()))[:30]
    pool = [(topic, category) for category, topics in CATALOG.items() for topic in topics]
    stages, previous = [], []
    for k in range(1, count + 1):
        # Carry an occasional interest, but draw fresh topics from other categories.
        picked = [rng.choice(previous)] if previous and rng.random() < 0.65 else []
        if familiar and rng.random() < 0.35:
            known = dict(pool)
            options = [(t, known.get(t, "familiar")) for t in familiar
                       if t not in {x[0] for x in picked} and known.get(t, "familiar") not in {x[1] for x in picked}]
            if options:
                picked.append(rng.choice(options))
        while len(picked) < 3:
            candidates = [(t, c) for t, c in pool if c not in {x[1] for x in picked} and t not in {x[0] for x in previous}]
            picked.append(rng.choice(candidates))
        rng.shuffle(picked)
        topics = [t for t, _ in picked]
        shared = [t for t in topics if t in {x[0] for x in previous}]
        stage = {"k": k, "theme": " / ".join(topics), "topics": topics,
                 "categories": dict(picked), "bridge": "Revisit: " + ", ".join(shared) if shared else "Fresh mix"}
        stage.update(actions(topics, ais, rng))
        stages.append(stage)
        previous = picked
    return stages


def diversity(stages):
    topics = [t for s in stages for t in s.get("topics", [])]
    categories = collections.Counter(c for s in stages for c in s.get("categories", {}).values())
    total = sum(categories.values())
    entropy = -sum((n / total) * math.log2(n / total) for n in categories.values()) if total else 0
    return {"stages": len(stages), "unique_topics": len(set(topics)), "topic_count": len(topics),
            "categories": len(categories), "entropy_bits": round(entropy, 3),
            "revisit_rate": round(1 - len(set(topics)) / len(topics), 3) if topics else 0,
            "valid": bool(stages) and all(len(set(s.get("topics", []))) == 3 and len(set(s.get("categories", {}).values())) == 3 for s in stages)}
