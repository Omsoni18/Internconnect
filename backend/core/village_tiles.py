"""Village borders as map tiles (Survey of India, about 6 lakh villages).

GET /geo/tiles/villages/                  {"available", "tiles", "minzoom", "maxzoom", "version", "attribution"}
GET /geo/tiles/villages/<z>/<x>/<y>.pbf   one Mapbox vector tile (layer "villages")

The "Survey of India borders" GitHub Action builds villages.pmtiles (one file holding every tile)
and attaches it to the repository's "soi-villages" release. Villages are far too many for the free
database, so instead of importing them this reads single tiles out of that file with HTTP range
requests (VILLAGE_TILES_URL; any server that supports ranges works, e.g. a Backblaze B2 or R2
object). Tile features carry: id, n (name), c (rural / urban / partly urban), sd (sub-district),
d (district), s (state), lgd (LGD village code). Village borders © Survey of India.
"""
import collections
import logging
import threading
import time

import requests
from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from pmtiles.reader import Reader
from pmtiles.tile import Compression
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

logger = logging.getLogger(__name__)
ATTRIBUTION = "Village borders © Survey of India"
HEAD_BYTES = 16_384          # PMTiles header + root directory always fit here
CACHE_BYTES = 24 * 1024 * 1024
TIMEOUT = 20


class RangeSource:
    """get_bytes(offset, length) over HTTP ranges, with a small LRU so directories are read once."""

    def __init__(self, url):
        self.url = url
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "InternConnect/1.0 (village tiles)"
        self.resolved, self.resolved_at = None, 0.0
        self.head = None
        self.lru = collections.OrderedDict()
        self.size = 0
        self.lock = threading.Lock()

    def _fetch(self, offset, length):
        # GitHub release downloads redirect to a signed URL valid for a few minutes: reuse it.
        url = self.resolved if self.resolved and time.time() - self.resolved_at < 240 else self.url
        r = self.session.get(url, headers={"Range": f"bytes={offset}-{offset + length - 1}"}, timeout=TIMEOUT)
        if r.status_code != 206:
            if url != self.url and r.status_code in (400, 401, 403, 404):
                self.resolved = None  # the signed URL expired early: start again from the stable one
                return self._fetch(offset, length)
            raise IOError(f"range request answered {r.status_code}")
        if r.url != self.url:
            self.resolved, self.resolved_at = r.url, time.time()
        return r.content

    def __call__(self, offset, length):
        if self.head is None:
            self.head = self._fetch(0, HEAD_BYTES)
        if offset + length <= len(self.head):
            return self.head[offset:offset + length]
        key = (offset, length)
        with self.lock:
            if key in self.lru:
                self.lru.move_to_end(key)
                return self.lru[key]
        data = self._fetch(offset, length)
        with self.lock:
            self.lru[key] = data
            self.size += len(data)
            while self.size > CACHE_BYTES and self.lru:
                _, old = self.lru.popitem(last=False)
                self.size -= len(old)
        return data


_reader = None
_reader_lock = threading.Lock()


def reader():
    global _reader
    url = getattr(settings, "VILLAGE_TILES_URL", "")
    if not url:
        return None
    with _reader_lock:
        if _reader is None or _reader.get_bytes.url != url:
            _reader = Reader(RangeSource(url))
        return _reader


def info():
    """What the map needs to know, cached: an hour when the tiles are there, 10 minutes when not."""
    data = cache.get("village-tiles:info")
    if data is not None:
        return data
    data = {"available": False, "attribution": ATTRIBUTION}
    r = reader()
    if r is not None:
        try:
            h = r.header()
            meta = r.metadata()
            data.update(available=True, minzoom=h["min_zoom"], maxzoom=h["max_zoom"],
                        bounds=[h["min_lon_e7"] / 1e7, h["min_lat_e7"] / 1e7, h["max_lon_e7"] / 1e7, h["max_lat_e7"] / 1e7],
                        version=str(h["root_offset"]) + "-" + str(h["tile_data_length"]),
                        layer="villages", name=meta.get("name", ""))
        except Exception as exc:  # not published yet, or the host is down
            logger.warning("village tiles unavailable: %s", exc)
    cache.set("village-tiles:info", data, 3600 if data["available"] else 600)
    return data


@api_view(["GET"])
@permission_classes([AllowAny])
def village_tiles_info(request):
    data = dict(info())
    if data["available"]:
        data["tiles"] = request.build_absolute_uri("/api/v1/geo/tiles/villages/") + "{z}/{x}/{y}.pbf?v=" + data["version"]
    resp = Response(data)
    resp["Cache-Control"] = "public, max-age=600"
    return resp


def village_tile(request, z, x, y):
    meta = info()
    if not meta["available"] or not (meta["minzoom"] <= z <= meta["maxzoom"]) or not (0 <= x < 2 ** z and 0 <= y < 2 ** z):
        return HttpResponse(status=204)
    try:
        data = reader().get(z, x, y)
        compression = reader().header()["tile_compression"]
    except Exception as exc:
        logger.warning("village tile %s/%s/%s failed: %s", z, x, y, exc)
        return HttpResponse("Village tiles are unavailable right now.", status=503, content_type="text/plain")
    if not data:
        resp = HttpResponse(status=204)
    else:
        resp = HttpResponse(data, content_type="application/x-protobuf")
        if compression == Compression.GZIP:
            resp["Content-Encoding"] = "gzip"
    resp["Cache-Control"] = "public, max-age=604800"
    return resp
