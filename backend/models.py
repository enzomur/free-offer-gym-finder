"""Pydantic models for the gym finder application."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class GymType(str, Enum):
    """Types of fitness establishments."""
    GYM = "gym"
    YOGA = "yoga"
    PILATES = "pilates"
    BOXING = "boxing"
    CROSSFIT = "crossfit"
    FITNESS_STUDIO = "fitness_studio"
    OTHER = "other"


class Confidence(str, Enum):
    """Confidence level for free offer detection."""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class Gym(BaseModel):
    """Gym data from Google Places API."""
    place_id: str
    name: str
    address: str
    website: Optional[str] = None
    lat: float
    lng: float
    rating: Optional[float] = None
    rating_count: Optional[int] = None
    gym_type: GymType = GymType.OTHER
    phone: Optional[str] = None


class CrawlResult(BaseModel):
    """Result from crawling a gym's website."""
    place_id: str
    url: str
    success: bool
    pages_crawled: int = 0
    text_content: str = ""
    error: Optional[str] = None
    crawled_at: datetime = Field(default_factory=datetime.utcnow)


class DetectionResult(BaseModel):
    """Result from free offer detection."""
    has_free_offer: bool = False
    confidence: Confidence = Confidence.NONE
    matched_patterns: list[str] = Field(default_factory=list)
    matched_snippet: Optional[str] = None


class GymWithOffer(BaseModel):
    """Combined gym data with free offer detection results."""
    place_id: str
    name: str
    address: str
    website: Optional[str] = None
    lat: float
    lng: float
    rating: Optional[float] = None
    rating_count: Optional[int] = None
    gym_type: GymType = GymType.OTHER
    phone: Optional[str] = None
    has_free_offer: bool = False
    confidence: Confidence = Confidence.NONE
    matched_snippet: Optional[str] = None
    last_scraped: Optional[datetime] = None

    @classmethod
    def from_gym_and_detection(
        cls,
        gym: Gym,
        detection: Optional[DetectionResult] = None,
        last_scraped: Optional[datetime] = None
    ) -> "GymWithOffer":
        """Create a GymWithOffer from a Gym and DetectionResult."""
        return cls(
            place_id=gym.place_id,
            name=gym.name,
            address=gym.address,
            website=gym.website,
            lat=gym.lat,
            lng=gym.lng,
            rating=gym.rating,
            rating_count=gym.rating_count,
            gym_type=gym.gym_type,
            phone=gym.phone,
            has_free_offer=detection.has_free_offer if detection else False,
            confidence=detection.confidence if detection else Confidence.NONE,
            matched_snippet=detection.matched_snippet if detection else None,
            last_scraped=last_scraped
        )


class ScrapeStatus(BaseModel):
    """Status of an ongoing scrape job."""
    job_id: str
    status: str  # "running", "completed", "failed"
    total_gyms: int = 0
    processed: int = 0
    with_offers: int = 0
    errors: int = 0
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    @property
    def progress_percent(self) -> float:
        """Calculate progress percentage."""
        if self.total_gyms == 0:
            return 0.0
        return (self.processed / self.total_gyms) * 100


class GymListResponse(BaseModel):
    """Response for gym list endpoint."""
    gyms: list[GymWithOffer]
    total: int
    with_offers: int
    last_refresh: Optional[datetime] = None
