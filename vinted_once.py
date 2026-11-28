import json
import os
import random
import time
from pathlib import Path

import requests

DOMAIN = "www.vinted.fr"

SEARCHES = [
    {"search_text": "nike tech running", "price_to": 60},
    {"search_text": "nike tech fleece jogging", "price_to": 60},
    {"search_text": "nike tech pack running", "price_to": 60},
]

EXCLUDE_WORDS = ["enfant", "kids", "junior", "lot de", "replica", "fake", "cherche"]

SIZES = []

PER_PAGE = 20
SEEN_FILE = Path("seen_ids.json")

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fr-FR,fr;q=0.9",
}


def new_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    s.get(f"https://{DOMAIN}/", timeout=15)
    return s


def load_seen() -> set:
    if SEEN_FILE.exists():
        try:
            return set(json.loads(SEEN_FILE.read_text()))
        except Exception:
            pass
    return set()


def save_seen(seen: set) -> None:
    SEEN_FILE.write_text(json.dumps(list(seen)[-5000:]))


def fetch_items(session: requests.Session, search: dict) -> list:
    params = {
        "search_text": search["search_text"],
        "order": "newest_first",
        "per_page": PER_PAGE,
        "page": 1,
    }
    if "price_to" in search:
        params["price_to"] = search["price_to"]

    r = session.get(f"https://{DOMAIN}/api/v2/catalog/items", params=params, timeout=15)
    if r.status_code in (401, 403):
        raise PermissionError("Session expirée")
    r.raise_for_status()
    return r.json().get("items", [])


def get_price(item: dict) -> str:
    p = item.get("price")
    if isinstance(p, dict):
        return f'{p.get("amount")} {p.get("currency_code", "EUR")}'
    return f"{p} {item.get('currency', 'EUR')}"


def matches(item: dict) -> bool:
    title = (item.get("title") or "").lower()
    if "nike" not in (item.get("brand_title") or title).lower() and "nike" not in title:
        return False
    if any(w in title for w in EXCLUDE_WORDS):
        return False
    if SIZES and item.get("size_title") not in SIZES:
        return False
    return True


def notify(item: dict) -> None:
    if not DISCORD_WEBHOOK_URL:
        print(f"{item.get('title')} | {get_price(item)} | {item.get('url')}\n")
        return

    photo = item.get("photo") or {}
    embed = {
        "title": (item.get("title") or "Nouvelle annonce")[:256],
        "url": item.get("url"),
        "color": 0x09B1BA,
        "fields": [
            {"name": "Prix", "value": get_price(item), "inline": True},
            {"name": "Taille", "value": str(item.get("size_title") or "?"), "inline": True},
            {"name": "État", "value": str(item.get("status") or "?"), "inline": True},
        ],
    }
    if photo.get("url"):
        embed["image"] = {"url": photo["url"]}

    r = requests.post(
        DISCORD_WEBHOOK_URL,
        json={"username": "Vinted Nike Tech", "embeds": [embed]},
        timeout=15,
    )
    if r.status_code == 429:
        time.sleep(float(r.json().get("retry_after", 2)))
        requests.post(DISCORD_WEBHOOK_URL, json={"embeds": [embed]}, timeout=15)
    else:
        time.sleep(0.5)


def main() -> None:
    first_run = not SEEN_FILE.exists()
    seen = load_seen()
    session = new_session()
    blocked = 0

    for search in SEARCHES:
        try:
            items = fetch_items(session, search)
        except PermissionError:
            try:
                session = new_session()
                items = fetch_items(session, search)
            except Exception as e:
                print(f"[bloqué] {search['search_text']}: {e}")
                blocked += 1
                continue
        except Exception as e:
            print(f"[erreur] {search['search_text']}: {e}")
            blocked += 1
            continue

        for item in reversed(items):
            iid = item.get("id")
            if iid in seen:
                continue
            seen.add(iid)
            if not first_run and matches(item):
                notify(item)

        time.sleep(random.uniform(2, 5))

    save_seen(seen)
    print(f"Terminé. {len(seen)} annonces mémorisées, {blocked} recherche(s) en erreur.")
    if blocked == len(SEARCHES):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
