"""
mood_resolver.py
Uses Last.fm tags to choose a genre/mood palette for the LED strip.
"""
from __future__ import annotations

import copy
import json
import math
import os
from urllib import parse, request


LASTFM_API_URL = "https://ws.audioscrobbler.com/2.0/"

PALETTE_KEYS = (
    "low_inner",
    "low_outer",
    "mid_a",
    "mid_b",
    "high",
    "bed_a",
    "bed_b",
)

BASE_PALETTES: dict[str, dict[str, list[float]]] = {
    "dance_pop": {
        "low_inner": [1.00, 0.48, 0.05],
        "low_outer": [0.95, 0.08, 0.28],
        "mid_a": [0.05, 0.85, 0.95],
        "mid_b": [0.85, 0.10, 1.00],
        "high": [1.00, 0.92, 0.55],
        "bed_a": [0.02, 0.02, 0.05],
        "bed_b": [0.02, 0.08, 0.12],
    },
    "rock_metal": {
        "low_inner": [1.00, 0.12, 0.04],
        "low_outer": [0.42, 0.02, 0.11],
        "mid_a": [0.72, 0.08, 0.50],
        "mid_b": [1.00, 0.42, 0.05],
        "high": [1.00, 0.92, 0.82],
        "bed_a": [0.04, 0.01, 0.01],
        "bed_b": [0.10, 0.02, 0.08],
    },
    "hiphop_rnb": {
        "low_inner": [1.00, 0.62, 0.06],
        "low_outer": [0.55, 0.13, 0.75],
        "mid_a": [0.18, 0.06, 0.45],
        "mid_b": [0.95, 0.28, 0.75],
        "high": [1.00, 0.78, 0.34],
        "bed_a": [0.01, 0.01, 0.05],
        "bed_b": [0.06, 0.02, 0.12],
    },
    "acoustic_folk": {
        "low_inner": [1.00, 0.55, 0.22],
        "low_outer": [0.30, 0.70, 0.30],
        "mid_a": [0.12, 0.58, 0.32],
        "mid_b": [0.95, 0.74, 0.38],
        "high": [1.00, 0.92, 0.72],
        "bed_a": [0.02, 0.03, 0.01],
        "bed_b": [0.06, 0.07, 0.02],
    },
    "ambient_jazz_classical": {
        "low_inner": [0.22, 0.26, 0.85],
        "low_outer": [0.08, 0.10, 0.38],
        "mid_a": [0.24, 0.62, 0.90],
        "mid_b": [0.58, 0.38, 0.90],
        "high": [0.86, 0.92, 1.00],
        "bed_a": [0.01, 0.01, 0.05],
        "bed_b": [0.02, 0.05, 0.10],
    },
    "neutral": {
        "low_inner": [0.18, 0.75, 0.68],
        "low_outer": [0.05, 0.28, 0.55],
        "mid_a": [0.08, 0.78, 0.34],
        "mid_b": [0.04, 0.58, 0.90],
        "high": [0.78, 0.90, 1.00],
        "bed_a": [0.03, 0.02, 0.01],
        "bed_b": [0.01, 0.04, 0.05],
    },
}

GENRE_TERMS: dict[str, tuple[str, ...]] = {
    "dance_pop": (
        "dance",
        "pop",
        "dance pop",
        "electronic",
        "edm",
        "house",
        "techno",
        "trance",
        "disco",
        "synthpop",
    ),
    "rock_metal": (
        "rock",
        "metal",
        "punk",
        "hard rock",
        "heavy metal",
        "alternative rock",
        "grunge",
        "emo",
        "industrial",
    ),
    "hiphop_rnb": (
        "hip hop",
        "hip-hop",
        "rap",
        "rnb",
        "r&b",
        "soul",
        "trap",
        "urban",
    ),
    "acoustic_folk": (
        "acoustic",
        "folk",
        "country",
        "singer songwriter",
        "singer-songwriter",
        "indie folk",
        "bluegrass",
    ),
    "ambient_jazz_classical": (
        "ambient",
        "jazz",
        "classical",
        "piano",
        "instrumental",
        "chillout",
        "downtempo",
        "new age",
    ),
}

HIGH_VALENCE = ("happy", "fun", "summer", "party", "uplifting", "euphoric", "dance")
LOW_VALENCE = ("sad", "dark", "melancholy", "melancholic", "angry", "depressive", "doom", "emo")
HIGH_ENERGY = ("edm", "dance", "metal", "punk", "rock", "techno", "drum and bass")
LOW_ENERGY = ("ambient", "acoustic", "folk", "classical", "chill", "sleep", "piano")


