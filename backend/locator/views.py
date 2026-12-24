import hashlib
import logging
import requests
from django.core.cache import cache
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from core.api_responses import bad_request, service_unavailable
from .models import ServicePlace
from .osm_places import distance_km
from .throttles import LocatorRateThrottle

logger = logging.getLogger(__name__)

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
# Bug fix: overpass-api.de is a single, heavily-shared free public instance
# that returns HTTP 502 fairly often when it's under load (confirmed from a
# real failure: "Overpass returned HTTP 502 for locator lookup"). Trying a
# second public mirror before giving up turns that into a transient retry
# instead of an outright "nearby services unavailable" for the farmer.
# The alternative public instances are listed on the OSM wiki's Overpass
# API page -- same query language and response shape, no API key, just a
# different operator.
#
# Bug fix (follow-up): a later real failure showed BOTH mirrors failing in
# the same request (HTTP 502 from overpass-api.de, then ReadTimeout from
# the fallback), so a third mirror was added.
#
# Every URL here MUST be an instance with GLOBAL data. A regional extract
# does not fail -- it answers HTTP 200 with zero elements for anywhere
# outside its region, which the view can't tell apart from "nothing
# nearby". That exact mistake was made once: overpass.osm.ch (Switzerland
# only) was in this list, and a search for Mysuru came back empty with
# error=None while the same query returned 12 places on the main instance.
# The three below are all in the OSM wiki's "Instances with global data
# coverage" table. overpass.private.coffee is the current name of the
# instance formerly known as overpass.kumi.systems.
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
REQUEST_TIMEOUT_SECONDS = 10
# Bug fix: _build_overpass_query() below bakes "[out:json][timeout:15]"
# into the query -- it tells the Overpass SERVER it has up to 15 seconds
# to compute. Using the generic 10s REQUEST_TIMEOUT_SECONDS as the HTTP
# CLIENT's timeout for that same call meant a mirror that was merely slow
# (still working within the budget the query itself asked for) got killed
# early by `requests`, surfacing as a ReadTimeout and burning through the
# fallback mirror for no real reason. This has to be longer than the
# server-side budget plus margin for network/response-transfer time, not
# just equal to it. Nominatim keeps using REQUEST_TIMEOUT_SECONDS --
# geocoding a place name has no such server-side timeout directive and is
# normally fast.
OVERPASS_REQUEST_TIMEOUT_SECONDS = 20
SEARCH_RADIUS_METERS = 15000  # 15km -- rural agri services can be sparse,
# so this is wider than a typical "nearby" radius for an urban POI search.
MAX_RESULTS = 20
MAX_PER_CATEGORY = 5  # see _limit_results()
CACHE_TIMEOUT_SECONDS = 600  # 10 minutes. Nominatim/Overpass usage policy
# both call for caching results rather than re-querying the same thing
# repeatedly -- this also means two farmers in the same area only cost one
# real call between them.

# Nominatim's usage policy requires a descriptive User-Agent identifying
# the application (unauthenticated/generic requests get blocked).
_HEADERS = {"User-Agent": "SmartFarmingAI/1.0 (VTU B.E. major project, student use)"}

# OSM tags that plausibly correspond to "agriculture services" a farmer
# would want nearby -- a mandi/market, an agri-input shop, a garden centre,
# or a government agriculture office. Real OSM coverage in rural Karnataka
# is genuinely uneven, so an empty result for a given village is a real,
# expected outcome (see the phase plan's "no results found nearby" edge
# case), not a bug.
_OVERPASS_TAG_QUERIES = [
    ('shop', 'agrarian', 'Agricultural Supply Shop'),
    ('shop', 'farm', 'Farm Shop'),
    ('shop', 'garden_centre', 'Garden Centre'),
    ('amenity', 'marketplace', 'Market / Mandi'),
]
# Government agriculture offices use a two-tag combination in OSM, handled
# separately below since it doesn't fit the single key=value shape above.
_GOV_AGRICULTURE_LABEL = "Agriculture Office"


# Karnataka's bounding box (west, north, east, south). Many town names repeat
# across states: Nominatim's first "Puttur" is in Andhra Pradesh, so the
# app searched the wrong state and told a Dakshina Kannada farmer nothing
# was nearby. The viewbox makes Nominatim rank Karnataka matches higher
# (bounded=0 keeps places elsewhere findable), and _pick_result() below
# then takes the first match inside the box when there is one.
KARNATAKA_VIEWBOX = (74.0, 18.5, 78.6, 11.5)
GEOCODE_CANDIDATES = 5


def _in_karnataka(lat, lon):
    west, north, east, south = KARNATAKA_VIEWBOX
    return south <= lat <= north and west <= lon <= east


