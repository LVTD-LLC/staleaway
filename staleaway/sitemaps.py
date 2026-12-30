from datetime import date

from django.contrib import sitemaps
from django.contrib.sitemaps import GenericSitemap
from django.urls import reverse

from core.choices import BlogPostStatus
from core.models import BlogPost


class StaticViewSitemap(sitemaps.Sitemap):
    """Generate Sitemap for the site"""

    priority = 0.9
    protocol = "https"

    def items(self):
        """Identify items that will be in the Sitemap

        Returns:
            List: urlNames that will be in the Sitemap
        """
        return [
            "landing_page",
            "pricing",
            "waitlist",
            "api_docs",
            "uses",
            "blog_posts",
            "tools",
            "content_review_planner",
            "content_inventory_compare",
            "content_inventory",
            "content_audit_template",
            "sitemap_finder",
            "last_updated_checker",
            "website_text_search",
            "for_nonprofits",
            "for_documentation",
            "for_wordpress",
        ]

    def lastmod(self, item):
        if item in {"landing_page", "pricing", "waitlist"}:
            return date(2026, 12, 23)
        if item == "api_docs":
            return date(2026, 12, 25)
        if item in {
            "for_nonprofits",
            "for_documentation",
            "for_wordpress",
            "content_review_planner",
        }:
            return date(2026, 12, 24)
        if item == "content_inventory_compare":
            return date(2026, 12, 20)
        if item == "sitemap_finder":
            return date(2026, 12, 27)
        if item in {"content_audit_template", "content_inventory", "tools"}:
            return date(2026, 12, 30)
        if item == "website_text_search":
            return date(2026, 12, 29)
        if item == "last_updated_checker":
            return date(2026, 12, 23)
        return None

    def location(self, item):
        """Get location for each item in the Sitemap

        Args:
            item (str): Item from the items function

        Returns:
            str: Url for the sitemap item
        """
        return reverse(item)


sitemaps = {
    "static": StaticViewSitemap,
    "blog": GenericSitemap(
        {
            "queryset": BlogPost.objects.filter(status=BlogPostStatus.PUBLISHED).order_by("pk"),
            "date_field": "updated_at",
        },
        priority=0.85,
        protocol="https",
    ),
}
