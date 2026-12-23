"""Learn directional transitions from completed research runs, without opening a ROM."""
from collections import defaultdict, deque
import json
import sqlite3
from pathlib import Path

from pilot import DIRECTIONS


def build(steps, callback):
    edges = {}
    ambiguous = set()
    for step in steps:
        start, end = step["start"], step["end"]
        if (step["key"] not in DIRECTIONS or not start[0] or not end[0]
                or start[1:] != [False, False, callback] or end[1:] != start[1:]
                or not 1 <= step["frames"] <= 120 or not 0.1 <= step["delay"] <= 10):
            continue
        a, b = tuple(start[0]), tuple(end[0])
        key = a, step["key"], step["frames"], step["delay"]
        if key in edges and tuple(edges[key]["end"][0]) != b:
            ambiguous.add(key)
        edges[key] = step
    graph = defaultdict(dict)
    for key, step in edges.items():
        a, b = key[0], tuple(step["end"][0])
        if a != b and key not in ambiguous:
            graph[a][b] = step
    return graph


def history(folder):
    samples = json.loads((folder / "bpej-screens.json").read_text())
    callback = samples["field"][-1][0]
    db = sqlite3.connect((folder / "journal.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = db.execute("""SELECT value FROM events WHERE kind='step'
            AND json_extract(value,'$.boot') IN (SELECT boot FROM attempts)
            ORDER BY rowid""")
        return build((json.loads(r[0]) for r in rows), callback)
    finally:
        db.close()


def paths(graph, start):
    queue = deque([(start, [])])
    visited = {start}
    while queue:
        node, path = queue.popleft()
        yield node, path
        for dest, step in graph.get(node, {}).items():
            if dest not in visited:
                visited.add(dest)
                queue.append((dest, path + [step]))


def plan(graph, start, goal):
    return next((path for node, path in paths(graph, start) if node == goal), None)


if __name__ == "__main__":
    graph = history(Path(__file__).resolve().parent / "session")
    print("移動区間", sum(map(len, graph.values())))
    print("マップ間", sum(a[0] != b[0] for a in graph for b in graph[a]))
    print("最も多くの入力をまとめられる経路", max(
        (len(path), start, end) for start in graph for end, path in paths(graph, start)))