# Nominatim "addresstype" values. Many districts and taluks share their main
# town's name, and the area often ranks first: "Udupi" gave the middle of the
# district, about 25 km from the town and outside the 15 km search.
AREA_TYPES = {"state_district", "district", "county", "subdistrict"}
TOWN_TYPES = {"city", "town", "municipality"}
# None: a result with no type given is trusted, as before types were read.
PLACE_TYPES = AREA_TYPES | TOWN_TYPES | {"village", "hamlet", "suburb", "city_district", None}

# Towns in the project's own region that a plain search puts in the wrong
# place, because OpenStreetMap spells them differently ("Sagara") or several
# villages share the name ("Kadaba" is also in Mandya and Tumakuru).
PLACE_ALIASES = {
    "sagar": "Sagara, Shivamogga",
    "thirthahalli": "Tirthahalli, Shivamogga",
    "kadaba": "Kadaba, Dakshina Kannada",
}


def _pick_result(results):
    """(lat, lon) of the best match: real places before roads, shops and
    lakes, then Karnataka before other states, and the town itself when the
    top match is a district or taluk of the same name."""
    places = [(float(r["lat"]), float(r["lon"]), r.get("addresstype")) for r in results]
    places = [p for p in places if p[2] in PLACE_TYPES] or places
    places = [p for p in places if _in_karnataka(p[0], p[1])] or places
    best = places[0]
    if best[2] in AREA_TYPES:
        best = next((p for p in places if p[2] in TOWN_TYPES), best)
    return best[0], best[1]


def _geocode_place(place):
    """Turns a typed place name into (lat, lon), or None if not found /
    the geocoding service is unavailable."""
    params = {
        "q": PLACE_ALIASES.get(place.strip().lower(), place), "format": "json", "limit": GEOCODE_CANDIDATES, "countrycodes": "in",
        "viewbox": ",".join(str(v) for v in KARNATAKA_VIEWBOX), "bounded": 0,
    }
    try:
        response = requests.get(
            NOMINATIM_SEARCH_URL, params=params, headers=_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS
        )
    except requests.RequestException:
        return None, "unavailable"
    if response.status_code != 200:
        return None, "unavailable"
    try:
        results = response.json()
    except ValueError:
        return None, "unavailable"
    if not results:
        return None, "not_found"
    try:
        return _pick_result(results), None
    except (KeyError, ValueError, TypeError):
        return None, "unavailable"


def _build_overpass_query(lat, lon):
    # Bug fix: a real search for "Mysuru" and "Puttur" both came back with
    # zero results despite decent OSM coverage in both places. Root cause:
    # this only matched `node[...]` -- but a marketplace, agri shop, or
    # government office is very often mapped as a `way` (a building
    # footprint/area), not a single point node, especially in Indian towns.
    # The `out center` directive below only makes sense for ways/relations
    # (a node is already a point, "center" is a no-op for it) -- its
    # presence here was a leftover sign the node-only restriction was a
    # gap, not the intent. `nwr` (node+way+relation) is the standard
    # Overpass QL shorthand for "any geometry type with this tag".
    clauses = "".join(
        f'nwr["{key}"="{value}"](around:{SEARCH_RADIUS_METERS},{lat},{lon});\n'
        for key, value, _label in _OVERPASS_TAG_QUERIES
    )
    clauses += (
        f'nwr["office"="government"]["government"="agriculture"]'
        f"(around:{SEARCH_RADIUS_METERS},{lat},{lon});\n"
    )
    return f"[out:json][timeout:15];\n(\n{clauses});\nout center {MAX_RESULTS * 2};"


def _query_overpass(query):
    """Runs the Overpass query against each mirror in OVERPASS_URLS in
    order, returning (elements, None) from the first one that succeeds, or
    (None, "unavailable") if every mirror failed (network error, non-200,
    or unparseable JSON)."""
    for url in OVERPASS_URLS:
        try:
            response = requests.post(
                url, data={"data": query}, headers=_HEADERS, timeout=OVERPASS_REQUEST_TIMEOUT_SECONDS
            )
        except requests.RequestException as exc:
            logger.warning(
                "Overpass request to %s failed for locator lookup: %s -- trying next mirror if any.",
                url, type(exc).__name__,
            )
            continue
        if response.status_code != 200:
            logger.warning(
                "Overpass mirror %s returned HTTP %s for locator lookup -- trying next mirror if any.",
                url, response.status_code,
            )
            continue
        try:
            return response.json().get("elements", []), None
        except ValueError:
            logger.warning(
                "Overpass mirror %s response was not valid JSON for locator lookup -- trying next mirror if any.",
                url,
            )
            continue
    logger.warning("All Overpass mirrors failed for locator lookup -- nearby services unavailable.")
    return None, "unavailable"


def _label_for_tags(tags):
    for key, value, label in _OVERPASS_TAG_QUERIES:
        if tags.get(key) == value:
            return label
    if tags.get("office") == "government" and tags.get("government") == "agriculture":
        return _GOV_AGRICULTURE_LABEL
    return "Agriculture Service"