class LastFmMoodResolver:
    def __init__(self, api_key: str | None = None, timeout_s: float = 2.0) -> None:
        self.api_key = api_key or os.getenv("LASTFM_API_KEY", "").strip()
        self.timeout_s = max(0.3, timeout_s)
        self._cache: dict[str, dict] = {}

    def get_mood(self, track_id: str | None, track_name: str | None, artist_name: str | None) -> dict:
        cache_key = track_id or f"{artist_name or ''}:{track_name or ''}"
        if cache_key in self._cache:
            return copy.deepcopy(self._cache[cache_key])

        if not self.api_key or not track_name or not artist_name:
            mood = fallback_mood()
            self._cache[cache_key] = mood
            return copy.deepcopy(mood)

        artist = _primary_artist(artist_name)
        try:
            tags = self._fetch_top_tags("track.getTopTags", artist=artist, track=track_name)
            source = "lastfm_track"
            if not tags:
                tags = self._fetch_top_tags("artist.getTopTags", artist=artist)
                source = "lastfm_artist"
        except Exception as exc:
            print(f"[Mood] Last.fm lookup failed for {artist} - {track_name}: {exc}")
            tags = []
            source = "fallback"

        mood = mood_from_tags(tags, source=source if tags else "fallback")
        self._cache[cache_key] = mood

        tag_list = ", ".join(mood["tags"][:5]) or "none"
        print(
            "[Mood] "
            f"{mood['source']} -> {mood['genre_family']} "
            f"(valence={mood['valence']:.2f}, energy={mood['tag_energy']:.2f}, tags={tag_list})"
        )
        return copy.deepcopy(mood)

    def _fetch_top_tags(self, method: str, artist: str, track: str | None = None) -> list[tuple[str, float]]:
        params = {
            "method": method,
            "api_key": self.api_key,
            "artist": artist,
            "format": "json",
            "autocorrect": "1",
        }
        if track is not None:
            params["track"] = track

        url = f"{LASTFM_API_URL}?{parse.urlencode(params)}"
        req = request.Request(url, headers={"User-Agent": "AudioViz/1.0"})
        with request.urlopen(req, timeout=self.timeout_s) as response:
            payload = json.loads(response.read().decode("utf-8"))

        if payload.get("error"):
            return []
        return _extract_weighted_tags(payload)


def fallback_mood() -> dict:
    return _build_mood("fallback", "neutral", 0.5, 0.5, [])


def mood_from_tags(tags: list[tuple[str, float]], source: str) -> dict:
    clean_tags = [(_normalize_tag(name), float(weight)) for name, weight in tags if name]
    if not clean_tags:
        return fallback_mood()

    family_scores = {family: 0.0 for family in GENRE_TERMS}
    for tag, weight in clean_tags:
        for family, terms in GENRE_TERMS.items():
            if _matches_any(tag, terms):
                family_scores[family] += weight

    genre_family = max(family_scores, key=family_scores.get)
    if family_scores[genre_family] <= 0.0:
        genre_family = "neutral"

    valence = _axis_score(clean_tags, HIGH_VALENCE, LOW_VALENCE)
    tag_energy = _axis_score(clean_tags, HIGH_ENERGY, LOW_ENERGY)
    if genre_family == "neutral" and valence == 0.5 and tag_energy == 0.5:
        return fallback_mood()

    tags_only = [name for name, _weight in clean_tags[:8]]
    return _build_mood(source, genre_family, valence, tag_energy, tags_only)


def _build_mood(source: str, genre_family: str, valence: float, tag_energy: float, tags: list[str]) -> dict:
    palette = _adjust_palette(BASE_PALETTES.get(genre_family, BASE_PALETTES["neutral"]), valence, tag_energy)
    return {
        "source": source,
        "genre_family": genre_family,
        "valence": round(float(_clamp(valence)), 3),
        "tag_energy": round(float(_clamp(tag_energy)), 3),
        "tags": tags,
        "palette": palette,
    }


def _extract_weighted_tags(payload: dict) -> list[tuple[str, float]]:
    raw_tags = payload.get("toptags", {}).get("tag", [])
    if isinstance(raw_tags, dict):
        raw_tags = [raw_tags]

    weighted: list[tuple[str, float]] = []
    for index, tag in enumerate(raw_tags[:12]):
        name = str(tag.get("name", "")).strip()
        if not name:
            continue
        try:
            count = float(tag.get("count", 0) or 0)
        except (TypeError, ValueError):
            count = 0.0
        rank_weight = max(0.20, 1.0 - index * 0.07)
        count_weight = 1.0 + min(1.0, math.log1p(max(count, 0.0)) / 7.0)
        weighted.append((name, rank_weight * count_weight))
    return weighted


def _axis_score(tags: list[tuple[str, float]], positive_terms: tuple[str, ...], negative_terms: tuple[str, ...]) -> float:
    positive = sum(weight for tag, weight in tags if _matches_any(tag, positive_terms))
    negative = sum(weight for tag, weight in tags if _matches_any(tag, negative_terms))
    total = positive + negative
    if total <= 0.0:
        return 0.5
    return _clamp(0.5 + 0.38 * ((positive - negative) / total))


def _adjust_palette(palette: dict[str, list[float]], valence: float, tag_energy: float) -> dict[str, list[float]]:
    adjusted: dict[str, list[float]] = {}
    cool_bias = [0.08, 0.10, 0.60]
    warm_bias = [1.00, 0.50, 0.08]
    white = [1.00, 1.00, 1.00]

    for key in PALETTE_KEYS:
        color = list(palette[key])
        if valence >= 0.62:
            color = _mix(color, warm_bias, min(0.10, (valence - 0.62) * 0.35))
        elif valence <= 0.38:
            color = _mix(color, cool_bias, min(0.12, (0.38 - valence) * 0.40))

        if tag_energy <= 0.35:
            color = _mix(color, white, min(0.10, (0.35 - tag_energy) * 0.35))
        elif tag_energy >= 0.65:
            color = [_clamp(channel * (1.0 + min(0.12, (tag_energy - 0.65) * 0.25))) for channel in color]

        adjusted[key] = [round(_clamp(channel), 3) for channel in color]
    return adjusted


def _matches_any(tag: str, terms: tuple[str, ...]) -> bool:
    normalized = _normalize_tag(tag)
    return any(_normalize_tag(term) in normalized for term in terms)


def _normalize_tag(tag: str) -> str:
    return " ".join(tag.lower().replace("-", " ").replace("_", " ").split())


def _primary_artist(artist_name: str) -> str:
    return artist_name.split(",")[0].strip()


def _mix(a: list[float], b: list[float], amount: float) -> list[float]:
    amount = _clamp(amount)
    return [(1.0 - amount) * a_channel + amount * b_channel for a_channel, b_channel in zip(a, b)]


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))
