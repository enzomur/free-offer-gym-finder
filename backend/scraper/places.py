"""Google Places API integration for discovering gyms in Manhattan."""

import os
import logging
from typing import Optional

import httpx

from models import Gym, GymType

logger = logging.getLogger(__name__)

# Manhattan center coordinates
MANHATTAN_LAT = 40.7831
MANHATTAN_LNG = -73.9712
MANHATTAN_RADIUS = 8000  # meters

# Search queries to find fitness establishments
SEARCH_QUERIES = [
    "gym Manhattan NYC",
    "fitness studio Manhattan NYC",
    "yoga studio Manhattan NYC",
    "pilates studio Manhattan NYC",
    "boxing gym Manhattan NYC",
    "crossfit Manhattan NYC",
]


def _classify_gym_type(name: str, types: list[str]) -> GymType:
    """Classify the gym type based on name and Google Places types."""
    name_lower = name.lower()

    if "yoga" in name_lower:
        return GymType.YOGA
    if "pilates" in name_lower:
        return GymType.PILATES
    if "boxing" in name_lower or "box" in name_lower:
        return GymType.BOXING
    if "crossfit" in name_lower or "cross fit" in name_lower:
        return GymType.CROSSFIT
    if "fitness" in name_lower or "studio" in name_lower:
        return GymType.FITNESS_STUDIO
    if "gym" in name_lower:
        return GymType.GYM

    # Check Google Places types
    if "yoga_studio" in types:
        return GymType.YOGA
    if "gym" in types:
        return GymType.GYM

    return GymType.OTHER


def _parse_place_to_gym(place: dict) -> Optional[Gym]:
    """Parse a Google Places API result into a Gym model."""
    try:
        # Get location
        location = place.get("geometry", {}).get("location", {})
        lat = location.get("lat")
        lng = location.get("lng")

        if not lat or not lng:
            return None

        # Get basic info
        place_id = place.get("place_id")
        name = place.get("name")

        if not place_id or not name:
            return None

        # Get address
        address = place.get("formatted_address", place.get("vicinity", ""))

        # Get website (may need Place Details API call)
        website = place.get("website")

        # Get rating
        rating = place.get("rating")
        rating_count = place.get("user_ratings_total")

        # Get phone
        phone = place.get("formatted_phone_number")

        # Classify type
        types = place.get("types", [])
        gym_type = _classify_gym_type(name, types)

        return Gym(
            place_id=place_id,
            name=name,
            address=address,
            website=website,
            lat=lat,
            lng=lng,
            rating=rating,
            rating_count=rating_count,
            gym_type=gym_type,
            phone=phone
        )
    except Exception as e:
        logger.error(f"Error parsing place: {e}")
        return None


async def _fetch_place_details(client: httpx.AsyncClient, place_id: str, api_key: str) -> dict:
    """Fetch additional place details including website."""
    url = "https://maps.googleapis.com/maps/api/place/details/json"
    params = {
        "place_id": place_id,
        "fields": "website,formatted_phone_number",
        "key": api_key
    }

    try:
        response = await client.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if data.get("status") == "OK":
            return data.get("result", {})
    except Exception as e:
        logger.error(f"Error fetching place details for {place_id}: {e}")

    return {}


async def _search_with_query(
    client: httpx.AsyncClient,
    query: str,
    api_key: str,
    seen_place_ids: set[str]
) -> list[Gym]:
    """Search for gyms with a specific query."""
    gyms = []
    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"

    params = {
        "query": query,
        "location": f"{MANHATTAN_LAT},{MANHATTAN_LNG}",
        "radius": MANHATTAN_RADIUS,
        "key": api_key
    }

    page_count = 0
    max_pages = 3  # Google returns max 60 results (20 per page)

    while page_count < max_pages:
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

            status = data.get("status")
            if status not in ("OK", "ZERO_RESULTS"):
                logger.error(f"Places API error: {status} - {data.get('error_message', '')}")
                break

            results = data.get("results", [])

            for place in results:
                place_id = place.get("place_id")
                if place_id and place_id not in seen_place_ids:
                    seen_place_ids.add(place_id)
                    gym = _parse_place_to_gym(place)
                    if gym:
                        gyms.append(gym)

            # Check for more pages
            next_page_token = data.get("next_page_token")
            if not next_page_token:
                break

            # Google requires a short delay before using next_page_token
            import asyncio
            await asyncio.sleep(2)

            params = {"pagetoken": next_page_token, "key": api_key}
            page_count += 1

        except Exception as e:
            logger.error(f"Error searching with query '{query}': {e}")
            break

    return gyms


async def search_gyms_in_manhattan(api_key: Optional[str] = None) -> list[Gym]:
    """
    Search for gyms in Manhattan using Google Places API.

    Args:
        api_key: Google Places API key. If not provided, reads from GOOGLE_PLACES_API_KEY env var.

    Returns:
        List of Gym objects found in Manhattan.
    """
    if not api_key:
        api_key = os.getenv("GOOGLE_PLACES_API_KEY")

    if not api_key:
        raise ValueError("Google Places API key is required")

    all_gyms = []
    seen_place_ids: set[str] = set()

    async with httpx.AsyncClient(timeout=30.0) as client:
        # Search with each query
        for query in SEARCH_QUERIES:
            logger.info(f"Searching: {query}")
            gyms = await _search_with_query(client, query, api_key, seen_place_ids)
            all_gyms.extend(gyms)
            logger.info(f"Found {len(gyms)} new gyms")

        # Fetch website details for gyms without websites
        gyms_needing_details = [g for g in all_gyms if not g.website]
        logger.info(f"Fetching details for {len(gyms_needing_details)} gyms without websites")

        for gym in gyms_needing_details:
            details = await _fetch_place_details(client, gym.place_id, api_key)
            if details.get("website"):
                gym.website = details["website"]
            if details.get("formatted_phone_number"):
                gym.phone = details["formatted_phone_number"]

    logger.info(f"Total unique gyms found: {len(all_gyms)}")
    return all_gyms
