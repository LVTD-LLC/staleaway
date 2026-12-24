"""Public copy must match how people get an account and what it costs."""

import re
from pathlib import Path
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup

from core.blog_publishing import load_publications
from core.tests.test_public_seo import schemas

pytestmark = pytest.mark.django_db

CONTENT = Path(__file__).resolve().parents[2] / "content" / "blog"
LOC = "{http://www.sitemaps.org/schemas/sitemap/0.9}loc"
# Free tools and the free trial are real; a free account or free app is not.
STALE_ACCESS_CLAIMS = re.compile(
    r"features are (currently |all )?free|free (staleaway )?account|currently free"
    r"|free (reminder )?(tool|app) for the schedule|our free (reminder )?(tool|app)"
    r"|staleaway is (a )?free|sign up (for )?free"
    r"|free (website )?(content )?review reminders",
    re.IGNORECASE,
)


def public_paths(client):
    root = ElementTree.fromstring(client.get("/sitemap.xml").content)
    return [re.sub(r"^https?://[^/]+", "", element.text) or "/" for element in root.iter(LOC)]


def test_every_sitemap_page_describes_current_access(client):
    # Desired-state rendering is independent of production transition history.
    for desired, _previous_digest in load_publications(CONTENT):
        desired.save(force_insert=True)
    paths = public_paths(client)
    assert sum(path.startswith("/blog/") for path in paths) == len(list(CONTENT.glob("*.json")))
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, path
        html = response.content.decode()
        # Signup is closed; the link would only redirect, and its clicks are not measured.
        assert 'href="/accounts/signup/"' not in html, path
        soup = BeautifulSoup(html, "html.parser")
        metas = " ".join(tag.get("content", "") for tag in soup.find_all("meta"))
        text = " ".join(f"{soup.get_text(' ')} {metas}".split())
        assert not STALE_ACCESS_CLAIMS.search(text), (path, STALE_ACCESS_CLAIMS.search(text))


@pytest.mark.parametrize("path", ["/for/nonprofits", "/for/documentation", "/for/wordpress"])
def test_audience_pages_state_the_configured_price(client, settings, path):
    settings.PRO_PRICE_DISPLAY = "7.25"
    settings.SITE_URL = "https://canonical-site.example/"
    response = client.get(path)
    html = response.content.decode()
    assert "$7.25 a month" in html
    assert "5.99" not in html
    app = next(item for item in schemas(response) if item["@type"] == "SoftwareApplication")
    offer = app["offers"]
    assert offer["price"] == offer["priceSpecification"]["price"] == "7.25"
    assert offer["url"] == "https://canonical-site.example/pricing"
    assert offer["priceSpecification"]["referenceQuantity"]["unitCode"] == "MON"


@pytest.mark.parametrize("path", ["/pricing", "/waitlist", "/docs/api"])
def test_new_public_pages_have_share_tags(client, settings, path):
    settings.SITE_URL = "https://canonical-site.example/"
    soup = BeautifulSoup(client.get(path).content.decode(), "html.parser")
    title = soup.title.get_text()
    for key, value in {
        "og:title": title,
        "og:url": f"https://canonical-site.example{path}",
        "twitter:title": title,
    }.items():
        tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
        assert tag["content"] == value
    assert "{" not in soup.find("meta", attrs={"property": "og:description"})["content"]
    assert soup.find("meta", attrs={"property": "og:image"})["content"].startswith("https://")
