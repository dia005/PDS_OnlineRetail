"""
scraper.py -- Phase 2, Part 3: the web-scraping component of our data pipeline.

What this module does
---------------------
1. Checks robots.txt BEFORE scraping (ethical scraping).
2. Downloads pages politely (User-Agent, timeout, delay between requests, retries).
3. Parses HTML with BeautifulSoup and CSS selectors.
4. Follows pagination ("next" links) until the last page.
5. Cleans the scraped values (prices -> float, rating words -> numbers).
6. Maps the retail dataset's country names to the scraped country names so the
scraped table can be merged into the main dataset.
7. Saves scraped results to CSV and JSON.

Sources used by the notebook
----------------------------
* https://books.toscrape.com/           (50 paginated pages, built for scraping practice)
* https://www.scrapethissite.com/pages/simple/   (country table, built for scraping practice)

Author
------
Student Name: Diaa Al Ayyoub
Student ID:   202320065
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Optional
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

# We tell every website who we are. An honest User-Agent is part of ethical scraping.
USER_AGENT = "PDS-Phase2-StudentScraper/1.0 (educational project, University of Petra)"
HEADERS = {"User-Agent": USER_AGENT}

# books.toscrape.com stores the star rating as a CSS class word, e.g. "star-rating Three".
RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}

# Safety net: even if the "next" link never disappears, we stop after this many pages.
MAX_PAGES_SAFETY_LIMIT = 100

# The retail data uses its own country spellings. Left side = name in the retail data,
# right side = names the scraped site might use (we try them in order).
# An empty list means "there is no single matching country" (explained in the notebook).
COUNTRY_ALIASES: dict[str, list[str]] = {
    "EIRE": ["Ireland", "Republic of Ireland"],
    "USA": ["United States", "United States of America"],
    "RSA": ["South Africa", "Republic of South Africa"],
    "Korea": ["South Korea", "Korea, South", "Korea, Republic of", "Republic of Korea"],
    "Czech Republic": ["Czechia", "Czech Republic"],
    "Channel Islands": [],        # Jersey + Guernsey, not one country
    "European Community": [],     # a group of countries, not one country
    "Unspecified": [],            # unknown country in the original data
    "West Indies": [],            # a region made of many countries
}


# --------------------------------------------------------------------------- #
# 1. Ethics: robots.txt
# --------------------------------------------------------------------------- #

def robots_decision(robots_text: str, url: str, user_agent: str = USER_AGENT) -> dict:
    """
    Decide from the TEXT of a robots.txt file whether `user_agent` may fetch `url`.

    Keeping this separate from the network call lets us test it with a small
    fake robots.txt (see the test cell in the notebook).

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    parser = RobotFileParser()
    parser.parse(robots_text.splitlines())          # read the rules from text
    return {
        "can_fetch": parser.can_fetch(user_agent, url),
        "crawl_delay": parser.crawl_delay(user_agent),   # seconds, or None
    }


