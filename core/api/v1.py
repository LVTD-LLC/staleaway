"""REST API v1: one route per entry in ``core.services.TOOLS``.

Authentication is a bearer token created in Settings. Cookies are ignored, so the
routes are safe to exempt from CSRF. The OpenAPI document is generated from the same
registry, which keeps the reference, the API and the MCP tools in step.
"""

import json
import re

from django.conf import settings
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt

from core import features, services
from core.models import ApiToken
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)

MAX_BODY_BYTES = 64 * 1024


def bearer_profile(request):
    header = request.headers.get("Authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    record = ApiToken.authenticate(value.strip())
    return record.profile if record else None


def error(code: str, message: str, status: int) -> JsonResponse:
    response = JsonResponse({"error": {"code": code, "message": message}}, status=status)
    if status == 401:
        response["WWW-Authenticate"] = 'Bearer realm="Staleaway API"'
    return response


def _arguments(request, path_arguments: dict) -> dict:
    arguments = dict(request.GET.items())
    # curl -d sends JSON with a form content type unless told otherwise; accept that,
    # and ignore bodies that are plainly not JSON (an empty form post has no arguments).
    looks_like_json = request.content_type == "application/json" or request.body[:1] in (b"{", b"[")
    if request.method in {"POST", "PATCH", "PUT"} and request.body and looks_like_json:
        if len(request.body) > MAX_BODY_BYTES:
            raise services.ServiceError("too_large", "Request body is too large.", 413)
        try:
            body = json.loads(request.body)
        except ValueError as exc:
            raise services.ServiceError("invalid_json", "Request body must be JSON.", 400) from exc
        if not isinstance(body, dict):
            raise services.ServiceError("invalid_json", "Request body must be a JSON object.", 400)
        arguments.update(body)
    arguments.update(path_arguments)
    return arguments


def _route(tools_by_method: dict):
    @csrf_exempt
    def view(request, **path_arguments):
        profile = bearer_profile(request)
        # Preview actions do not exist for accounts outside their audience, whatever the method.
        visible = {
            method: tool
            for method, tool in tools_by_method.items()
            if not tool.feature or (profile and features.enabled(tool.feature, profile))
        }
        if profile and not visible:
            return error("not_found", "Not found.", 404)
        tool = (visible or tools_by_method).get(request.method)
        if not tool:
            response = error("method_not_allowed", "Method not allowed for this path.", 405)
            response["Allow"] = ", ".join(sorted(visible or tools_by_method))
            return response
        if not profile:
            return error(
                "unauthorized", "Send a valid API token as 'Authorization: Bearer <token>'.", 401
            )
        try:
            result = services.run(tool, profile, _arguments(request, path_arguments))
        except services.ServiceError as exc:
            return error(exc.code, exc.message, exc.status)
        logger.info("API action", tool=tool.name, profile_id=profile.pk)
        return JsonResponse(result, status=201 if tool.method == "POST" and "id" in result else 200)

    return view


def openapi(request):
    # Public document: released actions only.
    paths: dict = {}
    for tool in services.TOOLS:
        schema = tool.input.model_json_schema()
        properties = schema.get("properties", {})
        required = set(schema.get("required", []))
        in_path = set(re.findall(r"{(\w+)}", tool.path))
        operation = {
            "operationId": tool.name,
            "summary": tool.title,
            "description": tool.description,
            "security": [{"bearerAuth": []}],
            "parameters": [
                {
                    "name": name,
                    "in": "path",
                    "required": True,
                    "schema": properties.get(name, {"type": "integer"}),
                }
                for name in sorted(in_path)
            ],
            "responses": {
                "200": {"description": "Success"},
                "401": {"description": "Missing or invalid token"},
                "402": {"description": "Trial ended; subscription required"},
                "404": {"description": "Not found on this account"},
                "422": {"description": "Invalid input"},
            },
        }
        rest = {name: spec for name, spec in properties.items() if name not in in_path}
        if tool.method == "GET":
            operation["parameters"] += [
                {"name": name, "in": "query", "required": name in required, "schema": spec}
                for name, spec in rest.items()
            ]
        elif rest:
            body = {"type": "object", "properties": rest}
            if required - in_path:
                body["required"] = sorted(required - in_path)
            if "$defs" in schema:
                body["$defs"] = schema["$defs"]
            operation["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": body}},
            }
        paths.setdefault(tool.path, {})[tool.method.lower()] = operation
    return JsonResponse(
        {
            "openapi": "3.1.0",
            "info": {
                "title": "Staleaway API",
                "version": "1",
                "description": "Everything you can do on staleaway.com. Create a token in Settings.",
            },
            "servers": [{"url": settings.SITE_URL.rstrip("/") + "/api/v1"}],
            "components": {"securitySchemes": {"bearerAuth": {"type": "http", "scheme": "bearer"}}},
            "paths": paths,
        }
    )


def _django_path(template: str) -> str:
    return re.sub(r"{(\w+)}", r"<int:\1>", template.lstrip("/"))


def build_urlpatterns():
    grouped: dict[str, dict] = {}
    # Preview actions are routed too; services.run() hides them outside their audience.
    for tool in services.ALL_TOOLS:
        grouped.setdefault(tool.path, {})[tool.method] = tool
    patterns = [path("openapi.json", openapi, name="api_v1_openapi")]
    for template, by_method in grouped.items():
        patterns.append(path(_django_path(template), _route(by_method)))
    return patterns


urlpatterns = build_urlpatterns()
