"""Official borders from the Survey of India's Administrative Boundary Data Base (ABDB).

The Survey of India publishes these for free download:
    https://surveyofindia.gov.in/pages/administrative-boundary-data-base-abdb-
    - State/District/Sub District Boundary Data-Base of India (one RAR, all of India)
    - Village Boundary Data-Base of India (one file per state; not yet published for every state)
Scale 1:50,000, harmonised with the Office of the Registrar General of India, with LGD codes.
Data © Survey of India; credit it wherever the borders are shown (Geospatial Guidelines 2021).

    python scripts/build_soi_areas.py /tmp/soi --out backend/data/soi/admin_areas.json.gz \
        --villages /tmp/villages.geojsonseq

Writes:
  * --out: states, districts and sub-districts in the format of scripts/build_admin_areas.py, for
    `manage.py import_admin_areas` (PostGIS). These replace the OpenStreetMap borders of the same levels.
  * --villages: every village (and urban unit) as line-delimited GeoJSON for tippecanoe, which
    turns it into map tiles. Villages are far too many for the free database, so they are drawn
    from tiles instead (see core/village_tiles.py).
Needs GDAL's ogr2ogr (reprojects the Lambert / Mercator files to WGS 84) and shapely.
"""
import argparse
import collections
import datetime as dt
import gzip
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

SIMPLIFY = {"state": 0.002, "district": 0.001, "subdistrict": 0.0005}
SOURCE = "Survey of India (Administrative Boundary Data Base)"
LICENSE = "© Survey of India"
PAN_INDIA = {"state_boundary": "state", "district_boundary": "district", "subdistrict_boundary": "subdistrict"}
SMALL_WORDS = {"and", "of", "the"}


