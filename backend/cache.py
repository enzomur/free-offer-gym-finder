"""SQLite cache layer for gym data."""

import os
import logging
from datetime import datetime, timedelta
from typing import Optional

import aiosqlite

from models import GymWithOffer, Confidence, GymType

logger = logging.getLogger(__name__)

# Default cache settings
DEFAULT_DB_PATH = "./gyms.db"
DEFAULT_TTL_DAYS = 7


class GymCache:
    """SQLite-based cache for gym data."""

    def __init__(self, db_path: Optional[str] = None, ttl_days: Optional[int] = None):
        self.db_path = db_path or os.getenv("DATABASE_PATH", DEFAULT_DB_PATH)
        self.ttl_days = ttl_days or int(os.getenv("CACHE_TTL_DAYS", DEFAULT_TTL_DAYS))
        self._initialized = False

    async def _ensure_initialized(self):
        """Ensure the database schema is created."""
        if self._initialized:
            return

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS gyms (
                    place_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    address TEXT,
                    website TEXT,
                    lat REAL NOT NULL,
                    lng REAL NOT NULL,
                    rating REAL,
                    rating_count INTEGER,
                    gym_type TEXT,
                    phone TEXT,
                    has_free_offer INTEGER DEFAULT 0,
                    confidence TEXT DEFAULT 'none',
                    matched_snippet TEXT,
                    last_scraped TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_gyms_has_free_offer
                ON gyms(has_free_offer)
            """)

            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_gyms_last_scraped
                ON gyms(last_scraped)
            """)

            await db.commit()

        self._initialized = True
        logger.info(f"Database initialized at {self.db_path}")

    async def get_all_gyms(self) -> list[GymWithOffer]:
        """Get all gyms from cache."""
        await self._ensure_initialized()

        gyms = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM gyms ORDER BY name") as cursor:
                async for row in cursor:
                    gym = self._row_to_gym(row)
                    if gym:
                        gyms.append(gym)

        return gyms

    async def get_gym(self, place_id: str) -> Optional[GymWithOffer]:
        """Get a single gym by place_id."""
        await self._ensure_initialized()

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM gyms WHERE place_id = ?",
                (place_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    return self._row_to_gym(row)

        return None

    async def upsert_gym(self, gym: GymWithOffer) -> None:
        """Insert or update a gym in the cache."""
        await self._ensure_initialized()

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO gyms (
                    place_id, name, address, website, lat, lng,
                    rating, rating_count, gym_type, phone,
                    has_free_offer, confidence, matched_snippet,
                    last_scraped, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(place_id) DO UPDATE SET
                    name = excluded.name,
                    address = excluded.address,
                    website = excluded.website,
                    lat = excluded.lat,
                    lng = excluded.lng,
                    rating = excluded.rating,
                    rating_count = excluded.rating_count,
                    gym_type = excluded.gym_type,
                    phone = excluded.phone,
                    has_free_offer = excluded.has_free_offer,
                    confidence = excluded.confidence,
                    matched_snippet = excluded.matched_snippet,
                    last_scraped = excluded.last_scraped,
                    updated_at = excluded.updated_at
            """, (
                gym.place_id,
                gym.name,
                gym.address,
                gym.website,
                gym.lat,
                gym.lng,
                gym.rating,
                gym.rating_count,
                gym.gym_type.value if gym.gym_type else None,
                gym.phone,
                1 if gym.has_free_offer else 0,
                gym.confidence.value if gym.confidence else "none",
                gym.matched_snippet,
                gym.last_scraped.isoformat() if gym.last_scraped else None,
                datetime.utcnow().isoformat()
            ))
            await db.commit()

    async def get_stale_gyms(self) -> list[GymWithOffer]:
        """Get gyms that need to be re-scraped (older than TTL)."""
        await self._ensure_initialized()

        cutoff = datetime.utcnow() - timedelta(days=self.ttl_days)
        cutoff_str = cutoff.isoformat()

        gyms = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM gyms
                WHERE last_scraped IS NULL OR last_scraped < ?
                ORDER BY last_scraped ASC NULLS FIRST
            """, (cutoff_str,)) as cursor:
                async for row in cursor:
                    gym = self._row_to_gym(row)
                    if gym:
                        gyms.append(gym)

        return gyms

    async def get_gyms_with_offers(self) -> list[GymWithOffer]:
        """Get only gyms that have free offers."""
        await self._ensure_initialized()

        gyms = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM gyms
                WHERE has_free_offer = 1
                ORDER BY
                    CASE confidence
                        WHEN 'high' THEN 1
                        WHEN 'medium' THEN 2
                        WHEN 'low' THEN 3
                        ELSE 4
                    END,
                    rating DESC NULLS LAST
            """) as cursor:
                async for row in cursor:
                    gym = self._row_to_gym(row)
                    if gym:
                        gyms.append(gym)

        return gyms

    async def get_stats(self) -> dict:
        """Get cache statistics."""
        await self._ensure_initialized()

        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COUNT(*) FROM gyms") as cursor:
                row = await cursor.fetchone()
                total = row[0] if row else 0

            async with db.execute("SELECT COUNT(*) FROM gyms WHERE has_free_offer = 1") as cursor:
                row = await cursor.fetchone()
                with_offers = row[0] if row else 0

            async with db.execute("SELECT MAX(last_scraped) FROM gyms") as cursor:
                row = await cursor.fetchone()
                last_refresh = row[0] if row and row[0] else None

        return {
            "total": total,
            "with_offers": with_offers,
            "last_refresh": last_refresh
        }

    async def clear(self) -> None:
        """Clear all cached data."""
        await self._ensure_initialized()

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM gyms")
            await db.commit()

        logger.info("Cache cleared")

    def _row_to_gym(self, row: aiosqlite.Row) -> Optional[GymWithOffer]:
        """Convert a database row to a GymWithOffer object."""
        try:
            last_scraped = None
            if row["last_scraped"]:
                try:
                    last_scraped = datetime.fromisoformat(row["last_scraped"])
                except ValueError:
                    pass

            gym_type = GymType.OTHER
            if row["gym_type"]:
                try:
                    gym_type = GymType(row["gym_type"])
                except ValueError:
                    pass

            confidence = Confidence.NONE
            if row["confidence"]:
                try:
                    confidence = Confidence(row["confidence"])
                except ValueError:
                    pass

            return GymWithOffer(
                place_id=row["place_id"],
                name=row["name"],
                address=row["address"] or "",
                website=row["website"],
                lat=row["lat"],
                lng=row["lng"],
                rating=row["rating"],
                rating_count=row["rating_count"],
                gym_type=gym_type,
                phone=row["phone"],
                has_free_offer=bool(row["has_free_offer"]),
                confidence=confidence,
                matched_snippet=row["matched_snippet"],
                last_scraped=last_scraped
            )
        except Exception as e:
            logger.error(f"Error converting row to GymWithOffer: {e}")
            return None


# Global cache instance
cache = GymCache()
