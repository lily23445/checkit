import ipaddress
import math


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ip_in_cidrs(ip: str | None, cidrs: list[str]) -> bool | None:
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    for c in cidrs:
        try:
            if addr in ipaddress.ip_network(c, strict=False):
                return True
        except ValueError:
            continue
    return False


def client_ip(request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    real = request.headers.get("x-real-ip")
    if real:
        return real
    return request.client.host if request.client else None


def geo_check(geo: dict | None, campus: dict) -> dict:
    """Returns {distance_m, inside, usable}. usable=False when accuracy is too poor to judge."""
    if not geo or geo.get("lat") is None:
        return {"distance_m": None, "inside": None, "usable": False}
    d = haversine_m(geo["lat"], geo["lng"], campus["lat"], campus["lng"])
    acc = geo.get("accuracy") or 0
    return {"distance_m": round(d), "inside": d <= campus["radius_m"] + acc,
            "usable": acc <= 500, "accuracy": acc}
