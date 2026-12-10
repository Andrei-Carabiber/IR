"""Polite HTTP fetching shared by all site crawlers.

- obeys robots.txt (including Crawl-delay) for every host
- waits between requests to the same host
- caches raw pages on disk, so parsers can be re-run without re-downloading
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

log = logging.getLogger("crawler")

USER_AGENT = "CarRentalSearchBot/1.0 (university information retrieval course project)"
DEFAULT_DELAY = 1.5  # seconds between two requests to the same host
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"


class Fetcher:
    def __init__(self, cache_dir: Path = CACHE_DIR, delay: float = DEFAULT_DELAY, refresh: bool = False):
        self.cache_dir = cache_dir
        self.delay = delay
        self.refresh = refresh
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_request: dict[str, float] = {}

    # -- robots.txt ---------------------------------------------------------

    def _robots_for(self, host: str) -> RobotFileParser | None:
        if host not in self._robots:
            parser: RobotFileParser | None = RobotFileParser()
            try:
                response = self.session.get(f"https://{host}/robots.txt", timeout=30)
                if response.ok and "<html" not in response.text[:200].lower():
                    parser.parse(response.text.splitlines())
                else:
                    parser = None  # no usable robots.txt: nothing is disallowed
            except requests.RequestException:
                parser = None
            self._robots[host] = parser
        return self._robots[host]

    def allowed(self, url: str) -> bool:
        robots = self._robots_for(urlsplit(url).netloc)
        return robots is None or robots.can_fetch(USER_AGENT, url)

    def _host_delay(self, host: str) -> float:
        robots = self._robots_for(host)
        crawl_delay = robots.crawl_delay(USER_AGENT) if robots else None
        return max(self.delay, float(crawl_delay or 0))

    # -- fetching -----------------------------------------------------------

    def _cache_path(self, url: str) -> Path:
        host = urlsplit(url).netloc
        return self.cache_dir / host / (hashlib.sha1(url.encode()).hexdigest() + ".html")

    def get(self, url: str) -> str | None:
        """Return the body of `url`, or None if it is disallowed or fails."""
        path = self._cache_path(url)
        if path.exists() and not self.refresh:
            return path.read_text(encoding="utf-8")

        if not self.allowed(url):
            log.warning("robots.txt disallows %s", url)
            return None

        host = urlsplit(url).netloc
        for attempt in range(3):
            wait = self._last_request.get(host, 0) + self._host_delay(host) - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                response = self.session.get(url, timeout=60)
                self._last_request[host] = time.monotonic()
            except requests.RequestException as error:
                self._last_request[host] = time.monotonic()
                log.warning("attempt %d failed for %s: %s", attempt + 1, url, error)
                continue
            if response.status_code == 200:
                response.encoding = response.encoding or "utf-8"
                if "charset" not in response.headers.get("content-type", "").lower():
                    response.encoding = response.apparent_encoding or "utf-8"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(response.text, encoding="utf-8")
                return response.text
            if response.status_code in (429, 500, 502, 503, 504):
                log.warning("HTTP %d for %s, retrying", response.status_code, url)
                time.sleep(10 * (attempt + 1))
                continue
            log.warning("HTTP %d for %s", response.status_code, url)
            return None
        return None

    def sitemap_urls(self, sitemap_url: str) -> list[str]:
        """All <loc> entries of a sitemap (not followed recursively)."""
        xml = self.get(sitemap_url)
        if not xml:
            return []
        return [loc.replace("&amp;", "&").strip() for loc in re.findall(r"<loc>\s*([^<]+)</loc>", xml)]