def check_robots(site_url: str, target_url: str,
                user_agent: str = USER_AGENT, timeout: int = 10) -> dict:
    """
    Download <site>/robots.txt and report whether we may fetch `target_url`.

    Conservative rules (when in doubt we do NOT scrape):
      * HTTP 200  -> obey the rules in the file
      * HTTP 404  -> the site publishes no rules, so nothing is disallowed
      * HTTP 401/403, 5xx, or network error -> treated as "not allowed"

    Returns a dict that is easy to show as a table row.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    robots_url = urljoin(site_url, "/robots.txt")
    result = {"site": site_url, "robots_url": robots_url, "target_url": target_url,
            "http_status": None, "can_fetch": False, "crawl_delay": None, "note": ""}
    try:
        response = requests.get(robots_url, headers=HEADERS, timeout=timeout)
    except requests.exceptions.RequestException as exc:
        result["note"] = f"robots.txt could not be fetched ({type(exc).__name__}) -> treated as NOT allowed"
        return result

    result["http_status"] = response.status_code
    if response.status_code == 200:
        decision = robots_decision(response.text, target_url, user_agent)
        result.update(decision)
        result["note"] = "rules read from robots.txt"
    elif response.status_code == 404:
        result["can_fetch"] = True
        result["note"] = "no robots.txt (404): no rules published, we still scrape politely"
    else:
        result["note"] = f"unexpected status {response.status_code} -> treated as NOT allowed"
    return result


# --------------------------------------------------------------------------- #
# 2. Polite downloading
# --------------------------------------------------------------------------- #

def polite_get(url: str, session: Optional[requests.Session] = None, delay: float = 1.0,
            timeout: int = 10, retries: int = 2) -> Optional[requests.Response]:
    """
    Download one page politely and safely.

    * sends our User-Agent
    * uses a timeout so the program never hangs
    * waits `delay` seconds after every request (rate limiting)
    * retries a few times on network errors / 5xx errors
    * returns None for a 404 (page does not exist) or after all retries failed

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    getter = session if session is not None else requests
    for attempt in range(retries + 1):
        try:
            response = getter.get(url, headers=HEADERS, timeout=timeout)
            if response.status_code == 404:
                time.sleep(delay)
                return None                       # normal way for pagination to end
            response.raise_for_status()           # turns 403/429/500... into an exception
            response.encoding = "utf-8"           # both sites we scrape are UTF-8
            time.sleep(delay)                     # RATE LIMIT: be gentle with the server
            return response
        except requests.exceptions.RequestException as exc:
            print(f"  [attempt {attempt + 1}/{retries + 1}] problem with {url}: {type(exc).__name__}")
            time.sleep(delay * (attempt + 1))     # wait a bit longer after each failure
    return None


# --------------------------------------------------------------------------- #
# 3. Parsing (CSS selectors) -- books.toscrape.com
# --------------------------------------------------------------------------- #

def clean_price(text: str) -> Optional[float]:
    """
    Turn a price string such as '£51.77' (or '\u00c2£51.77' if the encoding was
    guessed wrongly) into the float 51.77. Returns None if no number is found.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    match = re.search(r"\d+(?:\.\d+)?", text.replace(",", ""))
    return float(match.group()) if match else None


def parse_book_card(card) -> dict:
    """
    Extract the fields of ONE book from its <article class="product_pod"> tag.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    link = card.select_one("h3 a")                          # <a title="Book title" href="...">
    price_text = card.select_one("p.price_color").get_text(strip=True)
    rating_classes = card.select_one("p.star-rating")["class"]   # ['star-rating', 'Three']
    rating = next((RATING_WORDS[c] for c in rating_classes if c in RATING_WORDS), None)
    availability = card.select_one("p.availability").get_text(strip=True)   # 'In stock'
    return {
        "title": link["title"],
        "price_gbp": clean_price(price_text),
        "rating": rating,
        "in_stock": "in stock" in availability.lower(),
        "product_url": link["href"],       # still relative here; made absolute by the caller
    }


def parse_books_page(html: str, page_url: str) -> tuple[list[dict], Optional[str], int]:
    """
    Parse one listing page.

    Returns (books, next_page_url, skipped_cards):
      * books          -> list of dicts, one per book
      * next_page_url  -> absolute URL of the next page, or None on the last page
      * skipped_cards  -> number of cards we could not parse (broken HTML)

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    soup = BeautifulSoup(html, "html.parser")
    books, skipped = [], 0
    for card in soup.select("article.product_pod"):         # CSS selector: tag.class
        try:
            book = parse_book_card(card)
            book["product_url"] = urljoin(page_url, book["product_url"])
            books.append(book)
        except (AttributeError, KeyError, TypeError):
            skipped += 1                                    # keep going if one card is odd

    next_link = soup.select_one("li.next a")                # exists on every page except the last
    next_url = urljoin(page_url, next_link["href"]) if next_link else None
    return books, next_url, skipped


def scrape_books(start_url: str, max_pages: Optional[int] = None, delay: float = 1.0,
                session: Optional[requests.Session] = None) -> tuple[list[dict], dict]:
    """
    Scrape every listing page by FOLLOWING THE 'next' LINK (pagination).

    The loop stops when:
      * there is no 'next' link (last page)          -> "last page reached"
      * `max_pages` pages have been scraped          -> "max_pages reached"
      * a page cannot be downloaded                  -> "download failed"
      * we are about to revisit a page (loop guard)  -> "loop detected"

    Returns (all_books, stats_dict).

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    limit = max_pages if max_pages is not None else MAX_PAGES_SAFETY_LIMIT
    all_books: list[dict] = []
    visited: set[str] = set()
    url: Optional[str] = start_url
    pages, skipped_total, reason = 0, 0, "last page reached"

    while url:
        if pages >= limit:
            reason = "max_pages reached"
            break
        if url in visited:
            reason = "loop detected"
            break
        visited.add(url)

        response = polite_get(url, session=session, delay=delay)
        if response is None:
            reason = "download failed"
            break

        books, next_url, skipped = parse_books_page(response.text, url)
        for book in books:
            book["page"] = pages + 1                        # remember which page it came from
        all_books.extend(books)
        skipped_total += skipped
        pages += 1
        if pages % 10 == 0:
            print(f"  ... {pages} pages scraped, {len(all_books)} books so far")
        url = next_url                                      # follow the "next" link

    stats = {"pages_scraped": pages, "books_scraped": len(all_books),
            "cards_skipped": skipped_total, "stopped_because": reason}
    return all_books, stats


