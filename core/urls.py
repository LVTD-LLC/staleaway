from django.urls import include, path

from core import mcp, oauth, views
from core.api.v1 import urlpatterns as api_v1_urlpatterns
from core.api.views import api

urlpatterns = [
    # pages
    path("", views.LandingPageView.as_view(), name="landing_page"),
    path("home", views.HomeView.as_view(), name="home"),
    path("sitemap/<int:pk>", views.SitemapDetailView.as_view(), name="sitemap_detail"),
    path("findings", views.FindingsView.as_view(), name="findings"),
    path("findings/<int:finding_id>/decision/", views.decide_finding, name="decide_finding"),
    path(
        "sitemap/<int:pk>/freshness-scan/",
        views.start_freshness_scan,
        name="start_freshness_scan",
    ),
    path("settings", views.UserSettingsView.as_view(), name="settings"),
    path("admin-panel", views.AdminPanelView.as_view(), name="admin_panel"),
    # access
    path("waitlist", views.WaitlistView.as_view(), name="waitlist"),
    path("invite/<str:token>/", views.accept_invite, name="accept_invite"),
    path(
        "waitlist/<int:entry_id>/invite/",
        views.send_waitlist_invite,
        name="send_waitlist_invite",
    ),
    path("pricing", views.PricingView.as_view(), name="pricing"),
    path("docs/api", views.ApiDocsView.as_view(), name="api_docs"),
    path("settings/tokens/", views.create_api_token, name="create_api_token"),
    path(
        "settings/tokens/<int:token_id>/revoke/",
        views.revoke_api_token,
        name="revoke_api_token",
    ),
    path("billing", views.BillingView.as_view(), name="billing"),
    path("billing/checkout/", views.billing_checkout, name="billing_checkout"),
    path("billing/portal/", views.billing_portal, name="billing_portal"),
    path("stripe/webhook/", views.stripe_webhook, name="stripe_webhook"),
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
    path("tools/website-text-search", views.WebsiteTextSearchView.as_view(), name="website_text_search"),
    path("tools/last-updated-checker", views.LastUpdatedCheckerView.as_view(), name="last_updated_checker"),
    path("tools/content-audit-template", views.ContentAuditTemplateView.as_view(), name="content_audit_template"),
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
    path("api/v1/", include((api_v1_urlpatterns, "api_v1"))),
    path(".well-known/oauth-protected-resource", oauth.protected_resource_metadata),
    path(".well-known/oauth-protected-resource/mcp", oauth.protected_resource_metadata),
    path(".well-known/oauth-protected-resource/mcp/", oauth.protected_resource_metadata),
    path(".well-known/oauth-authorization-server", oauth.authorization_server_metadata),
    path(".well-known/oauth-authorization-server/mcp", oauth.authorization_server_metadata),
    path("oauth/register", oauth.register, name="oauth_register"),
    path("oauth/authorize", oauth.authorize, name="oauth_authorize"),
    path("oauth/token", oauth.token, name="oauth_token"),
    path("oauth/revoke", oauth.revoke, name="oauth_revoke"),
    path(
        "settings/apps/<int:grant_id>/disconnect/",
        views.disconnect_oauth_app,
        name="disconnect_oauth_app",
    ),
    path("mcp", mcp.endpoint),
    path("mcp/", mcp.endpoint, name="mcp"),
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
