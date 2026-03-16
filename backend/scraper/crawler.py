"""Playwright-based async website crawler for gym websites."""

import asyncio
import logging
import re
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from robotexclusionrulesparser import RobotExclusionRulesParser

from models import CrawlResult

logger = logging.getLogger(__name__)

# Semaphore for limiting concurrent crawls
MAX_CONCURRENT_CRAWLS = 5
crawl_semaphore = asyncio.Semaphore(MAX_CONCURRENT_CRAWLS)

# Rate limiting per domain
domain_last_request: dict[str, float] = {}
RATE_LIMIT_SECONDS = 1.0

# Paths that likely contain pricing/trial information
INTERESTING_PATHS = [
    "/pricing",
    "/prices",
    "/plans",
    "/membership",
    "/memberships",
    "/trial",
    "/free-trial",
    "/freetrial",
    "/first-class",
    "/first-time",
    "/intro",
    "/intro-offer",
    "/classes",
    "/schedule",
    "/new-members",
    "/new-students",
    "/specials",
    "/offers",
    "/promotions",
    "/deals",
    "/getting-started",
    "/start",
    "/join",
    "/signup",
    "/sign-up",
]


async def _check_robots_txt(client: httpx.AsyncClient, base_url: str) -> RobotExclusionRulesParser:
    """Check robots.txt for crawling permissions."""
    parser = RobotExclusionRulesParser()

    try:
        robots_url = urljoin(base_url, "/robots.txt")
        response = await client.get(robots_url, timeout=5.0)

        if response.status_code == 200:
            parser.parse(response.text)
    except Exception as e:
        logger.debug(f"Could not fetch robots.txt for {base_url}: {e}")

    return parser


async def _rate_limit(domain: str):
    """Implement per-domain rate limiting."""
    now = asyncio.get_event_loop().time()
    last_request = domain_last_request.get(domain, 0)
    wait_time = RATE_LIMIT_SECONDS - (now - last_request)

    if wait_time > 0:
        await asyncio.sleep(wait_time)

    domain_last_request[domain] = asyncio.get_event_loop().time()


def _extract_text_from_html(html: str) -> str:
    """Extract readable text from HTML content."""
    soup = BeautifulSoup(html, "html.parser")

    # Remove script and style elements
    for element in soup(["script", "style", "nav", "footer", "header"]):
        element.decompose()

    # Get text
    text = soup.get_text(separator=" ", strip=True)

    # Clean up whitespace
    text = re.sub(r"\s+", " ", text)

    return text


def _find_interesting_links(html: str, base_url: str) -> list[str]:
    """Find links to pages that might contain trial/pricing info."""
    soup = BeautifulSoup(html, "html.parser")
    links = set()

    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"]

        # Make absolute URL
        full_url = urljoin(base_url, href)
        parsed = urlparse(full_url)

        # Only same domain
        base_parsed = urlparse(base_url)
        if parsed.netloc != base_parsed.netloc:
            continue

        # Check if path matches interesting patterns
        path = parsed.path.lower()
        for interesting in INTERESTING_PATHS:
            if interesting in path:
                links.add(full_url.split("?")[0].split("#")[0])  # Remove query and fragment
                break

        # Also check link text
        link_text = a_tag.get_text(strip=True).lower()
        keywords = ["pricing", "price", "trial", "free", "first", "intro", "membership", "join", "class"]
        if any(kw in link_text for kw in keywords):
            links.add(full_url.split("?")[0].split("#")[0])

    return list(links)[:10]  # Limit to 10 links


async def _crawl_with_httpx(url: str, robots_parser: RobotExclusionRulesParser) -> tuple[str, list[str]]:
    """Crawl a page using httpx (fallback method)."""
    async with httpx.AsyncClient(
        timeout=10.0,
        follow_redirects=True,
        headers={"User-Agent": "NYCGymFinderBot/1.0 (educational project)"}
    ) as client:
        domain = urlparse(url).netloc
        await _rate_limit(domain)

        # Check robots.txt
        if not robots_parser.is_allowed("*", url):
            logger.info(f"Robots.txt disallows: {url}")
            return "", []

        response = await client.get(url)
        response.raise_for_status()

        html = response.text
        text = _extract_text_from_html(html)
        links = _find_interesting_links(html, url)

        return text, links