# --------------------------------------------------------------------------- #
# 4. Parsing (CSS selectors) -- country table
# --------------------------------------------------------------------------- #

def parse_countries(html: str) -> list[dict]:
    """
    Extract name, capital, population and area of every country on the page.

    Each country sits in <div class="col-md-4 country"> and contains
    <h3 class="country-name">, <span class="country-capital">,
    <span class="country-population"> and <span class="country-area">.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    soup = BeautifulSoup(html, "html.parser")
    countries = []
    for block in soup.select("div.country"):
        try:
            countries.append({
                "country": block.select_one("h3.country-name").get_text(strip=True),
                "capital": block.select_one("span.country-capital").get_text(strip=True),
                "population": int(float(block.select_one("span.country-population")
                                        .get_text(strip=True).replace(",", ""))),
                "area_km2": float(block.select_one("span.country-area")
                                .get_text(strip=True).replace(",", "")),
            })
        except (AttributeError, ValueError):
            continue                                        # skip a block that is malformed
    return countries


def scrape_countries(url: str, delay: float = 1.0,
                    session: Optional[requests.Session] = None) -> list[dict]:
    """
    Download the single country page and parse it. Returns [] if the download fails.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    response = polite_get(url, session=session, delay=delay)
    return parse_countries(response.text) if response is not None else []


# --------------------------------------------------------------------------- #
# 5. Linking scraped data to the retail dataset
# --------------------------------------------------------------------------- #

def match_country_names(retail_countries: list[str], scraped_countries: list[str]) -> pd.DataFrame:
    """
    Build a mapping table: retail country name -> scraped country name.

    Rules: (1) use COUNTRY_ALIASES when the retail name is a known special case,
    (2) otherwise compare names ignoring upper/lower case and extra spaces.
    A retail country with no match gets scraped_name = None and matched = False.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    lookup = {name.strip().lower(): name for name in scraped_countries}
    rows = []
    for retail_name in retail_countries:
        candidates = COUNTRY_ALIASES.get(retail_name, [retail_name])
        scraped_name = next((lookup[c.strip().lower()] for c in candidates
                            if c.strip().lower() in lookup), None)
        rows.append({"Country": retail_name, "scraped_name": scraped_name,
                    "matched": scraped_name is not None})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# 6. Storage
# --------------------------------------------------------------------------- #

def save_records(records: list[dict], csv_path: str, json_path: Optional[str] = None) -> pd.DataFrame:
    """
    Save a list of dicts to CSV (and optionally JSON) and return it as a DataFrame.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    df = pd.DataFrame(records)
    os.makedirs(os.path.dirname(csv_path) or ".", exist_ok=True)
    df.to_csv(csv_path, index=False, encoding="utf-8")
    if json_path:
        # indent=2 makes the JSON readable; force_ascii=False keeps characters like £ as they are
        df.to_json(json_path, orient="records", indent=2, force_ascii=False)
    return df


def load_json_records(json_path: str) -> list[dict]:
    """
    Read a JSON file written by save_records back into a list of dicts.

    Student Name: Diaa Al Ayyoub
    Student ID:   202320065
    """
    with open(json_path, "r", encoding="utf-8") as file:
        return json.load(file)