def _saved_places_near(lat, lon):
    """Saved farm services within the search radius, nearest first."""
    radius_km = SEARCH_RADIUS_METERS / 1000
    # A degree is about 111 km (less for longitude away from the equator), so
    # this box always contains the circle; distance_km then trims the corners.
    margin = radius_km / 100
    nearby = ServicePlace.objects.filter(
        lat__range=(lat - margin, lat + margin), lon__range=(lon - margin, lon + margin),
    )
    results = [
        {
            "id": place.id, "name": place.name, "category": place.category,
            "lat": place.lat, "lon": place.lon, "address": place.address,
            "distance_km": round(distance_km(lat, lon, place.lat, place.lon), 1),
        }
        for place in nearby
    ]
    return sorted((r for r in results if r["distance_km"] <= radius_km), key=lambda r: r["distance_km"])


def _limit_results(results):
    """The nearest MAX_RESULTS, without one kind of place (a city's many
    markets or HOPCOMS stalls) pushing every other kind off the list."""
    chosen, extra, seen = [], [], {}
    for result in results:
        seen[result["category"]] = seen.get(result["category"], 0) + 1
        (chosen if seen[result["category"]] <= MAX_PER_CATEGORY else extra).append(result)
    chosen = (chosen + extra)[:MAX_RESULTS]
    return sorted(chosen, key=lambda r: r["distance_km"])


class NearbyServicesView(APIView):
    """
    Answers from the saved Karnataka list (see ServicePlace) when it has
    anything nearby, which is quick and doesn't depend on the public
    Overpass servers. Everywhere else it searches OpenStreetMap live.

    Phase 15 -- proxies OpenStreetMap's Nominatim (geocoding a typed place
    name) and Overpass (finding nearby agriculture-related POIs by tag), so
    neither service is ever called directly from the browser. No API key
    needed for either -- both are free public OSM services.

    Accepts EITHER ?lat=&lon= (from the browser's geolocation) OR ?place=
    (manual entry), same pattern as weather.views.WeatherView.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [LocatorRateThrottle]

    def get(self, request):
        lat_param = request.query_params.get("lat")
        lon_param = request.query_params.get("lon")
        place = request.query_params.get("place", "").strip()

        if not place and not (lat_param and lon_param):
            return bad_request("Please provide a location (use your device location, or type a place name).")

        if place:
            coords, geocode_error = _geocode_place(place)
            if geocode_error == "not_found":
                return bad_request("Location not found. Please check the spelling or try a different place name.")
            if geocode_error == "unavailable" or coords is None:
                return service_unavailable("Nearby services are unavailable right now. Please try again later.")
            lat, lon = coords
        else:
            try:
                lat, lon = float(lat_param), float(lon_param)
            except (TypeError, ValueError):
                return bad_request("Invalid location. Please try again.")

        # Round to ~1.1km grid for the cache key -- a farmer's exact GPS
        # coordinates jitter slightly between requests, and this still
        # gives a genuinely "nearby" cache hit without over-fragmenting it.
        cache_key = f"locator_nearby:{hashlib.sha256(f'{lat:.2f},{lon:.2f}'.encode()).hexdigest()}"
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)

        saved = _saved_places_near(lat, lon)
        if saved:
            payload = {"origin": {"lat": lat, "lon": lon}, "results": _limit_results(saved)}
            cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
            return Response(payload, status=status.HTTP_200_OK)

        query = _build_overpass_query(lat, lon)
        elements, overpass_error = _query_overpass(query)
        if overpass_error:
            return service_unavailable("Nearby services are unavailable right now. Please try again later.")

        results = []
        for el in elements:
            el_lat = el.get("lat")
            el_lon = el.get("lon")
            if el_lat is None or el_lon is None:
                # Bug fix: ways/relations (now included via `nwr`) don't
                # carry top-level lat/lon -- with the query's `out center`
                # directive, Overpass instead gives them a "center":
                # {"lat": ..., "lon": ...} representative point.
                center = el.get("center") or {}
                el_lat = center.get("lat")
                el_lon = center.get("lon")
            if el_lat is None or el_lon is None:
                continue
            tags = el.get("tags", {})
            results.append(
                {
                    "id": el.get("id"),
                    "name": tags.get("name") or _label_for_tags(tags),
                    "category": _label_for_tags(tags),
                    "lat": el_lat,
                    "lon": el_lon,
                    "distance_km": round(distance_km(lat, lon, el_lat, el_lon), 1),
                    "address": tags.get("addr:full") or tags.get("addr:street") or "",
                }
            )

        results.sort(key=lambda r: r["distance_km"])
        results = results[:MAX_RESULTS]

        payload = {"origin": {"lat": lat, "lon": lon}, "results": results}
        cache.set(cache_key, payload, CACHE_TIMEOUT_SECONDS)
        return Response(payload, status=status.HTTP_200_OK)
