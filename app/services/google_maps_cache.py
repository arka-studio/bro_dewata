import logging
import hashlib
import math
from datetime import datetime, timedelta
import httpx

from app.core.config import settings
from app.core.database import get_collection

logger = logging.getLogger(__name__)

# Predefined realistic Bali coordinates for accurate fallback visual routing
BALI_COORDINATES = {
    "dps": (-8.7481, 115.1672),
    "airport": (-8.7481, 115.1672),
    "ngurah rai": (-8.7481, 115.1672),
    "ubud": (-8.5069, 115.2625),
    "canggu": (-8.6478, 115.1385),
    "seminyak": (-8.6901, 115.1627),
    "sanur": (-8.6806, 115.2629),
    "nusa dua": (-8.8020, 115.2163),
    "uluwatu": (-8.8294, 115.0849),
    "kuta": (-8.7228, 115.1764),
    "jimbaran": (-8.7844, 115.1623),
    "icon mall beach": (-8.6980, 115.2650),
    "pepito express": (-8.7610, 115.1810),
    "bali coffee corner": (-8.7300, 115.2000),
    "warung local bali": (-8.6500, 115.1400)
}

# Pre-defined mock places for detour options search along route
MOCK_PLACES = {
    "restaurant": [
        {"name": "Pepito Express", "rating": 4.8, "user_rating_count": 212, "formatted_address": "Jl. Bypass Ngurah Rai, Kuta, Bali", "lat_offset": 0.005, "lng_offset": 0.005},
        {"name": "Warung Local Bali", "rating": 4.9, "user_rating_count": 540, "formatted_address": "Jl. Raya Canggu, Canggu, Bali", "lat_offset": -0.005, "lng_offset": 0.002},
        {"name": "Bumbu Bali Restaurant", "rating": 4.6, "user_rating_count": 89, "formatted_address": "Jl. Pratama, Tanjung Benoa, Nusa Dua, Bali", "lat_offset": 0.002, "lng_offset": -0.005}
    ],
    "coffee_shop": [
        {"name": "Bali Coffee Corner", "rating": 4.5, "user_rating_count": 134, "formatted_address": "Jl. Raya Ubud, Ubud, Bali", "lat_offset": -0.003, "lng_offset": 0.004},
        {"name": "Anomali Coffee Seminyak", "rating": 4.7, "user_rating_count": 312, "formatted_address": "Jl. Kayu Aya, Seminyak, Bali", "lat_offset": 0.004, "lng_offset": -0.002},
        {"name": "Revolver Espresso", "rating": 4.6, "user_rating_count": 918, "formatted_address": "Jl. Kayu Aya Gang 51, Seminyak, Bali", "lat_offset": 0.003, "lng_offset": 0.003}
    ],
    "convenience_store": [
        {"name": "Circle K Canggu", "rating": 4.3, "user_rating_count": 45, "formatted_address": "Jl. Pantai Batu Bolong, Canggu, Bali", "lat_offset": -0.002, "lng_offset": 0.001},
        {"name": "Indomaret By Pass", "rating": 4.1, "user_rating_count": 22, "formatted_address": "Jl. Bypass Ngurah Rai, Sanur, Bali", "lat_offset": 0.005, "lng_offset": -0.004}
    ],
    "pharmacy": [
        {"name": "Guardian Pharmacy Sanur", "rating": 4.6, "user_rating_count": 38, "formatted_address": "Jl. Danau Tamblingan, Sanur, Bali", "lat_offset": 0.001, "lng_offset": 0.002},
        {"name": "Kimia Farma Kuta", "rating": 4.5, "user_rating_count": 67, "formatted_address": "Jl. Raya Kuta, Kuta, Bali", "lat_offset": -0.004, "lng_offset": -0.003}
    ],
    "atm": [
        {"name": "BCA ATM Airport", "rating": 4.0, "user_rating_count": 8, "formatted_address": "Arrival Terminal, DPS Airport, Bali", "lat_offset": 0.001, "lng_offset": 0.001},
        {"name": "Mandiri ATM Seminyak", "rating": 4.1, "user_rating_count": 12, "formatted_address": "Jl. Raya Seminyak, Seminyak, Bali", "lat_offset": -0.002, "lng_offset": 0.003}
    ],
    "mini_market": [
        {"name": "Pepito Market Nusa Dua", "rating": 4.7, "user_rating_count": 180, "formatted_address": "Jl. Nusa Dua, Nusa Dua, Bali", "lat_offset": 0.004, "lng_offset": -0.003},
        {"name": "Coco Mart Ubud", "rating": 4.4, "user_rating_count": 92, "formatted_address": "Jl. Raya Ubud, Ubud, Bali", "lat_offset": -0.003, "lng_offset": 0.004}
    ]
}

