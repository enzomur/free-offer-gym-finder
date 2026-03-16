"""Scraper package for gym discovery and analysis."""

from .places import search_gyms_in_manhattan
from .crawler import crawl_gym_website
from .detector import detect_free_offer

__all__ = ["search_gyms_in_manhattan", "crawl_gym_website", "detect_free_offer"]
