"""Build backend/data/osm/admin_areas.json.gz: administrative borders for the map.

Input: the administrative boundaries cut from Geofabrik's India extract by the "OSM offices"
GitHub Action:

    osmium tags-filter india.osm.pbf r/boundary=administrative -o boundaries.osm.pbf
    osmium export boundaries.osm.pbf --geometry-types=polygon --add-unique-id=type_id \
        -f geojsonseq -o boundaries.geojsonseq
    python scripts/build_admin_areas.py boundaries.geojsonseq [--subdistrict-states all] [--city-states Gujarat]

Levels (OpenStreetMap India conventions, https://wiki.openstreetmap.org/wiki/India/Boundaries):
    admin_level 4  state / union territory   - all of India
    admin_level 5  district                  - all of India
    admin_level 6  sub-district (taluka, tehsil, mandal)  - --subdistrict-states (default: all of India)
    admin_level 8  city / municipal limit    - --city-states (default: Gujarat)
    admin_level 9  ward                      - --city-states
Only areas inside India are kept: states by their ISO 3166-2 code (IN-xx) or by lying inside
India's national boundary; everything else must lie inside one of those states. (The extract also
holds border regions of neighbouring countries.)
Also adds the municipal corporation limits in backend/data/city_outlines.geojson (DataMeet, CC BY
4.0) for cities OpenStreetMap doesn't have a level-8 border for.

Borders are simplified per level (states more, wards less) so the map stays fast; the server
stores them in PostGIS (`import_admin_areas`). Only real, published borders: nothing is drawn
where OpenStreetMap has none. Data © OpenStreetMap contributors, ODbL.
Needs shapely (pip install shapely); runs in the GitHub Action, not on the server.
"""
import argparse
import datetime as dt
import gzip
import json
import sys
import zlib
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
LEVELS = {4: "state", 5: "district", 6: "subdistrict", 8: "municipality", 9: "ward"}
CITY_ONLY = {"municipality", "ward"}
SIMPLIFY = {"state": 0.004, "district": 0.0015, "subdistrict": 0.0012, "municipality": 0.0003, "ward": 0.0002}
PARENT_LEVELS = {"district": ["state"], "subdistrict": ["district", "state"],
                 "municipality": ["subdistrict", "district", "state"], "ward": ["municipality", "subdistrict", "district", "state"]}


