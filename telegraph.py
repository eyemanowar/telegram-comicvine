import requests
from database_helper import sort_key
from dotenv import load_dotenv
import json
import logging
import math
import os
import time

load_dotenv('keys.env')
TELEGRAPH_API_KEY = os.getenv('TELEGRAPH_API_KEY')

# Telegraph accepts 64 KB per page; the rest is a safety margin.
PAGE_LIMIT = 60 * 1024

logger = logging.getLogger(__name__)


def section_nodes(name, comics):
    return [{"tag": "b", "children": [name]}] + [node for _, nodes in comics for node in nodes]


def content_size(content):
    return len(json.dumps(content))


def split_evenly(name, comics, limit=PAGE_LIMIT):
    """Split comics, in order, into the fewest similar-sized groups that each fit on a page."""
    sizes = [content_size(nodes) for _, nodes in comics]
    total = sum(sizes)
    groups = [comics]
    for count in range(max(1, math.ceil(total / limit)), len(comics) + 1):
        groups = [[] for _ in range(count)]
        position = 0
        for comic, size in zip(comics, sizes):
            groups[int((position + size / 2) * count / total)].append(comic)
            position += size
        groups = [group for group in groups if group]
        if all(content_size(section_nodes(name, group)) <= limit for group in groups):
            break
    return groups


def build_pages(sections, limit=PAGE_LIMIT):
    """Turn digest sections into (label, content) pages.

    Everything goes on one page if it fits. Otherwise each section gets its own page,
    and a section that is still too big is split into parts.
    """
    if not sections:
        return []
    everything = [node for name, comics in sections for node in section_nodes(name, comics)]
    if content_size(everything) <= limit:
        return [(' + '.join(name for name, _ in sections), everything)]

    pages = []
    for name, comics in sections:
        groups = split_evenly(name, comics, limit)
        for number, group in enumerate(groups, start=1):
            label = name
            if len(groups) > 1:
                label += f'. Part {number}'
                if name == 'All Series':
                    label += f' ({sort_key(group[0][0])[0].upper()}–{sort_key(group[-1][0])[0].upper()})'
            pages.append((label, section_nodes(label, group)))
    return pages


class Telegraph:

    def __init__(self):
        self.tokken = TELEGRAPH_API_KEY
        self.title = "This week's releases"
        self.author = "John Doe"

    def make_post(self, content, title=None):
        page_response = requests.post("https://api.telegra.ph/createPage", data={
            "access_token": self.tokken,
            "title": title or self.title,
            "author_name": self.author,
            "content": json.dumps(content),
            "return_content": "true"
        }, timeout=30)

        result = page_response.json()
        if result["ok"]:
            print("Post created successfully!")
            print("URL:", result["result"]["url"])
            return result
        else:
            print("Error:", result)

    def publish(self, sections, title=None, footer=()):
        """Publish a digest. Returns (label, url) for each page; url is None if a page failed.

        The footer nodes are added to every page.
        """
        links = []
        for label, content in build_pages(sections):
            result = None
            for attempt in range(2):
                if attempt:
                    time.sleep(2)
                try:
                    result = self.make_post(content + list(footer), title)
                except requests.RequestException as e:
                    logger.error("Telegraph request failed", exc_info=e)
                if result:
                    break
            links.append((label, result['result']['url'] if result else None))
        return links
