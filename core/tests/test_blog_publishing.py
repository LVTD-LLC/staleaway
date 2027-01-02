import csv
import hashlib
import json
from io import StringIO
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from django.core.management import call_command
from django.core.management.base import CommandError

from core.blog_publishing import (
    load_publications,
    publication_digest,
    publish_repository_posts,
    repository_post_uuid,
)
from core.choices import BlogPostStatus
from core.models import BlogPost
from core.tests.test_public_seo import schemas

pytestmark = pytest.mark.django_db


def write_publication(
    directory,
    slug="website-content-review-checklist",
    *,
    previous=None,
    content="## Check the page\n\nReview facts and links.\n",
):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{slug}.md").write_text(content)
    manifest = {
        "schema_version": 1,
        "slug": slug,
        "title": "Website content review checklist",
        "description": "A practical checklist for recurring page reviews.",
        "tags": "content review, website maintenance",
        "author": "Staleaway",
        "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
        "expected_previous_sha256": previous,
    }
    (directory / f"{slug}.json").write_text(json.dumps(manifest))
    return manifest


def test_publish_is_idempotent_and_dry_run_does_not_write(tmp_path):
    write_publication(tmp_path)
    assert publish_repository_posts(tmp_path, dry_run=True)[0][1] == "create"
    assert not BlogPost.objects.exists()
    assert publish_repository_posts(tmp_path)[0][1] == "create"
    post = BlogPost.objects.get()
    timestamps = (post.created_at, post.updated_at)
    assert post.status == BlogPostStatus.PUBLISHED
    assert post.uuid == repository_post_uuid(post.slug)
    assert publish_repository_posts(tmp_path)[0][1] == "unchanged"
    post.refresh_from_db()
    assert (post.created_at, post.updated_at) == timestamps
    assert BlogPost.objects.count() == 1


@pytest.mark.parametrize("status", [BlogPostStatus.DRAFT, BlogPostStatus.PUBLISHED])
def test_existing_unmanaged_content_is_never_claimed(tmp_path, status):
    manifest = write_publication(tmp_path)
    post = BlogPost.objects.create(
        slug=manifest["slug"],
        title="Existing",
        content="Private editorial body",
        tags="",
        status=status,
    )
    with pytest.raises(CommandError, match="collision"):
        publish_repository_posts(tmp_path)
    post.refresh_from_db()
    assert post.content == "Private editorial body"
    assert post.status == status
    assert BlogPost.objects.count() == 1


def test_updates_require_exact_previous_record_and_preserve_created_date(tmp_path):
    write_publication(tmp_path)
    publish_repository_posts(tmp_path)
    post = BlogPost.objects.get()
    previous = publication_digest(post)
    created = post.created_at
    write_publication(tmp_path, content="## Revised checklist\n")
    with pytest.raises(CommandError, match="differs"):
        publish_repository_posts(tmp_path)
    write_publication(tmp_path, previous=previous, content="## Revised checklist\n")
    assert publish_repository_posts(tmp_path, dry_run=True)[0][1] == "update"
    post.refresh_from_db()
    assert publication_digest(post) == previous
    assert publish_repository_posts(tmp_path)[0][1] == "update"
    post.refresh_from_db()
    assert post.content == "## Revised checklist\n"
    assert post.created_at == created
    assert publish_repository_posts(tmp_path)[0][1] == "unchanged"


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "Editorial title"),
        ("image", "blog_post_images/manual.jpg"),
        ("status", BlogPostStatus.DRAFT),
    ],
)
def test_editorial_changes_and_withdrawals_stop_updates(tmp_path, field, value):
    write_publication(tmp_path)
    publish_repository_posts(tmp_path)
    post = BlogPost.objects.get()
    previous = publication_digest(post)
    setattr(post, field, value)
    post.save()
    write_publication(tmp_path, previous=previous, content="New approved body")
    with pytest.raises(CommandError):
        publish_repository_posts(tmp_path)
    post.refresh_from_db()
    assert str(getattr(post, field)) == value
    assert post.content != "New approved body"
    if field == "status":
        write_publication(tmp_path, previous=publication_digest(post), content="New approved body")
        with pytest.raises(CommandError, match="refusing to republish"):
            publish_repository_posts(tmp_path)


