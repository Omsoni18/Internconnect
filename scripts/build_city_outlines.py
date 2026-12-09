"""Build backend/data/city_outlines.geojson: municipal corporation limits for Indian cities.

OpenStreetMap has many Indian cities only as a point (e.g. Vadodara), so the map had no city
border for them. DataMeet's Municipal Spatial Data (CC BY 4.0) has each corporation's wards; the
outer edge of all wards together is the corporation's limit, the border people expect.

Run (dev only, needs shapely):
    git clone --depth 1 https://github.com/datameet/Municipal_Spatial_Data /tmp/msd
    python scripts/build_city_outlines.py /tmp/msd
"""
import json
import sys
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

# (names it is searched by, state, file inside the DataMeet repo)
CITIES = [
    (["Ahmedabad"], "Gujarat", "Ahmedabad/Wards.geojson"),
    (["Vadodara", "Baroda"], "Gujarat", "Vadodara/vardodara_wards.geojson"),
    (["Bengaluru", "Bangalore"], "Karnataka", "Bangalore/BBMP.geojson"),
    (["Bhopal"], "Madhya Pradesh", "Bhopal/Bhopal_wards.geojson"),
    (["Bhubaneswar"], "Odisha", "Bhubaneswar/BMC Boundary.GeoJSON"),
    (["Bodh Gaya"], "Bihar", "Bodh_Gaya/Bodh_Gaya_Boundary.geojson"),
    (["Chandigarh"], "Chandigarh", "Chandigarh/Chandigarh_Boundary.geojson"),
    (["Chennai", "Madras"], "Tamil Nadu", "Chennai/Wards.geojson"),
    (["Coimbatore"], "Tamil Nadu", "Coimbatore/Cbe2011Wards.geojson"),
    (["Faridabad"], "Haryana", "Faridabad/Faridabad_Boundary.geojson"),
    (["Hyderabad"], "Telangana", "Hyderabad/ghmc-area.geojson"),
    (["Jaipur"], "Rajasthan", "Jaipur/Jaipur_Boundary.geojson"),
    (["Kanpur"], "Uttar Pradesh", "Kanpur/Kanpur_city_boundaries.geojson"),
    (["Katihar"], "Bihar", "Katihar/Katihar_Boundary.geojson"),
    (["Kishangarh"], "Rajasthan", "Kishangarh/Kishangarh_Boundary.geojson"),
    (["Kochi", "Cochin"], "Kerala", "Kochi/KCH_Corporation_Boundary.geojson"),
    (["Kolkata", "Calcutta"], "West Bengal", "Kolkata/kolkata.geojson"),
    (["Lucknow"], "Uttar Pradesh", "Lucknow/Lucknow_city_boundary.geojson"),
    (["Mira-Bhayandar", "Mira Bhayandar"], "Maharashtra", "Mira-Bhayandar/Mira-Bhayandar.geojson"),
    (["Mumbai", "Bombay"], "Maharashtra", "Mumbai/BMC_Wards.geojson"),
    (["Navi Mumbai"], "Maharashtra", "NMMC/NMC_ElectoralWards.geojson"),
    (["Pimpri-Chinchwad", "Pimpri Chinchwad"], "Maharashtra", "PCMC/pcmc-electoral-wards.geojson"),
    (["Pune", "Poona"], "Maharashtra", "Pune/pune-admin-wards_2017.geojson"),
    (["Purnia"], "Bihar", "Purnia/Purnia_Boundary.geojson"),
    (["Vijayawada"], "Andhra Pradesh", "Vijayawada/Vijayawada_Boundary.geojson"),
]
SIMPLIFY = 0.0004  # degrees, ~40 m


def main(root):
    feats = []
    for names, state, rel in CITIES:
        data = json.loads((Path(root) / rel).read_text(encoding="utf-8"))
        feats_in = data["features"] if "features" in data else [data] if data.get("type") == "Feature" else [{"geometry": data}]
        shapes = [shape(f["geometry"]).buffer(0) for f in feats_in if f.get("geometry")]
        # Small gaps between wards would leave holes: close them, then keep the outer edge only.
        whole = unary_union([s.buffer(0.0003) for s in shapes]).buffer(-0.0003)
        polys = list(whole.geoms) if whole.geom_type == "MultiPolygon" else [whole]
        polys = [type(p)(p.exterior) for p in polys if p.area > 1e-6]
        whole = unary_union(polys).simplify(SIMPLIFY, preserve_topology=True)
        w, s, e, n = whole.bounds
        assert 68 < w < e < 98 and 6 < s < n < 38, f"{rel}: not lon/lat ({whole.bounds})"
        feats.append({"type": "Feature", "geometry": mapping(whole),
                      "properties": {"names": names, "state": state, "bbox": [round(w, 5), round(s, 5), round(e, 5), round(n, 5)],
                                     "source": f"DataMeet Municipal Spatial Data ({rel.split('/')[0]}), CC BY 4.0"}})
        print(f"{names[0]:18} {whole.geom_type:13} bbox {[round(x, 3) for x in whole.bounds]}")
    out = Path(__file__).resolve().parents[1] / "backend" / "data" / "city_outlines.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")), encoding="utf-8")
    print(f"{len(feats)} cities -> {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/msd")
