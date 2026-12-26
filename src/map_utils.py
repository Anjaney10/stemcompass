"""Coordinate jitter, grid clustering, and tooltip helpers for MapLibre maps."""

from __future__ import annotations

import hashlib
import math
from typing import Any, Mapping, Sequence


def _clamp_lat(lat: float) -> float:
    return max(-89.9, min(89.9, lat))


def _wrap_lon(lon: float) -> float:
    while lon > 180.0:
        lon -= 360.0
    while lon < -180.0:
        lon += 360.0
    return lon


def deterministic_jitter(
    lat: float,
    lon: float,
    record_id: str,
    *,
    radius_deg: float = 0.08,
    rank: int = 0,
    group_size: int = 1,
) -> tuple[float, float]:
    """Return deterministic bounded jitter offset so stacked city pins remain clickable."""
    if group_size <= 1 or radius_deg <= 0.0:
        return (lat, lon)
    seed_bytes = hashlib.sha1(record_id.encode("utf-8")).digest()
    base_angle = (int.from_bytes(seed_bytes[:2], "big") / 65535.0) * (2.0 * math.pi)
    # Spread members evenly in a golden-angle spiral capped at radius_deg.
    angle = base_angle + rank * 2.399963229728653
    frac = math.sqrt((rank + 1) / group_size)
    dist = radius_deg * frac
    cos_lat = max(0.25, abs(math.cos(math.radians(lat))))
    new_lat = _clamp_lat(lat + dist * math.sin(angle))
    new_lon = _wrap_lon(lon + (dist / cos_lat) * math.cos(angle))
    return (round(new_lat, 5), round(new_lon, 5))


def build_hover_summary(record: Mapping[str, Any]) -> str:
    """Format a compact hover tooltip summary for one opportunity."""
    loc_parts = [str(record.get(k) or "").strip() for k in ("city", "country") if record.get(k)]
    location = ", ".join(loc_parts) or "Location TBD"
    deadline = str(record.get("deadline_date") or record.get("deadline_cycle") or "Check site")
    stipend = str(record.get("stipend") or record.get("funding_details") or "See official site")
    return (
        f"{record.get('institute') or 'Various'}\n"
        f"{location} · {record.get('type') or ''}\n"
        f"Deadline: {deadline}\n"
        f"Funding: {stipend[:80]}"
    )


def prepare_map_points(
    records: Sequence[Mapping[str, Any]],
    *,
    cluster: bool = False,
    cluster_grid_deg: float = 4.0,
    apply_jitter: bool = True,
    jitter_radius_deg: float = 0.08,
) -> list[dict[str, Any]]:
    """Build non-mutating map marker rows (either jittered pins or grid clusters)."""
    mappable = [
        r
        for r in records
        if r.get("is_mappable") and r.get("lat") is not None and r.get("lon") is not None
    ]
    if not mappable:
        return []

    if cluster:
        grid = max(0.5, float(cluster_grid_deg))
        buckets: dict[tuple[int, int], list[Mapping[str, Any]]] = {}
        for rec in mappable:
            lat, lon = float(rec["lat"]), float(rec["lon"])
            key = (int(math.floor(lat / grid)), int(math.floor(lon / grid)))
            buckets.setdefault(key, []).append(rec)

        clusters: list[dict[str, Any]] = []
        for _, members in sorted(buckets.items()):
            count = len(members)
            mean_lat = sum(float(m["lat"]) for m in members) / count
            mean_lon = sum(float(m["lon"]) for m in members) / count
            types = sorted({str(m.get("type") or "") for m in members if m.get("type")})
            countries = sorted({str(m.get("country") or "") for m in members if m.get("country")})
            sample_titles = [str(m.get("title") or "") for m in members[:4]]
            more = f"\n...and {count - 4} more" if count > 4 else ""
            if count == 1:
                first = members[0]
                label = str(first.get("title") or "")
                color_group = str(first.get("type") or "Other")
                hover = build_hover_summary(first)
                marker_id = str(first.get("id") or "")
            else:
                label = f"{count} opportunities ({', '.join(countries[:2]) or 'Region'})"
                color_group = types[0] if len(types) == 1 else "Multiple types"
                hover = "\n".join(f"• {t}" for t in sample_titles) + more
                marker_id = f"cluster-{int(round(mean_lat * 10))}-{int(round(mean_lon * 10))}-{count}"
            clusters.append(
                {
                    "id": marker_id,
                    "title": label,
                    "type": color_group,
                    "country": ", ".join(countries[:3]),
                    "plot_lat": round(mean_lat, 5),
                    "plot_lon": round(mean_lon, 5),
                    "count": count,
                    "marker_size": min(38, 10 + int(math.sqrt(count) * 5)),
                    "hover_summary": hover,
                }
            )
        return clusters

    # Non-clustered pin view: only jitter points sharing near-identical coordinates.
    coord_buckets: dict[tuple[int, int], list[Mapping[str, Any]]] = {}
    for rec in mappable:
        key = (int(round(float(rec["lat"]) * 1000)), int(round(float(rec["lon"]) * 1000)))
        coord_buckets.setdefault(key, []).append(rec)

    output: list[dict[str, Any]] = []
    for members in coord_buckets.values():
        ordered = sorted(members, key=lambda r: str(r.get("id") or ""))
        group_size = len(ordered)
        for rank, rec in enumerate(ordered):
            lat, lon = float(rec["lat"]), float(rec["lon"])
            if apply_jitter and group_size > 1:
                plot_lat, plot_lon = deterministic_jitter(
                    lat,
                    lon,
                    str(rec.get("id") or rec.get("title") or ""),
                    radius_deg=jitter_radius_deg,
                    rank=rank,
                    group_size=group_size,
                )
            else:
                plot_lat, plot_lon = lat, lon
            point = dict(rec)
            point["plot_lat"] = plot_lat
            point["plot_lon"] = plot_lon
            point["count"] = 1
            point["marker_size"] = 11
            point["hover_summary"] = build_hover_summary(rec)
            output.append(point)
    output.sort(key=lambda p: str(p.get("id") or ""))
    return output