def test_duplicate_slug_or_moved_repository_uuid_stops_publication(tmp_path):
    manifest = write_publication(tmp_path)
    publish_repository_posts(tmp_path)
    post = BlogPost.objects.get()
    post.slug = "moved-by-editor"
    post.save()
    with pytest.raises(CommandError, match="collision"):
        publish_repository_posts(tmp_path)
    post.slug = manifest["slug"]
    post.save()
    BlogPost.objects.create(slug=post.slug, title="Another draft", content="Private", tags="")
    with pytest.raises(CommandError, match="collision"):
        publish_repository_posts(tmp_path)


def test_invalid_markdown_digest_and_missing_previous_fail_closed(tmp_path):
    write_publication(tmp_path)
    (tmp_path / "website-content-review-checklist.md").write_text("Unapproved edit")
    with pytest.raises(CommandError, match="digest"):
        publish_repository_posts(tmp_path)
    write_publication(tmp_path, previous="0" * 64)
    with pytest.raises(CommandError, match="missing"):
        publish_repository_posts(tmp_path)
    assert not BlogPost.objects.exists()


def test_all_publications_roll_back_on_later_collision(tmp_path):
    write_publication(tmp_path, "a-first")
    write_publication(tmp_path, "z-last")
    BlogPost.objects.create(slug="z-last", title="Keep", content="Private", tags="")
    with pytest.raises(CommandError):
        publish_repository_posts(tmp_path)
    assert not BlogPost.objects.filter(slug="a-first").exists()


def test_management_command_and_public_discovery(tmp_path, settings, client):
    settings.BASE_DIR = tmp_path
    slugs = (
        "website-content-review-checklist",
        "find-your-website-sitemap",
        "content-review-vs-change-monitoring",
    )
    for slug in slugs:
        write_publication(tmp_path / "content" / "blog", slug)
    output = StringIO()
    call_command("publish_repository_blog", stdout=output)
    assert "publication_sha256=" in output.getvalue()
    assert set(BlogPost.objects.values_list("slug", flat=True)) == set(slugs)
    discovery_pages = ("/", "/blog", "/sitemap.xml")
    for post in BlogPost.objects.all():
        for path in discovery_pages:
            assert post.get_absolute_url() in client.get(path).content.decode()
        response = client.get(post.get_absolute_url())
        html = response.content.decode()
        assert response.status_code == 200
        assert "By Staleaway" in html
        assert '<meta name="twitter:creator"' not in html
        data = {item["@type"]: item for item in schemas(response)}
        assert data["BlogPosting"]["author"]["@type"] == "Organization"
        assert data["BlogPosting"]["author"]["name"] == "Staleaway"
        assert data["BreadcrumbList"]["itemListElement"][-1]["name"] == post.title
        assert data["BlogPosting"]["datePublished"] == post.created_at.isoformat()
        if post.slug in {"website-content-review-checklist", "find-your-website-sitemap"}:
            assert len(data["HowTo"]["step"]) == 5
        else:
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
        if post.slug == "find-your-website-sitemap":
            assert data["HowTo"]["step"][0]["name"] == "Find the sitemap address"
            assert data["HowTo"]["step"][-1]["name"] == "Import and verify listed pages"
            assert len(data["FAQPage"]["mainEntity"]) == 4
        elif post.slug == "website-content-review-checklist":
            assert "FAQPage" not in data
    for post in BlogPost.objects.all():
        post.status = BlogPostStatus.DRAFT
        post.save()
        for path in discovery_pages:
            assert post.get_absolute_url() not in client.get(path).content.decode()
        assert client.get(post.get_absolute_url()).status_code == 404


@pytest.mark.parametrize("slug", ["existing-post", "find-your-website-sitemap"])
def test_existing_author_attribution_is_unchanged(client, slug):
    post = BlogPost.objects.create(
        slug=slug,
        title="Existing",
        content="Body",
        tags="",
        status=BlogPostStatus.PUBLISHED,
    )
    data = {item["@type"]: item for item in schemas(client.get(post.get_absolute_url()))}
    assert data["BlogPosting"]["author"]["name"] == "Rasul Kireev"
    assert "HowTo" not in data
    assert "FAQPage" not in data