def nice(name):
    """'AHILYANAGAR' -> 'Ahilyanagar', 'DADRA & NAGAR HAVELI' -> 'Dadra & Nagar Haveli'; mixed case stays."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name or name.lower() in {"null", "none", "na", "n/a", "-"}:
        return ""
    if name != name.upper():
        return name
    words = []
    for i, w in enumerate(name.split(" ")):
        if re.fullmatch(r"\(?[A-Z]{1,3}\)?\.?", w) and "(" in w:   # (CT), (M), (OG) stay as they are
            words.append(w)
        elif i and w.lower() in SMALL_WORDS:
            words.append(w.lower())
        else:
            words.append("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")))
    return " ".join(words)


def code(value):
    s = str(value or "").strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s.lstrip("0") if s.isdigit() else ""


def to_geojsonseq(shp, tmp):
    """Reproject to WGS 84, drop Z, fix broken rings: GDAL does this best."""
    out = Path(tmp) / (re.sub(r"\W+", "_", shp.stem) + ".geojsonseq")
    subprocess.run(["ogr2ogr", "-f", "GeoJSONSeq", "-t_srs", "EPSG:4326", "-dim", "XY", "-makevalid",
                    "-lco", "COORDINATE_PRECISION=6", "-lco", "RS=NO", str(out), str(shp)], check=True)
    return out


def features(path):
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip().lstrip("\x1e")
            if line:
                f = json.loads(line)
                if f.get("geometry"):
                    yield {k.lower(): v for k, v in (f.get("properties") or {}).items()}, f["geometry"]


def polygons(geom):
    try:
        g = shape(geom)
        if not g.is_valid:
            g = g.buffer(0)
    except Exception:
        return None
    if g.geom_type == "GeometryCollection":
        g = unary_union([p for p in g.geoms if p.geom_type in ("Polygon", "MultiPolygon")])
    return g if not g.is_empty and g.geom_type in ("Polygon", "MultiPolygon") else None


def build_admin(pan, tmp, version):
    groups = collections.defaultdict(lambda: {"parts": []})
    state_lgd = {}
    for level in ("subdistrict", "district", "state"):   # districts first teach the states their LGD codes
        for props, geom in features(to_geojsonseq(pan[level], tmp)):
            state = nice(props.get("state_ut") or props.get("state"))
            if not state or state.upper().startswith("DISPUTED") or (props.get("country") or "INDIA").upper() != "INDIA":
                continue
            s_lgd = code(props.get("state_lgd"))
            if s_lgd:
                state_lgd.setdefault(state, s_lgd)
            if level == "state":
                name, lgd = state, state_lgd.get(state, "")
                key, parents = f"soi:state:{lgd or name.lower()}", {}
            elif level == "district":
                name, lgd = nice(props.get("romanised") or props.get("district")), code(props.get("dist_lgd"))
                key, parents = f"soi:district:{lgd or (state + '/' + name).lower()}", {"state": state}
            else:
                name, lgd = nice(props.get("sub_dist")), code(props.get("subdis_lgd"))
                district = nice(props.get("district"))
                d_lgd = code(props.get("dist_lgd"))
                key = f"soi:subdistrict:{lgd or (state + '/' + district + '/' + name).lower()}"
                parents = {"state": state, "district": f"soi:district:{d_lgd or (state + '/' + district).lower()}"}
            g = polygons(geom)
            if not name or g is None:
                continue
            grp = groups[key]
            grp.update(level=level, name=name, lgd=lgd, parents=parents,
                       kind=nice(props.get("subdis_typ")) if level == "subdistrict" else "")
            grp["parts"].append(g)
    rows, counts = [], collections.Counter()
    for key, grp in groups.items():
        level = grp["level"]
        geom = unary_union(grp["parts"]).simplify(SIMPLIFY[level], preserve_topology=True)
        if geom.is_empty:
            continue
        parents = dict(grp["parents"])
        if parents.get("state"):
            st = parents["state"]
            parents["state"] = f"soi:state:{state_lgd.get(st) or st.lower()}"
        rows.append({"key": key, "level": level, "name": grp["name"], "lgd": grp["lgd"],
                     "bbox": [round(v, 5) for v in geom.bounds], "parents": parents,
                     "geometry_json": json.dumps(mapping(geom), separators=(",", ":")),
                     "source": SOURCE + (f" · {grp['kind']}" if grp["kind"] else ""), "license": LICENSE,
                     "verification": "official", "version": version})
        counts[level] += 1
    return rows, dict(counts)


def build_villages(shapefiles, tmp, out):
    stats = collections.Counter()
    per_state = collections.Counter()
    urban_named = []
    seen_ids = set()
    next_id = 900_000_000
    with open(out, "w", encoding="utf-8") as fh:
        for shp in shapefiles:
            src = to_geojsonseq(shp, tmp)
            for props, geom in features(src):
                state = nice(props.get("state_ut") or props.get("state")) or nice(shp.stem.replace("_", " "))
                name = nice(props.get("vill_name"))
                cat = str(props.get("vill_cat") or "").strip().lower().replace("_", " ")
                cat = "urban" if cat.startswith("fully") or cat == "urban" else "partly urban" if cat.startswith("part") else "rural" if cat else ""
                lgd = code(props.get("vill_lgd"))
                fid = int(lgd) if lgd and int(lgd) not in seen_ids and int(lgd) < 900_000_000 else None
                if fid is None:
                    fid, next_id = next_id, next_id + 1
                seen_ids.add(fid)
                p = {"id": fid, "n": name, "c": cat, "sd": nice(props.get("sub_dist")), "d": nice(props.get("district")),
                     "s": state, "lgd": lgd}
                fh.write(json.dumps({"type": "Feature", "id": fid, "properties": {k: v for k, v in p.items() if v != ""},
                                     "geometry": geom}, separators=(",", ":")) + "\n")
                stats[cat or "unknown"] += 1
                stats["named" if name else "unnamed"] += 1
                per_state[state] += 1
                if cat == "urban" and name and len(urban_named) < 15:
                    urban_named.append(f"{name} ({state})")
            src.unlink()
    return stats, per_state, urban_named


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="folder with the extracted Survey of India files")
    ap.add_argument("--out", required=True)
    ap.add_argument("--villages", help="write the villages here (line-delimited GeoJSON)")
    ap.add_argument("--version", default=dt.date.today().isoformat())
    args = ap.parse_args(argv)
    shps = sorted(Path(args.folder).rglob("*.shp"))
    pan = {PAN_INDIA[p.stem.lower()]: p for p in shps if p.stem.lower() in PAN_INDIA}
    if set(pan) != set(PAN_INDIA.values()):
        sys.exit(f"State/district/sub-district files not found in {args.folder} (found {sorted(pan)})")
    village_files = [p for p in shps if p.stem.lower() not in PAN_INDIA]
    with tempfile.TemporaryDirectory() as tmp:
        rows, counts = build_admin(pan, tmp, args.version)
        payload = {"version": args.version, "source": SOURCE, "license": LICENSE,
                   "levels": sorted(counts), "counts": counts, "areas": rows}
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(args.out, "wt", encoding="utf-8") as fh:
            json.dump(payload, fh, separators=(",", ":"))
        print(f"Borders {counts} -> {args.out} ({Path(args.out).stat().st_size // 1024} KB)")
        if args.villages:
            stats, per_state, urban = build_villages(village_files, tmp, args.villages)
            print(f"Villages: {sum(per_state.values())} from {len(village_files)} files -> {args.villages}")
            print("  by type:", dict(stats))
            print("  by state:", dict(sorted(per_state.items())))
            print("  named urban units, e.g.:", "; ".join(urban))


if __name__ == "__main__":
    main()