def get_mock_coordinates(name: str) -> tuple[float, float]:
    """Return realistic Bali coordinates for known places, or hashed fallback."""
    name_lower = name.lower()
    for key, coords in BALI_COORDINATES.items():
        if key in name_lower:
            return coords
    
    # Hashed fallback inside Bali bounds
    h = int(hashlib.md5(name.encode("utf-8")).hexdigest(), 16)
    # Bali roughly: lat -8.90 to -8.00, lng 114.40 to 115.75
    lat = -8.90 + (h % 1000) / 1000.0 * 0.90
    lng = 114.40 + ((h >> 12) % 1000) / 1000.0 * 1.35
    return lat, lng

def encode_polyline(points: list[tuple[float, float]]) -> str:
    """Encode coordinates to a standard Google polyline string."""
    result = []
    prev_lat = 0
    prev_lng = 0
    for lat, lng in points:
        late5 = int(lat * 1e5)
        lnge5 = int(lng * 1e5)
        dlat = late5 - prev_lat
        dlng = lnge5 - prev_lng
        prev_lat = late5
        prev_lng = lnge5
        
        for val in [dlat, dlng]:
            val = ~(val << 1) if val < 0 else val << 1
            while val >= 0x20:
                result.append(chr((0x20 | (val & 0x1f)) + 63))
                val >>= 5
            result.append(chr(val + 63))
    return "".join(result)

def calculate_haversine_distance(coord1: tuple[float, float], coord2: tuple[float, float]) -> float:
    """Compute direct distance in meters using Haversine formula."""
    lat1, lon1 = coord1
    lat2, lon2 = coord2
    R = 6371000  # Radius of Earth in meters
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def decode_polyline(polyline_str: str) -> list[tuple[float, float]]:
    """Decode a Google polyline string to a list of (lat, lng) coordinates."""
    index, lat, lng = 0, 0, 0
    coordinates = []
    changes = {'latitude': 0, 'longitude': 0}
    while index < len(polyline_str):
        for unit in ['latitude', 'longitude']:
            shift, result = 0, 0
            while True:
                byte = ord(polyline_str[index]) - 63
                index += 1
                result |= (byte & 0x1f) << shift
                shift += 5
                if not byte >= 0x20:
                    break
            change = ~(result >> 1) if (result & 1) else (result >> 1)
            changes[unit] = change
        lat += changes['latitude']
        lng += changes['longitude']
        coordinates.append((lat / 1e5, lng / 1e5))
    return coordinates


def sample_route_points(coordinates: list[tuple[float, float]], interval_meters: float = 3000.0) -> list[tuple[float, float]]:
    """Sample coordinates along a polyline at regular distance intervals (e.g. 3 km)."""
    if not coordinates:
        return []
    sampled = [coordinates[0]]
    cum_dist = 0.0
    for i in range(1, len(coordinates)):
        d = calculate_haversine_distance(coordinates[i-1], coordinates[i])
        cum_dist += d
        if cum_dist >= interval_meters:
            sampled.append(coordinates[i])
            cum_dist = 0.0
    if coordinates[-1] not in sampled:
        sampled.append(coordinates[-1])
    return sampled