async def _crawl_with_playwright(url: str, robots_parser: RobotExclusionRulesParser) -> tuple[str, list[str]]:
    """Crawl a page using Playwright for JavaScript-rendered content."""
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.warning("Playwright not available, falling back to httpx")
        return await _crawl_with_httpx(url, robots_parser)

    domain = urlparse(url).netloc
    await _rate_limit(domain)

    # Check robots.txt
    if not robots_parser.is_allowed("*", url):
        logger.info(f"Robots.txt disallows: {url}")
        return "", []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)

        try:
            context = await browser.new_context(
                user_agent="NYCGymFinderBot/1.0 (educational project)"
            )
            page = await context.new_page()

            # Navigate with timeout
            await page.goto(url, timeout=10000, wait_until="domcontentloaded")

            # Wait a bit for dynamic content
            await page.wait_for_timeout(2000)

            # Get HTML content
            html = await page.content()
            text = _extract_text_from_html(html)
            links = _find_interesting_links(html, url)

            return text, links

        finally:
            await browser.close()


async def crawl_gym_website(
    place_id: str,
    website_url: str,
    use_playwright: bool = True
) -> CrawlResult:
    """
    Crawl a gym's website to extract text content.

    Args:
        place_id: The Google Places ID of the gym
        website_url: The URL of the gym's website
        use_playwright: Whether to use Playwright (True) or httpx (False)

    Returns:
        CrawlResult with extracted text content
    """
    async with crawl_semaphore:
        try:
            # Normalize URL
            if not website_url.startswith(("http://", "https://")):
                website_url = f"https://{website_url}"

            parsed = urlparse(website_url)
            base_url = f"{parsed.scheme}://{parsed.netloc}"

            logger.info(f"Crawling {website_url} for {place_id}")

            # Check robots.txt
            async with httpx.AsyncClient(timeout=5.0) as client:
                robots_parser = await _check_robots_txt(client, base_url)

            # Choose crawling method
            crawl_func = _crawl_with_playwright if use_playwright else _crawl_with_httpx

            # Crawl homepage
            all_text = []
            pages_crawled = 0

            try:
                text, links = await crawl_func(website_url, robots_parser)
                if text:
                    all_text.append(text)
                    pages_crawled += 1
            except Exception as e:
                logger.warning(f"Error crawling homepage {website_url}: {e}")
                # Try fallback if Playwright fails
                if use_playwright:
                    try:
                        text, links = await _crawl_with_httpx(website_url, robots_parser)
                        if text:
                            all_text.append(text)
                            pages_crawled += 1
                    except Exception as e2:
                        logger.error(f"Fallback also failed for {website_url}: {e2}")
                        return CrawlResult(
                            place_id=place_id,
                            url=website_url,
                            success=False,
                            error=str(e)
                        )

            # Crawl interesting subpages
            crawled_urls = {website_url}

            for link in links[:5]:  # Limit to 5 subpages
                if link in crawled_urls:
                    continue

                crawled_urls.add(link)

                try:
                    text, _ = await crawl_func(link, robots_parser)
                    if text:
                        all_text.append(text)
                        pages_crawled += 1
                except Exception as e:
                    logger.debug(f"Error crawling subpage {link}: {e}")
                    continue

            combined_text = "\n\n".join(all_text)

            return CrawlResult(
                place_id=place_id,
                url=website_url,
                success=True,
                pages_crawled=pages_crawled,
                text_content=combined_text[:100000]  # Limit text size
            )

        except Exception as e:
            logger.error(f"Error crawling {website_url}: {e}")
            return CrawlResult(
                place_id=place_id,
                url=website_url,
                success=False,
                error=str(e)
            )