def _osm_ref(fid):
    """osmium --add-unique-id=type_id: 'r123' / 'w45' / 'a<2*id+1>' for areas from relations."""
    fid = str(fid or "")
    if fid[:1] == "a" and fid[1:].isdigit():
        n = int(fid[1:])
        return ("relation", n // 2) if n % 2 else ("way", n // 2)
    if fid[:1] in "rw" and fid[1:].isdigit():
        return ({"r": "relation", "w": "way"}[fid[0]], int(fid[1:]))
    return None


def read(path):
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            f = json.loads(line)
            tags = f.get("properties") or {}
            if tags.get("boundary") != "administrative":
                continue
            try:
                admin_level = int(tags.get("admin_level", ""))
            except ValueError:
                continue
            level = "country" if admin_level == 2 and (tags.get("ISO3166-1") == "IN" or tags.get("name:en") == "India") \
                else LEVELS.get(admin_level)
            name = (tags.get("name:en") or tags.get("name") or "").strip()
            ref = _osm_ref(f.get("id"))
            if not level or not name or not ref or not f.get("geometry"):
                continue
            try:
                geom = shape(f["geometry"]).buffer(0)
            except Exception:  # broken ring in the source data
                continue
            if geom.is_empty or geom.geom_type not in ("Polygon", "MultiPolygon"):
                continue
            w, s, e, n = geom.bounds
            if not (6 <= s and n <= 37.6 and 68 <= w and e <= 97.5):  # outside India (neighbour countries)
                continue
            yield {"level": level, "name": name[:150], "name_local": (tags.get("name") or "")[:150],
                   "osm_type": ref[0], "osm_id": ref[1], "lgd": next((tags[k] for k in ("ref:LGD", "ref:LGD:state", "ref:LGD:district", "ref:LGD:subdistrict",
                                                     "ref:LGD:local_body", "ref:LGD:ward") if tags.get(k)), "")[:20],
                   "wikidata": (tags.get("wikidata") or "")[:20], "iso": tags.get("ISO3166-2") or "", "geom": geom}


def _zone(states, wanted):
    """Union of the named states (or all of them for 'all'), for 'is this taluka in scope?'."""
    picked = [s["geom"] for s in states if "all" in wanted or s["name"].lower() in wanted]
    return unary_union(picked).buffer(0.005) if picked else None


def build(seq, subdistrict_states, city_states, outlines_path, version):
    areas = list(read(seq))
    india = next((a["geom"] for a in areas if a["level"] == "country"), None)
    states = [a for a in areas if a["level"] == "state"
              and (a["iso"].startswith("IN-") or (india is not None and india.contains(a["geom"].representative_point())))]
    in_india = _zone(states, {"all"})
    sub_zone, city_zone = _zone(states, subdistrict_states), _zone(states, city_states)
    keep = list(states)
    for a in areas:
        if a["level"] in ("country", "state"):
            continue
        pt = a["geom"].representative_point()
        zone = sub_zone if a["level"] == "subdistrict" else city_zone if a["level"] in CITY_ONLY else in_india
        if zone is not None and zone.contains(pt):
            keep.append(a)
    # DataMeet municipal limits for cities OpenStreetMap has no level-8 border for.
    have = {(a["name"].lower()) for a in keep if a["level"] == "municipality"}
    if outlines_path.exists():
        for f in json.loads(outlines_path.read_text(encoding="utf-8"))["features"]:
            p = f["properties"]
            if any(n.lower() in have for n in p["names"]):
                continue
            keep.append({"level": "municipality", "name": p["names"][0], "name_local": "", "osm_type": "datameet",
                         "osm_id": zlib.crc32(p["names"][0].encode()), "lgd": "", "wikidata": "",
                         "geom": shape(f["geometry"]).buffer(0), "source": p["source"], "license": "CC BY 4.0",
                         "verification": "municipal"})
    # Parents: the smallest enclosing area of each higher level (by a point inside the area).
    by_level = {}
    for a in keep:
        by_level.setdefault(a["level"], []).append(a)
    for a in keep:
        pt = a["geom"].representative_point()
        a["parents"] = {}
        for lvl in PARENT_LEVELS.get(a["level"], []):
            for cand in by_level.get(lvl, []):
                if cand is not a and cand["geom"].contains(pt):
                    a["parents"][lvl] = f"{cand['osm_type']}:{cand['osm_id']}"
                    break
    out = []
    for a in keep:
        g = a["geom"]
        simple = g.simplify(SIMPLIFY[a["level"]], preserve_topology=True)
        if simple.is_empty:
            continue
        w, s, e, n = g.bounds
        out.append({"key": f"{a['osm_type']}:{a['osm_id']}", "level": a["level"], "name": a["name"],
                    "name_local": a["name_local"] if a["name_local"] != a["name"] else "", "lgd": a["lgd"],
                    "wikidata": a["wikidata"], "parents": a["parents"],
                    "bbox": [round(w, 5), round(s, 5), round(e, 5), round(n, 5)],
                    "source": a.get("source", "OpenStreetMap contributors"), "license": a.get("license", "ODbL 1.0"),
                    "verification": a.get("verification", "community"), "version": version,
                    # A ready-made JSON string, not nested lists: the server loads thousands of talukas
                    # and parsing every coordinate into Python floats would need ~10x the memory.
                    "geometry_json": json.dumps(json.loads(json.dumps(mapping(simple)), parse_float=lambda x: round(float(x), 5)),
                                                separators=(",", ":"))})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("geojsonseq")
    ap.add_argument("--subdistrict-states", default="all", help="comma-separated states with talukas / tehsils, or 'all'")
    ap.add_argument("--city-states", default="Gujarat", help="comma-separated states with city limits and wards, or 'all'")
    ap.add_argument("--detail-states", default=None, help=argparse.SUPPRESS)  # old name of --city-states
    ap.add_argument("--version", default=dt.date.today().isoformat(), help="dataset version (extract date)")
    ap.add_argument("--out", default=str(ROOT / "backend" / "data" / "osm" / "admin_areas.json.gz"))
    args = ap.parse_args(argv)
    names = lambda raw: {s.strip().lower() for s in raw.split(",") if s.strip()}  # noqa: E731
    sub, city = names(args.subdistrict_states), names(args.detail_states or args.city_states)
    rows = build(args.geojsonseq, sub, city, ROOT / "backend" / "data" / "city_outlines.geojson", args.version)
    counts = {}
    for r in rows:
        counts[r["level"]] = counts.get(r["level"], 0) + 1
    payload = {"version": args.version, "subdistrict_states": sorted(sub), "city_states": sorted(city), "counts": counts, "areas": rows}
    with gzip.open(args.out, "wt", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"))
    print(f"{counts} -> {args.out} ({Path(args.out).stat().st_size // 1024} KB)")
    if not counts.get("state"):
        sys.exit("No state borders found: is this the India boundaries extract?")


if __name__ == "__main__":
    main()