def get_minimum_distance_to_polyline(point: tuple[float, float], coordinates: list[tuple[float, float]]) -> float:
    """Calculate the minimum Haversine distance in meters from a point to a list of polyline coordinates."""
    if not coordinates:
        return 999999.0
    min_d = 999999.0
    for coord in coordinates:
        d = calculate_haversine_distance(point, coord)
        if d < min_d:
            min_d = d
    return min_d


class GoogleMapsCacheService:
    """
    Service integrating Google Maps Routes and Places API, utilizing MongoDB 
    as a robust caching layer with complete offline fallback support.
    """

    @staticmethod
    async def resolve_place(place_id: str, name: str) -> dict:
        """Retrieve place details from cache, hit Places API, or fall back to Bali mock coordinates."""
        col = get_collection("google_place_cache")
        cached = await col.find_one({"place_id": place_id})
        if cached:
            return cached

        # Try hitting Google API if key is present
        lat, lng = None, None
        address = name
        types = []
        components = []

        if settings.GOOGLE_MAPS_API_KEY:
            try:
                async with httpx.AsyncClient() as client:
                    url = f"https://maps.googleapis.com/maps/api/place/details/json"
                    params = {
                        "place_id": place_id,
                        "key": settings.GOOGLE_MAPS_API_KEY,
                        "fields": "geometry,formatted_address,types,address_components"
                    }
                    resp = await client.get(url, params=params, timeout=5.0)
                    if resp.status_code == 200:
                        data = resp.json().get("result", {})
                        geom = data.get("geometry", {}).get("location", {})
                        if geom.get("lat") and geom.get("lng"):
                            lat, lng = float(geom["lat"]), float(geom["lng"])
                            address = data.get("formatted_address", name)
                            types = data.get("types", [])
                            components = data.get("address_components", [])
            except Exception as e:
                logger.error("Places API details lookup failed: %s", e)

        # Fallback to local mock coordinates if fetch failed
        if lat is None or lng is None:
            lat, lng = get_mock_coordinates(name)

        is_bali = "bali" in address.lower() or any(
            "bali" in c.get("long_name", "").lower() for c in components
        ) or place_id == "airport_locked"

        place_doc = {
            "place_id": place_id,
            "source": "google_places",
            "name": name,
            "formatted_address": address,
            "location": {
                "type": "Point",
                "coordinates": [lng, lat]
            },
            "address_components": components,
            "types": types,
            "is_bali": is_bali,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(days=30)
        }

        try:
            await col.update_one({"place_id": place_id}, {"$set": place_doc}, upsert=True)
        except Exception as e:
            logger.error("Failed to save place cache: %s", e)

        return place_doc

    @staticmethod
    async def get_route(pickup_place_id: str, pickup_name: str, destination_place_id: str, destination_name: str, intermediate_stops: list[str] = None) -> tuple[dict, str]:
        """Fetch route travel metrics and polyline, caching the computed payload in MongoDB (24 hour TTL)."""
        stops = intermediate_stops or []
        route_hash = hashlib.sha256(
            f"{pickup_place_id}:{destination_place_id}:{','.join(stops)}".encode("utf-8")
        ).hexdigest()

        col = get_collection("google_route_cache")
        cached = await col.find_one({"route_hash": route_hash})
        if cached:
            return cached, "hit"

        # Resolve locations
        pickup = await GoogleMapsCacheService.resolve_place(pickup_place_id, pickup_name)
        destination = await GoogleMapsCacheService.resolve_place(destination_place_id, destination_name)

        pickup_coords = tuple(pickup["location"]["coordinates"][::-1])  # (lat, lng)
        dest_coords = tuple(destination["location"]["coordinates"][::-1])

        # Resolve intermediate stop locations
        resolved_stops = []
        for stop_id in stops:
            # We mock stop names since we only have IDs, or resolve if already cached
            stop_doc = await GoogleMapsCacheService.resolve_place(stop_id, "Stop Location")
            resolved_stops.append(stop_doc)

        distance_meters = 0
        duration_seconds = 0
        polyline_str = ""
        legs = []

        # Try Google Routes API v2
        if settings.GOOGLE_MAPS_API_KEY:
            try:
                headers = {
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": settings.GOOGLE_MAPS_API_KEY,
                    "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline,routes.legs"
                }
                body = {
                    "origin": {"placeId": pickup_place_id},
                    "destination": {"placeId": destination_place_id},
                    "travelMode": "DRIVE",
                    "routingPreference": "TRAFFIC_AWARE"
                }
                if resolved_stops:
                    body["intermediates"] = [{"placeId": s["place_id"]} for s in resolved_stops]

                async with httpx.AsyncClient() as client:
                    url = "https://routes.googleapis.com/directions/v2:computeRoutes"
                    resp = await client.post(url, headers=headers, json=body, timeout=5.0)
                    if resp.status_code == 200:
                        route_data = resp.json().get("routes", [{}])[0]
                        dist = route_data.get("distanceMeters")
                        dur_str = route_data.get("duration", "0s")
                        poly = route_data.get("polyline", {}).get("encodedPolyline")
                        
                        if dist is not None and poly:
                            distance_meters = int(dist)
                            duration_seconds = int(dur_str.rstrip("s"))
                            polyline_str = poly
                            legs = route_data.get("legs", [])
            except Exception as e:
                logger.error("Routes API v2 lookup failed: %s", e)

        # Fallback to Mock Bali calculations
        if not polyline_str:
            coords_path = [pickup_coords]
            for r_s in resolved_stops:
                coords_path.append(tuple(r_s["location"]["coordinates"][::-1]))
            coords_path.append(dest_coords)

            # Compute simulated direct/detour metrics
            total_dist = 0.0
            for i in range(len(coords_path) - 1):
                seg_dist = calculate_haversine_distance(coords_path[i], coords_path[i+1])
                total_dist += seg_dist

            # Add winding factor (1.4) to represent curvy Bali roads
            distance_meters = int(total_dist * 1.4)
            # Estimate driving speed in Bali traffic: ~30km/h (8.33 m/s)
            duration_seconds = int(distance_meters / 8.33)

            # Generate step curves for beautiful polyline drawing
            polyline_points = []
            for i in range(len(coords_path) - 1):
                p1, p2 = coords_path[i], coords_path[i+1]
                steps = 15
                for step in range(steps):
                    t = step / steps
                    # Introduce slight curve/arc to polyline
                    mid_lat = p1[0] + (p2[0] - p1[0]) * t
                    mid_lng = p1[1] + (p2[1] - p1[1]) * t
                    # Add curveness based on sine arc
                    curve_factor = 0.015 * math.sin(t * math.pi)
                    polyline_points.append((mid_lat + curve_factor, mid_lng + curve_factor))
            polyline_points.append(dest_coords)
            polyline_str = encode_polyline(polyline_points)

            # Build mock legs structure
            for i in range(len(coords_path) - 1):
                seg_d = int(calculate_haversine_distance(coords_path[i], coords_path[i+1]) * 1.4)
                seg_t = int(seg_d / 8.33)
                legs.append({
                    "distanceMeters": seg_d,
                    "duration": f"{seg_t}s",
                    "startLocation": {"latLng": {"latitude": coords_path[i][0], "longitude": coords_path[i][1]}},
                    "endLocation": {"latLng": {"latitude": coords_path[i+1][0], "longitude": coords_path[i+1][1]}}
                })

        distance_km = distance_meters / 1000.0
        distance_text = f"{distance_km:.1f} km" if distance_km >= 1 else f"{distance_meters} m"
        
        hours = duration_seconds // 3600
        mins = (duration_seconds % 3600) // 60
        if hours > 0:
            duration_text = f"{hours}h {mins}m"
        else:
            duration_text = f"{mins}m"

        route_doc = {
            "route_hash": route_hash,
            "source": "google_routes",
            "transfer_type": "arrival" if len(stops) == 0 else "detour",
            "pickup": {
                "place_id": pickup_place_id,
                "name": pickup_name,
                "location": pickup["location"]
            },
            "destination": {
                "place_id": destination_place_id,
                "name": destination_name,
                "location": destination["location"]
            },
            "intermediate_stop_place_ids": stops,
            "travel_mode": "DRIVE",
            "routing_preference": "TRAFFIC_AWARE",
            "distance_meters": distance_meters,
            "distance_text": distance_text,
            "duration_seconds": duration_seconds,
            "duration_text": duration_text,
            "encoded_polyline": polyline_str,
            "legs": legs,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(hours=24)
        }

        try:
            await col.update_one({"route_hash": route_hash}, {"$set": route_doc}, upsert=True)
        except Exception as e:
            logger.error("Failed to save route cache: %s", e)

        return route_doc, "miss"

    @staticmethod
    async def search_along_route(route_hash: str, encoded_polyline: str, category: str) -> tuple[dict, str]:
        """Fetch detour points along polyline via Places API New or Bali mock engine, caching in MongoDB (7 day TTL)."""
        import asyncio
        col = get_collection("google_route_stop_cache")
        cached = await col.find_one({"route_hash": route_hash, "category": category})
        if cached:
            places = cached.get("places", [])
            is_valid = True
            for p in places:
                if "detour_km" not in p or "detour_minutes" not in p or "distance_from_route_m" not in p:
                    is_valid = False
                    break
            if is_valid:
                return cached, "hit"
            else:
                logger.info("Stale stop cache detected for category %s. Re-running detour corridor search.", category)

        decoded_coords = decode_polyline(encoded_polyline)
        if not decoded_coords:
            err_doc = {
                "route_hash": route_hash,
                "category": category,
                "query": category,
                "source": "google_places_search_along_route",
                "places": [],
                "dev_fallback": False,
                "search_failed": True,
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
                "expires_at": datetime.now() + timedelta(days=7)
            }
            return err_doc, "miss"

        A = decoded_coords[0]
        B = decoded_coords[-1]
        direct_dist = calculate_haversine_distance(A, B) * 1.4

        type_map = {
            "restaurant": "restaurant",
            "coffee_shop": "cafe",
            "convenience_store": "convenience_store",
            "pharmacy": "pharmacy",
            "atm": "atm",
            "mini_market": "supermarket"
        }
        place_type = type_map.get(category, "restaurant")

        sampled_points = sample_route_points(decoded_coords, interval_meters=3000.0)
        sampled_points = sampled_points[:5]  # Limit to 5 points to keep queries fast

        async def fetch_nearby(client, lat, lng, p_type, key):
            url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
            params = {
                "location": f"{lat},{lng}",
                "radius": 1500,
                "type": p_type,
                "key": key
            }
            try:
                resp = await client.get(url, params=params, timeout=5.0)
                if resp.status_code == 200:
                    return resp.json().get("results", [])
            except Exception as e:
                logger.error("Nearby Search failed for location %s,%s: %s", lat, lng, e)
            return []

        seen_place_ids = set()
        candidate_places = []

        if settings.GOOGLE_MAPS_API_KEY:
            try:
                async with httpx.AsyncClient() as client:
                    tasks = [
                        fetch_nearby(client, pt[0], pt[1], place_type, settings.GOOGLE_MAPS_API_KEY)
                        for pt in sampled_points
                    ]
                    results_lists = await asyncio.gather(*tasks)
                    
                    for res_list in results_lists:
                        for p in res_list:
                            p_id = p.get("place_id")
                            if p_id and p_id not in seen_place_ids:
                                seen_place_ids.add(p_id)
                                
                                geom = p.get("geometry", {})
                                location = geom.get("location", {})
                                lat = location.get("lat")
                                lng = location.get("lng")
                                if lat is None or lng is None:
                                    continue
                                
                                lat, lng = float(lat), float(lng)
                                P = (lat, lng)
                                
                                pickup_to_stop = calculate_haversine_distance(A, P) * 1.4
                                stop_to_dest = calculate_haversine_distance(P, B) * 1.4
                                extra_dist = max(0.0, pickup_to_stop + stop_to_dest - direct_dist)
                                
                                detour_km = extra_dist / 1000.0
                                detour_minutes = int(extra_dist / 8.33 / 60)
                                distance_from_route_m = get_minimum_distance_to_polyline(P, decoded_coords)
                                
                                if distance_from_route_m <= 1500.0:
                                    candidate_places.append({
                                        "place_id": p_id,
                                        "name": p.get("name", "Bali Detour"),
                                        "category": category,
                                        "lat": lat,
                                        "lng": lng,
                                        "rating": p.get("rating", 4.5),
                                        "user_ratings_total": p.get("user_ratings_total", p.get("user_rating_count", 10)),
                                        "address": p.get("vicinity", p.get("formatted_address", "")),
                                        "detour_minutes": detour_minutes,
                                        "detour_km": detour_km,
                                        "distance_from_route_m": distance_from_route_m,
                                        "location": {
                                            "type": "Point",
                                            "coordinates": [lng, lat]
                                        },
                                        "detour_duration_seconds": detour_minutes * 60,
                                        "detour_duration_text": f"+{detour_minutes} min",
                                        "detour_distance_meters": int(extra_dist),
                                        "dev_fallback": False
                                    })
            except Exception as e:
                logger.error("Places API Search along route failed: %s", e)

        is_dev = settings.APP_ENV == "development" or settings.DEBUG
        dev_fallback = False
        search_failed = False

        if not candidate_places:
            if is_dev:
                logger.info("Using dev fallback mock detour places along route for category: %s", category)
                dev_fallback = True
                mock_pool = MOCK_PLACES.get(category, MOCK_PLACES["restaurant"])
                mid_idx = len(decoded_coords) // 2
                base_coords = decoded_coords[mid_idx]
                
                for idx, item in enumerate(mock_pool):
                    p_id = f"mock_{category}_{route_hash[:6]}_{idx}"
                    lat = base_coords[0] + item["lat_offset"]
                    lng = base_coords[1] + item["lng_offset"]
                    P = (lat, lng)
                    
                    pickup_to_stop = calculate_haversine_distance(A, P) * 1.4
                    stop_to_dest = calculate_haversine_distance(P, B) * 1.4
                    extra_dist = max(0.0, pickup_to_stop + stop_to_dest - direct_dist)
                    
                    detour_km = extra_dist / 1000.0
                    detour_minutes = int(extra_dist / 8.33 / 60)
                    distance_from_route_m = get_minimum_distance_to_polyline(P, decoded_coords)
                    
                    candidate_places.append({
                        "place_id": p_id,
                        "name": item["name"],
                        "category": category,
                        "lat": lat,
                        "lng": lng,
                        "rating": item["rating"],
                        "user_ratings_total": item["user_rating_count"],
                        "address": item["formatted_address"],
                        "detour_minutes": detour_minutes,
                        "detour_km": detour_km,
                        "distance_from_route_m": distance_from_route_m,
                        "location": {
                            "type": "Point",
                            "coordinates": [lng, lat]
                        },
                        "detour_duration_seconds": detour_minutes * 60,
                        "detour_duration_text": f"+{detour_minutes} min",
                        "detour_distance_meters": int(extra_dist),
                        "dev_fallback": True
                    })
            else:
                logger.warning("No candidate places found and not in development mode. Search along route failed.")
                search_failed = True

        if candidate_places:
            candidate_places.sort(key=lambda x: (x["detour_minutes"], -x.get("rating", 0.0), x["distance_from_route_m"]))

        stop_doc = {
            "route_hash": route_hash,
            "category": category,
            "query": category,
            "source": "google_places_search_along_route",
            "places": candidate_places,
            "dev_fallback": dev_fallback,
            "search_failed": search_failed,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(days=7)
        }

        try:
            await col.update_one(
                {"route_hash": route_hash, "category": category}, 
                {"$set": stop_doc}, 
                upsert=True
            )
        except Exception as e:
            logger.error("Failed to save stops cache: %s", e)

        return stop_doc, "miss"
