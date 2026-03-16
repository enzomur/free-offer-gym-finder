"""FastAPI backend for the Manhattan Free Gym Finder."""

import asyncio
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from models import (
    GymWithOffer, GymListResponse, ScrapeStatus, Confidence
)
from cache import cache
from scraper.places import search_gyms_in_manhattan
from scraper.crawler import crawl_gym_website
from scraper.detector import detect_free_offer

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Rate limiter
limiter = Limiter(key_func=get_remote_address)

# Store for scrape job status
scrape_jobs: dict[str, ScrapeStatus] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    # Startup
    logger.info("Starting up...")
    yield
    # Shutdown
    logger.info("Shutting down...")


# Create FastAPI app
app = FastAPI(
    title="Manhattan Free Gym Finder API",
    description="API for discovering gyms in Manhattan with free first class offers",
    version="1.0.0",
    lifespan=lifespan
)

# Add rate limit handler
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5500",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/gyms", response_model=GymListResponse)
@limiter.limit("60/minute")
async def get_gyms(
    request: Request,
    free_only: bool = False,
    gym_type: Optional[str] = None,
    min_rating: Optional[float] = None
):
    """
    Get all cached gyms with optional filtering.

    - **free_only**: Only return gyms with detected free offers
    - **gym_type**: Filter by gym type (gym, yoga, pilates, boxing, crossfit, fitness_studio)
    - **min_rating**: Minimum Google rating (0-5)
    """
    try:
        if free_only:
            gyms = await cache.get_gyms_with_offers()
        else:
            gyms = await cache.get_all_gyms()

        # Apply filters
        if gym_type:
            gyms = [g for g in gyms if g.gym_type.value == gym_type]

        if min_rating is not None:
            gyms = [g for g in gyms if g.rating and g.rating >= min_rating]

        stats = await cache.get_stats()

        return GymListResponse(
            gyms=gyms,
            total=len(gyms),
            with_offers=sum(1 for g in gyms if g.has_free_offer),
            last_refresh=datetime.fromisoformat(stats["last_refresh"]) if stats["last_refresh"] else None
        )

    except Exception as e:
        logger.error(f"Error getting gyms: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/gyms/{place_id}", response_model=GymWithOffer)
@limiter.limit("60/minute")
async def get_gym(request: Request, place_id: str):
    """Get details for a single gym."""
    try:
        gym = await cache.get_gym(place_id)
        if not gym:
            raise HTTPException(status_code=404, detail="Gym not found")
        return gym
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting gym {place_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/refresh")
@limiter.limit("5/minute")
async def refresh_gyms(request: Request, background_tasks: BackgroundTasks):
    """
    Trigger a background refresh of gym data.

    This will:
    1. Search Google Places for gyms in Manhattan
    2. Crawl each gym's website
    3. Detect free class offers
    4. Update the cache
    """
    # Check if a job is already running
    for job_id, job in scrape_jobs.items():
        if job.status == "running":
            return {"job_id": job_id, "message": "A refresh job is already running"}

    # Create new job
    job_id = str(uuid.uuid4())[:8]
    job = ScrapeStatus(
        job_id=job_id,
        status="running",
        started_at=datetime.utcnow()
    )
    scrape_jobs[job_id] = job

    # Start background task
    background_tasks.add_task(run_scrape_job, job_id)

    return {"job_id": job_id, "message": "Refresh started"}


@app.get("/api/status/{job_id}", response_model=ScrapeStatus)
@limiter.limit("60/minute")
async def get_scrape_status(request: Request, job_id: str):
    """Get the status of a scrape job."""
    if job_id not in scrape_jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return scrape_jobs[job_id]


@app.get("/api/status")
@limiter.limit("60/minute")
async def get_latest_status(request: Request):
    """Get the status of the most recent scrape job."""
    if not scrape_jobs:
        return {"status": "idle", "message": "No scrape jobs have been run"}

    # Find most recent job
    latest_job = max(
        scrape_jobs.values(),
        key=lambda j: j.started_at or datetime.min
    )
    return latest_job


async def run_scrape_job(job_id: str):
    """Background task to scrape gyms."""
    job = scrape_jobs[job_id]

    try:
        api_key = os.getenv("GOOGLE_PLACES_API_KEY")
        if not api_key:
            job.status = "failed"
            job.error_message = "GOOGLE_PLACES_API_KEY not configured"
            job.completed_at = datetime.utcnow()
            return

        # Step 1: Search for gyms
        logger.info("Searching for gyms in Manhattan...")
        gyms = await search_gyms_in_manhattan(api_key)
        job.total_gyms = len(gyms)
        logger.info(f"Found {len(gyms)} gyms")

        # Step 2: Crawl and detect
        for i, gym in enumerate(gyms):
            try:
                gym_with_offer = GymWithOffer(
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
                    has_free_offer=False,
                    confidence=Confidence.NONE,
                    last_scraped=datetime.utcnow()
                )

                # Crawl website if available
                if gym.website:
                    logger.info(f"Crawling {gym.name} ({i+1}/{len(gyms)})")

                    crawl_result = await crawl_gym_website(
                        gym.place_id,
                        gym.website,
                        use_playwright=True
                    )

                    if crawl_result.success and crawl_result.text_content:
                        # Detect free offers
                        detection = detect_free_offer(crawl_result.text_content)

                        gym_with_offer.has_free_offer = detection.has_free_offer
                        gym_with_offer.confidence = detection.confidence
                        gym_with_offer.matched_snippet = detection.matched_snippet

                        if detection.has_free_offer:
                            job.with_offers += 1
                            logger.info(f"  -> Found free offer! ({detection.confidence.value})")

                # Save to cache
                await cache.upsert_gym(gym_with_offer)
                job.processed += 1

            except Exception as e:
                logger.error(f"Error processing gym {gym.name}: {e}")
                job.errors += 1

            # Small delay to avoid overwhelming
            await asyncio.sleep(0.5)

        job.status = "completed"
        job.completed_at = datetime.utcnow()
        logger.info(f"Scrape completed: {job.processed} processed, {job.with_offers} with offers, {job.errors} errors")

    except Exception as e:
        logger.error(f"Scrape job failed: {e}")
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "name": "Manhattan Free Gym Finder API",
        "version": "1.0.0",
        "docs": "/docs",
        "endpoints": {
            "GET /api/gyms": "List all gyms",
            "GET /api/gyms/{place_id}": "Get single gym",
            "POST /api/refresh": "Trigger refresh",
            "GET /api/status": "Get scrape status"
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
