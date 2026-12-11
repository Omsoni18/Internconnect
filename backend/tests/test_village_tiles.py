import gzip
import io
from unittest import mock

from django.core.cache import cache
from django.test import override_settings
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer

from core import village_tiles

from .helpers import BaseTestCase


def pmtiles_file():
    buf = io.BytesIO()
    w = Writer(buf)
    w.write_tile(zxy_to_tileid(10, 723, 448), gzip.compress(b"tile-10"))
    w.write_tile(zxy_to_tileid(12, 2893, 1794), gzip.compress(b"tile-12"))
    w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, "min_zoom": 10, "max_zoom": 12,
                "min_lon_e7": 680000000, "min_lat_e7": 80000000, "max_lon_e7": 970000000, "max_lat_e7": 370000000,
                "center_zoom": 10, "center_lon_e7": 780000000, "center_lat_e7": 220000000},
               {"name": "Villages of India"})
    return buf.getvalue()


@override_settings(VILLAGE_TILES_URL="https://example.test/villages.pmtiles")
class VillageTilesTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        cache.delete("village-tiles:info")
        village_tiles._reader = None
        blob = pmtiles_file()
        self.calls = []

        def fetch(source, offset, length):
            self.calls.append((offset, length))
            return blob[offset:offset + length]
        patcher = mock.patch.object(village_tiles.RangeSource, "_fetch", fetch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_info_and_tiles(self):
        r = self.client.get(self.url("/geo/tiles/villages/"))
        data = r.json()
        self.assertTrue(data["available"])
        self.assertEqual((data["minzoom"], data["maxzoom"]), (10, 12))
        self.assertIn("/geo/tiles/villages/{z}/{x}/{y}.pbf?v=", data["tiles"])
        self.assertIn("Survey of India", data["attribution"])
        r = self.client.get(self.url("/geo/tiles/villages/10/723/448.pbf"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Encoding"], "gzip")
        self.assertEqual(gzip.decompress(r.content), b"tile-10")
        self.assertIn("max-age", r["Cache-Control"])
        # No tile there, or outside the zoom range: empty answer.
        self.assertEqual(self.client.get(self.url("/geo/tiles/villages/10/1/1.pbf")).status_code, 204)
        self.assertEqual(self.client.get(self.url("/geo/tiles/villages/5/1/1.pbf")).status_code, 204)

    def test_unavailable_when_the_file_is_missing(self):
        with mock.patch.object(village_tiles.RangeSource, "_fetch", side_effect=IOError("404")):
            r = self.client.get(self.url("/geo/tiles/villages/"))
        self.assertFalse(r.json()["available"])
        self.assertEqual(self.client.get(self.url("/geo/tiles/villages/10/723/448.pbf")).status_code, 204)
