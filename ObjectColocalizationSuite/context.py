"""Portable, read-only guide."""
from . import __version__

_TOPICS = {
    "start": "Compare two aligned label maps. Give compare images a and b. Read objects for directional results, pairs for associations, curves for spatial summaries and whole for image statistics. Inspect skipped before interpreting missing values.",
    "practice": "Run python -m ObjectColocalizationSuite.agent_cli run demo --output practice in a terminal. Use a fresh folder. Inspect run.json for settings and results. Run python -m ObjectColocalizationSuite.agent_cli replay practice/run.json --output repeated with the same version and unchanged inputs.",
    "inputs": "Use python -m ObjectColocalizationSuite.agent_cli describe to inspect arguments. Use run ACTION --params @settings.json with a JSON object of named arguments. Use grayscale TIFF paths or numeric arrays in YX or ZYX order. Keep input files and receipts private. Preserve calibration and alignment.",
}


def topics():
    return list(_TOPICS)


def read(topic="start", format="text"):
    if format not in ("text", "json"):
        raise ValueError("Choose text or json")
    content = _TOPICS[topic]
    if format == "text":
        return content
    return {"ok": True, "topic": topic, "title": topic.title(),
            "version": __version__, "content": content}


def search(query):
    return [k for k, v in _TOPICS.items() if query.casefold() in (k + " " + v).casefold()]
