"""Turns raw OpenStreetMap entries for Karnataka into a clean list of farm
services. Used only by `manage.py load_service_places --download`."""
import math
import re

KARNATAKA_QUERY = r'''[out:json][timeout:50];area["ISO3166-2"="IN-KA"]->.k;
(nwr["shop"~"^(agrarian|farm|garden_centre)$"](area.k);
nwr["amenity"~"^(marketplace|veterinary)$"](area.k);
nwr["office"="government"]["government"="agriculture"](area.k);
nwr["shop"]["name"~"fertili[sz]er|pesticide|seeds|agro|farmer",i](area.k);
nwr["office"]["name"~"agricultur|horticultur",i](area.k);
nwr["name"~"hopcoms|raitha samp|krishi vi[gj]|apmc|agricultur.*(office|market)|horticultur.*(office|department)",i](area.k);
nwr["name"~"ಹಾಪ್‌ಕಾಮ್ಸ್|ರೈತ ಸಂಪರ್ಕ|ಕೃಷಿ ವಿಜ್ಞಾನ|ಎಪಿಎಂಸಿ"](area.k););out tags center;'''

# Things that only carry a service's name: "APMC Road", "APMC Police
# Station", a juice stand, a yard's lorry park or gate.
_NOT_A_SERVICE_KEYS = ("highway", "railway", "public_transport")
_NOT_A_SERVICE_AMENITIES = {"bank", "bus_station", "fast_food", "parking", "police", "restaurant"}
_NOT_A_SERVICE_NAMES = re.compile(r"\b(gate|lorry|wearhouse|warehouse|mlpc|insurance|export|juice)\b", re.I)
_FARM_VET = re.compile(r"gov|pashu|dispensary|veterinary hospital|ಪಶು", re.I)
_PET_CLINIC = re.compile(r"\bpets?\b|cessna|paws|small animal", re.I)

# First match wins; the names decide before the map's own tags do.
_BY_NAME = [
    (re.compile(r"hopcoms|ಹಾಪ್", re.I), "HOPCOMS Outlet"),
    (re.compile(r"krishi vi[gj]|ಕೃಷಿ ವಿಜ್ಞಾನ", re.I), "Krishi Vigyan Kendra"),
    (re.compile(r"raitha samp|ರೈತ ಸಂಪರ್ಕ", re.I), "Raitha Samparka Kendra"),
    (re.compile(r"apmc|ಎಪಿಎಂಸಿ|agricultur\w* produ\w* market|agriculture market", re.I), "Market / Mandi"),
    (re.compile(r"horticultur\w* .*nursery", re.I), "Plant Nursery"),
]
_BY_TAG = [
    ("shop", "agrarian", "Agricultural Supply Shop"),
    ("shop", "farm", "Farm Shop"),
    ("shop", "garden_centre", "Garden Centre"),
    ("amenity", "marketplace", "Market / Mandi"),
    ("government", "agriculture", "Agriculture Office"),
]
_INPUT_SHOP = re.compile(r"fertili[sz]er|pesticide|seeds|agro\b", re.I)
_OFFICE = re.compile(r"agricultur|horticultur|vyavasai", re.I)
DUPLICATE_KM = 0.4


def distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def categorize(tags):
    """The farm-service category for an OSM entry, or None to leave it out."""
    name = tags.get("name", "")
    if any(key in tags for key in _NOT_A_SERVICE_KEYS):
        return None
    if tags.get("amenity") in _NOT_A_SERVICE_AMENITIES or _NOT_A_SERVICE_NAMES.search(name):
        return None
    if tags.get("amenity") == "veterinary":
        return "Veterinary Hospital" if _FARM_VET.search(name) and not _PET_CLINIC.search(name) else None
    for pattern, category in _BY_NAME:
        if pattern.search(name):
            return category
    for key, value, category in _BY_TAG:
        if tags.get(key) == value:
            return category
    if tags.get("shop") not in (None, "beverages", "dairy") and _INPUT_SHOP.search(name):
        return "Agricultural Supply Shop"
    if "shop" not in tags and _OFFICE.search(name):
        return "Agriculture Office"
    return None


def clean_places(elements):
    """Saved-place dicts from raw OSM elements, without duplicates: the same
    market is often mapped as a point, a yard and a building."""
    places = []
    for el in elements:
        tags = el.get("tags", {})
        category = categorize(tags)
        point = el if "lat" in el else el.get("center")
        if not category or not point:
            continue
        name = tags.get("name", "")
        place = {
            "id": f"osm:{el['type']}/{el['id']}",
            "name": name or category,
            "category": category,
            "lat": round(point["lat"], 6),
            "lon": round(point["lon"], 6),
            "address": tags.get("addr:full") or tags.get("addr:street") or "",
        }
        twin = next((
            p for p in places if p["category"] == category
            and (p["name"] == place["name"] or category in ("Krishi Vigyan Kendra", "HOPCOMS Outlet")
                 or ("apmc" in p["name"].lower() and "apmc" in name.lower()))
            and distance_km(p["lat"], p["lon"], place["lat"], place["lon"]) < DUPLICATE_KM
        ), None)
        if twin is None:
            places.append(place)
    return sorted(places, key=lambda p: p["id"])