def test_repository_manifests_publish_and_render(client, settings):
    # Exercise the actual reviewed artifact, not just synthetic fixtures.
    source = Path(__file__).resolve().parents[2] / "content" / "blog"
    # Desired-state rendering is independent of production transition history.
    publications = load_publications(source)
    assert {post.slug for post, _ in publications} >= {
        "website-content-review-checklist",
        "find-your-website-sitemap",
        "content-review-vs-change-monitoring",
        "find-outdated-website-content",
        "sitemap-lastmod",
        "website-copyright-year",
        "review-website-content-with-claude",
        "remove-old-web-page",
        "find-all-pdfs-on-a-website",
        "wordpress-last-updated-date",
    }
    for desired, _previous_digest in publications:
        desired.save(force_insert=True)
    for post in BlogPost.objects.all():
        response = client.get(post.get_absolute_url())
        assert response.status_code == 200
        html = response.content.decode()
        data = {item["@type"]: item for item in schemas(response)}
        assert data["BlogPosting"]["url"].endswith(post.get_absolute_url())
        assert "By Staleaway" in html
        assert f'<link rel="canonical" href="{data["BlogPosting"]["url"]}"' in html
        assert post.get_absolute_url() in client.get("/blog").content.decode()
        assert post.get_absolute_url() in client.get("/sitemap.xml").content.decode()
        if post.slug == "content-review-vs-change-monitoring":
            assert post.get_absolute_url() in client.get("/").content.decode()
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            diagram = article.select_one('svg[role="img"]')
            assert diagram is not None
            for label_id in diagram["aria-labelledby"].split():
                assert diagram.find(id=label_id) is not None
            assert "Fictional examples" in visible
            assert 'href="/tools/content-review-planner"' in html
            assert 'href="/blog/website-content-review-checklist"' in html
            assert 'href="/waitlist"' in html
        if post.slug == "website-content-review-checklist":
            assert 'href="/tools/content-inventory"' in html
            assert 'href="/blog/find-outdated-website-content"' in html
            assert 'href="/blog/review-website-content-with-claude"' in html
            article = BeautifulSoup(html, "html.parser").select_one("article")
            for link in article.select('a[href^="#"]'):
                assert article.find(id=link["href"][1:]) is not None
            # The page and the downloadable worksheet must list the same checks.
            checks = [
                label.get_text(" ", strip=True) for label in article.select(".sa-checklist label")
            ]
            assert len(checks) == 24
            assert len(article.select('.sa-checklist label > input[type="checkbox"]')) == 24
            worksheet = source.parents[1] / (
                "frontend/vendors/downloads/content-review-checklist-worksheet.csv"
            )
            with worksheet.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            plain = str.maketrans({"’": "'", "“": '"', "”": '"'})
            assert [f"{row['No.']}. {row['Check']}. {row['What to check']}" for row in rows] == [
                check.translate(plain) for check in checks
            ]
        if post.slug == "content-review-vs-change-monitoring":
            assert 'href="/blog/find-outdated-website-content"' in html
        if post.slug == "find-outdated-website-content":
            assert f'href="{post.get_absolute_url()}"' in client.get("/").content.decode()
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 4
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            assert "A fictional example." in visible
            assert len(article.select("table")) == 2
            assert "```" not in visible
            for href in (
                "/tools/content-inventory",
                "/tools/sitemap-finder",
                "/blog/website-content-review-checklist",
                "/tools/content-review-planner",
                "/blog/content-review-vs-change-monitoring",
                "/waitlist",
                "/tools/last-updated-checker",
                "/tools/website-text-search",
                "https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap",
                "https://support.google.com/webmasters/answer/17011165",
            ):
                assert f'href="{href}"' in html
        if post.slug == "sitemap-lastmod":
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            assert len(article.select("table")) == 4
            assert "```" not in visible
            for link in article.select('a[href^="#"]'):
                assert article.find(id=link["href"][1:]) is not None
            for href in (
                "/tools/content-inventory",
                "/tools/sitemap-finder",
                "/blog/find-outdated-website-content",
                "/blog/website-content-review-checklist",
                "/waitlist",
                "/tools/last-updated-checker",
            ):
                assert f'href="{href}"' in html
        if post.slug == "website-copyright-year":
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            assert len(article.select("table")) == 3
            assert "```" not in visible
            # Code samples must show their markup and never run in the reader's page.
            assert article.find("script") is None
            code = "\n".join(block.get_text() for block in article.select("pre > code"))
            for sample in (
                'getElementById("copyright-year").textContent = new Date().getFullYear();',
                "add_shortcode( 'current_year', function () {",
                "{{ 'now' | date: '%Y' }}",
                "{{ time.Now.Year }}",
            ):
                assert sample in code
            for link in article.select('a[href^="#"]'):
                assert article.find(id=link["href"][1:]) is not None
            for href in (
                "/tools/last-updated-checker",
                "/blog/sitemap-lastmod",
                "/blog/find-outdated-website-content",
                "/blog/website-content-review-checklist",
                "/pricing",
                "/waitlist",
            ):
                assert f'href="{href}"' in html
        if post.slug == "review-website-content-with-claude":
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            # Readers copy both blocks, so Markdown must leave them exactly as written.
            prompt, skill = (block.get_text() for block in article.select("pre > code"))
            assert prompt.startswith("Check the website pages below")
            assert "\n=== /classes ===\n" in prompt
            assert skill.startswith("---\nname: check-website-facts\n")
            assert "\n4. List facts you cannot check" in skill
            for link in article.select('a[href^="#"]'):
                assert article.find(id=link["href"][1:]) is not None
            for href in (
                "/blog/find-outdated-website-content",
                "/blog/website-content-review-checklist",
                "/tools/content-inventory",
                "/tools/content-review-planner",
                "/docs/api",
                "/pricing",
                "/waitlist",
            ):
                assert f'href="{href}"' in html
            assert post.get_absolute_url() in client.get("/docs/api").content.decode()
        if post.slug == "remove-old-web-page":
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            # Readers copy the plugin file, so Markdown must leave it exactly as tested.
            plugin = article.select("pre > code")[0].get_text()
            assert plugin.startswith("<?php\n")
            assert "if ( is_404() && in_array( $path, $gone, true ) ) {\n        status_header( 410 );" in plugin
            assert plugin.endswith("}, 1 );")
            assert len(article.select("table")) == 3
            for link in article.select('a[href^="#"]'):
                assert article.find(id=link["href"][1:]) is not None
            for href in (
                "/blog/find-outdated-website-content",
                "/blog/website-content-review-checklist",
                "/blog/sitemap-lastmod",
                "/tools/content-audit-template",
                "/tools/content-inventory",
                "/tools/last-updated-checker",
                "/tools/website-text-search",
                "/pricing",
                "/waitlist",
            ):
                assert f'href="{href}"' in html
            assert post.get_absolute_url() in client.get("/tools/content-audit-template").content.decode()
        if post.slug == "find-all-pdfs-on-a-website":
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            # Readers copy the script and the console line, so Markdown must leave them runnable.
            blocks = [block.get_text() for block in article.select("pre > code")]
            script = next(block for block in blocks if block.startswith("import csv, gzip"))
            compile(script, "find_pdfs.py", "exec")
            assert script.rstrip().endswith('See pdfs.csv.")')
            assert any('a => a.href).filter(h => /\\.pdf($|[?#])/i.test(h))' in block for block in blocks)
            assert len(article.select("table")) == 3
            for link in article.select('a[href^="#"]'):
                assert article.find(id=link["href"][1:]) is not None
            for href in (
                "/blog/remove-old-web-page",
                "/blog/website-content-review-checklist",
                "/tools/content-audit-template",
                "/tools/content-inventory",
                "/pricing",
                "/waitlist",
            ):
                assert f'href="{href}"' in html
            assert post.get_absolute_url() in client.get("/tools/website-text-search").content.decode()
        if post.slug == "wordpress-last-updated-date":
            assert data["BlogPosting"]["headline"] == post.title
            assert "HowTo" not in data
            assert len(data["FAQPage"]["mainEntity"]) == 3
            article = BeautifulSoup(html, "html.parser").select_one("article")
            visible = article.get_text(" ", strip=True)
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible
                assert question["acceptedAnswer"]["text"] in visible
            # Readers copy these, so Markdown must leave them exactly as tested.
            blocks = [block.get_text() for block in article.select("pre > code")]
            assert len(blocks) == 3
            assert blocks[0] == r"\L\a\s\t \u\p\d\a\t\e\d: F j, Y"
            assert "get_the_modified_date( 'Ymd' ) <= get_the_date( 'Ymd' )" in blocks[1]
            assert "wp_unslash( $data[ $field ] ) !== $old->$field" in blocks[2]
            assert blocks[2].endswith("}, 10, 4 );")
            assert len(article.select("table")) == 1
            for link in article.select('a[href^="#"]'):
                assert article.find(id=link["href"][1:]) is not None
            for href in (
                "/blog/sitemap-lastmod",
                "/blog/website-content-review-checklist",
                "/for/wordpress#wordpress-oldest",
                "/tools/content-inventory",
                "/tools/website-text-search",
                "/pricing",
                "/waitlist",
            ):
                assert f'href="{href}"' in html
            assert post.get_absolute_url() in client.get("/for/wordpress").content.decode()
        if post.slug == "website-content-review-checklist":
            assert 'href="/blog/remove-old-web-page"' in html
            assert 'href="/blog/find-all-pdfs-on-a-website"' in html
        if post.slug == "sitemap-lastmod":
            assert 'href="/blog/website-copyright-year"' in html
            assert 'href="/blog/wordpress-last-updated-date"' in html
        if post.slug == "find-outdated-website-content":
            assert 'href="/blog/remove-old-web-page"' in html
            assert 'href="/blog/review-website-content-with-claude"' in html
            assert 'href="/blog/website-copyright-year"' in html
            assert 'href="/blog/sitemap-lastmod"' in html
        if post.slug == "find-your-website-sitemap":
            assert "worksheet" in html.lower()
            assert 'href="/waitlist"' in html
            assert 'href="/blog/website-content-review-checklist"' in html
            assert 'href="/tools/sitemap-finder"' in html
            assert 'href="/tools/content-inventory"' in html
            assert 'id="other-ways-to-find-sitemap"' in html
            assert 'href="#other-ways-to-find-sitemap"' in html
            assert "https://support.google.com/webmasters/answer/7451001" in html
            assert len(data["FAQPage"]["mainEntity"]) == 4
            assert len(data["HowTo"]["step"]) == 5
            article = BeautifulSoup(html, "html.parser").select_one("article")
            examples = article.select("pre > code")
            assert len(examples) == 2
            assert "<sitemapindex xmlns=" in examples[0].get_text()
            assert "<urlset xmlns=" in examples[1].get_text()
            assert "```" not in article.get_text()
            # Structured answers must match the visible article, not only valid JSON.
            visible_article = BeautifulSoup(html, "html.parser").select_one("article").get_text(
                " ", strip=True
            )
            for question in data["FAQPage"]["mainEntity"]:
                assert question["name"] in visible_article
                assert question["acceptedAnswer"]["text"] in visible_article


