from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from typing import Any

import httpx

from app.core.config import settings
from app.core.database import get_collection

logger = logging.getLogger(__name__)

AVIATIONSTACK_BASE_URL = "http://api.aviationstack.com/v1/flights"
CACHE_COLLECTION = "flight_cache"
CACHE_TTL_MINUTES = 30


def _normalize_flight_number(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", str(raw or "")).upper()
    return cleaned


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


async def get_cached_flight(flight_iata: str, date_str: str | None = None) -> dict[str, Any] | None:
    try:
        col = get_collection(CACHE_COLLECTION)
        query: dict[str, Any] = {"flight_iata": flight_iata}
        doc = await col.find_one(query, sort=[("cached_at", -1)])
        if doc and doc.get("cached_at"):
            cached_at = doc["cached_at"]
            if isinstance(cached_at, datetime):
                if cached_at.tzinfo is None:
                    cached_at = cached_at.replace(tzinfo=timezone.utc)
                if _now_utc() - cached_at < timedelta(minutes=CACHE_TTL_MINUTES):
                    data = doc.get("data")
                    if data and data.get("verified"):
                        cached_data = dict(data)
                        print(f"[DEBUG CACHE ADAPT] date_str='{date_str}', old_arr='{cached_data.get('scheduled_arrival')}'", flush=True)
                        if date_str and cached_data.get("scheduled_arrival") and "T" in str(cached_data["scheduled_arrival"]):
                            time_part = str(cached_data["scheduled_arrival"]).split("T", 1)[1]
                            cached_data["scheduled_arrival"] = f"{date_str}T{time_part}"
                            print(f"[DEBUG CACHE ADAPT] New scheduled_arrival='{cached_data['scheduled_arrival']}'", flush=True)
                            if date_str > _now_utc().strftime("%Y-%m-%d"):
                                cached_data["flight_status"] = "scheduled"
                        return cached_data
    except Exception as exc:
        logger.warning("Flight cache read failed: %s", exc)
    return None


async def save_cached_flight(flight_iata: str, date_str: str | None, data: dict[str, Any]) -> None:
    try:
        col = get_collection(CACHE_COLLECTION)
        if not data or not data.get("verified"):
            return
        doc = {
            "flight_iata": flight_iata,
            "data": data,
            "cached_at": _now_utc(),
        }
        await col.update_one(
            {"flight_iata": flight_iata},
            {"$set": doc},
            upsert=True,
        )
    except Exception as exc:
        logger.warning("Flight cache write failed: %s", exc)


from pathlib import Path

def _get_api_key() -> str:
    key = os.getenv("AVIATIONSTACK_API_KEY") or getattr(settings, "AVIATIONSTACK_API_KEY", "")
    if not key:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        print(f"[DEBUG API KEY] Checking env_path={env_path}, exists={env_path.exists()}", flush=True)
        if env_path.exists():
            try:
                from dotenv import dotenv_values
                env_dict = dotenv_values(str(env_path))
                key = env_dict.get("AVIATIONSTACK_API_KEY", "")
                print(f"[DEBUG API KEY] Found key in .env file: '{key[:4] if key else ''}...'", flush=True)
            except Exception as e:
                print(f"[DEBUG API KEY] Error reading .env file: {e}", flush=True)
    return str(key or "").strip()


async def lookup_flight(flight_number: str, date_str: str | None = None) -> dict[str, Any]:
    flight_iata = _normalize_flight_number(flight_number)
    print(f"[DEBUG AVIATIONSTACK SERVICE] Normalized flight_iata='{flight_iata}', date_str='{date_str}'", flush=True)
    if not flight_iata or len(flight_iata) < 3:
        return {
            "ok": False,
            "verified": False,
            "flight_iata": flight_iata or flight_number,
            "message": "Please enter a valid flight number (e.g. GA402, SQ938).",
        }

    api_key = _get_api_key()
    print(f"[DEBUG AVIATIONSTACK SERVICE] API Key present? {'YES (' + api_key[:4] + '...)' if api_key else 'NO (Empty)'}", flush=True)
    if not api_key:
        return {
            "ok": True,
            "verified": False,
            "unconfigured": True,
            "flight_iata": flight_iata,
            "message": f"[NO_API_KEY] Flight number {flight_iata} recorded.",
        }

    # Check Cache first to save Aviationstack API quota
    cached = await get_cached_flight(flight_iata, date_str)
    if cached:
        print(f"[DEBUG AVIATIONSTACK SERVICE] Loaded from cache: {cached}", flush=True)
        return cached

    params: dict[str, Any] = {
        "access_key": api_key,
        "flight_iata": flight_iata,
        "limit": 5,
    }

    try:
        print(f"[DEBUG AVIATIONSTACK SERVICE] Calling Aviationstack API for flight_iata={flight_iata}", flush=True)
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(AVIATIONSTACK_BASE_URL, params=params)
            print(f"[DEBUG AVIATIONSTACK SERVICE] API HTTP status={resp.status_code}", flush=True)

            if resp.status_code != 200:
                print(f"[DEBUG HTTP ERROR] Aviationstack returned HTTP {resp.status_code}: {resp.text}", flush=True)
                logger.warning("Aviationstack API returned HTTP %s", resp.status_code)
                return {
                    "ok": True,
                    "verified": False,
                    "flight_iata": flight_iata,
                    "message": f"[HTTP_{resp.status_code}] Flight number {flight_iata} recorded.",
                }

            payload = resp.json()
            data_list = payload.get("data") or []
            print(f"[DEBUG AVIATIONSTACK SERVICE] API payload items count={len(data_list)}", flush=True)
            
            if not data_list and "flight_date" in params:
                print(f"[DEBUG AVIATIONSTACK SERVICE] Retrying Aviationstack lookup without date filter for flight_iata={flight_iata}", flush=True)
                params_no_date = {"access_key": api_key, "flight_iata": flight_iata, "limit": 5}
                resp_retry = await client.get(AVIATIONSTACK_BASE_URL, params=params_no_date)
                if resp_retry.status_code == 200:
                    data_list = (resp_retry.json().get("data") or [])
                    print(f"[DEBUG AVIATIONSTACK SERVICE] Retry without date payload items count={len(data_list)}", flush=True)

            if not data_list:
                result = {
                    "ok": True,
                    "verified": False,
                    "not_found": True,
                    "flight_iata": flight_iata,
                    "message": f"[NOT_FOUND] Flight {flight_iata} not found in active schedule.",
                }
                await save_cached_flight(flight_iata, date_str, result)
                return result

            match = data_list[0]
            if date_str:
                for item in data_list:
                    if item.get("flight_date") == date_str:
                        match = item
                        break

            dep = match.get("departure") or {}
            arr = match.get("arrival") or {}
            airline = match.get("airline") or {}
            flight_obj = match.get("flight") or {}

            airline_name = airline.get("name") or airline.get("iata") or "Airline"
            dep_airport = dep.get("airport") or dep.get("iata") or "Origin"
            arr_airport = arr.get("airport") or arr.get("iata") or "Ngurah Rai (DPS)"
            dep_iata = dep.get("iata") or ""
            arr_iata = arr.get("iata") or ""
            
            raw_status = str(match.get("flight_status") or "scheduled").lower()
            scheduled_arr = arr.get("scheduled") or arr.get("estimated")
            scheduled_dep = dep.get("scheduled") or dep.get("estimated")
            
            if date_str and match.get("flight_date") != date_str:
                status = "scheduled"
                if scheduled_arr and "T" in str(scheduled_arr):
                    time_part = str(scheduled_arr).split("T", 1)[1]
                    scheduled_arr = f"{date_str}T{time_part}"
                if scheduled_dep and "T" in str(scheduled_dep):
                    dep_time_part = str(scheduled_dep).split("T", 1)[1]
                    scheduled_dep = f"{date_str}T{dep_time_part}"
            else:
                status = raw_status

            arrival_time = str(scheduled_arr).split("T", 1)[1][:5] if scheduled_arr and "T" in str(scheduled_arr) else None
            departure_time = str(scheduled_dep).split("T", 1)[1][:5] if scheduled_dep and "T" in str(scheduled_dep) else None

            delay = arr.get("delay") or 0

            result = {
                "ok": True,
                "verified": True,
                "flight_iata": flight_obj.get("iata") or flight_iata,
                "airline": airline_name,
                "departure_airport": f"{dep_airport}{' (' + dep_iata + ')' if dep_iata else ''}",
                "arrival_airport": f"{arr_airport}{' (' + arr_iata + ')' if arr_iata else ''}",
                "flight_status": status,
                "scheduled_arrival": scheduled_arr,
                "scheduled_departure": scheduled_dep,
                "arrival_time": arrival_time,
                "departure_time": departure_time,
                "delay_minutes": delay,
                "message": f"Verified: {airline_name} {flight_iata} ({dep_iata or dep_airport} → {arr_iata or arr_airport})",
            }
            await save_cached_flight(flight_iata, date_str, result)
            return result
    except Exception as exc:
        print(f"[DEBUG EXCEPTION] Aviationstack lookup error: {exc}", flush=True)
        logger.warning("Error fetching flight info from Aviationstack: %s", exc)
        return {
            "ok": True,
            "verified": False,
            "flight_iata": flight_iata,
            "message": f"[EXCEPTION_{type(exc).__name__}] Flight number {flight_iata} recorded.",
        }
