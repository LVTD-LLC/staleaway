from django.urls import path

from core import views
from core.api.views import api

urlpatterns = [
    # pages
    path("", views.LandingPageView.as_view(), name="landing_page"),
    path("home", views.HomeView.as_view(), name="home"),
    path("sitemap/<int:pk>", views.SitemapDetailView.as_view(), name="sitemap_detail"),
    path("settings", views.UserSettingsView.as_view(), name="settings"),
    path("admin-panel", views.AdminPanelView.as_view(), name="admin_panel"),
    # Public audience workflow
    path("for/nonprofits", views.NonprofitsView.as_view(), name="for_nonprofits"),
    path("for/documentation", views.DocumentationView.as_view(), name="for_documentation"),
    path("for/wordpress", views.WordPressView.as_view(), name="for_wordpress"),
    # Public, client-only planning tools
    path("tools", views.ToolsView.as_view(), name="tools"),
    path(
        "tools/content-review-planner",
        views.ContentReviewPlannerView.as_view(),
        name="content_review_planner",
    ),
    path("tools/sitemap-finder", views.SitemapFinderView.as_view(), name="sitemap_finder"),
    path("tools/last-updated-checker", views.LastUpdatedCheckerView.as_view(), name="last_updated_checker"),
    path("tools/content-inventory", views.ContentInventoryView.as_view(), name="content_inventory"),
    path(
        "tools/content-inventory-compare",
        views.ContentInventoryCompareView.as_view(),
        name="content_inventory_compare",
    ),
    # blog
    path("blog", views.BlogView.as_view(), name="blog_posts"),
    path("blog/<slug:slug>", views.BlogPostView.as_view(), name="blog_post"),
    # app
    path("api/", api.urls),
    # utils
    path("resend-confirmation/", views.resend_confirmation_email, name="resend_confirmation"),
    path("review-page/<int:page_id>/", views.review_page_redirect, name="review_page_redirect"),
    path("send-test-email/", views.send_test_email, name="send_test_email"),
    path(
        "trigger-schedule-review-emails/",
        views.trigger_schedule_review_emails,
        name="trigger_schedule_review_emails",
    ),
    path(
        "trigger-schedule-sitemap-reparse/",
        views.trigger_schedule_sitemap_reparse,
        name="trigger_schedule_sitemap_reparse",
    ),
]
