"""
Part A -- soil context from ISRIC SoilGrids (free, no API key).

SoilGrids values are modelled 250 m estimates for the top 0-5 cm, not
measurements, which is why the farmer can replace them with their own Soil
Health Card readings. Fail-soft: None on any failure.
"""
import requests

SOILGRIDS_URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"
REQUEST_TIMEOUT_SECONDS = 10
_FIELDS = {"phh2o": "ph", "clay": "clay_percent", "sand": "sand_percent", "soc": "organic_carbon_g_per_kg"}


def fetch_soilgrids(lat, lon):
    params = [("lat", lat), ("lon", lon), ("depth", "0-5cm"), ("value", "mean")]
    params += [("property", p) for p in _FIELDS]
    try:
        response = requests.get(SOILGRIDS_URL, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None
    try:
        layers = response.json()["properties"]["layers"]
        result = {field: None for field in _FIELDS.values()}
        for layer in layers:
            field = _FIELDS.get(layer.get("name"))
            if not field:
                continue
            mean = layer["depths"][0]["values"].get("mean")
            d_factor = layer.get("unit_measure", {}).get("d_factor") or 1
            # Mapped units: pH x10, clay/sand g/kg (x10 of %), SOC dg/kg (x10 of g/kg).
            result[field] = round(mean / d_factor, 1) if isinstance(mean, (int, float)) else None
        return result
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None