@pytest.mark.parametrize("directory_exists", [False, True])
def test_missing_or_empty_manifest_directory_is_non_destructive_noop(
    tmp_path, settings, directory_exists
):
    settings.BASE_DIR = tmp_path
    directory = tmp_path / "content" / "blog"
    if directory_exists:
        directory.mkdir(parents=True)
    post = BlogPost.objects.create(
        slug="unrelated",
        title="Keep",
        content="Existing editorial content",
        tags="",
        status=BlogPostStatus.PUBLISHED,
    )
    before = (publication_digest(post), post.created_at, post.updated_at)
    output = StringIO()
    call_command("publish_repository_blog", stdout=output)
    assert "No repository blog manifests; no rows changed." in output.getvalue()
    assert publish_repository_posts(directory, dry_run=True) == []
    post.refresh_from_db()
    assert (publication_digest(post), post.created_at, post.updated_at) == before
    assert BlogPost.objects.count() == 1


def test_present_malformed_manifest_is_not_treated_as_empty(tmp_path):
    (tmp_path / "broken.json").write_text("{invalid json")
    with pytest.raises(CommandError, match="Invalid publication manifest"):
        publish_repository_posts(tmp_path)


def test_revision_manifest_can_render_as_isolated_desired_fixture(tmp_path, client):
    write_publication(tmp_path, previous="0" * 64)
    # Production still refuses a missing predecessor; only test fixtures bypass
    # that transition check after validating the manifest and Markdown digest.
    with pytest.raises(CommandError, match="missing"):
        publish_repository_posts(tmp_path)
    for desired, _previous_digest in load_publications(tmp_path):
        desired.save(force_insert=True)
    post = BlogPost.objects.get()
    response = client.get(post.get_absolute_url())
    assert response.status_code == 200
    assert "By Staleaway" in response.content.decode()
    assert schemas(response)
