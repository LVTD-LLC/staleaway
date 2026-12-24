"""Model Context Protocol endpoint (Streamable HTTP, stateless, JSON responses).

Agents POST JSON-RPC messages to ``/mcp/`` with the same bearer token as the REST API.
The tools are ``core.services.TOOLS``. The server keeps no session and opens no event
stream, which the transport allows, so it runs on the existing WSGI workers.
"""

import json
from urllib.parse import urlsplit

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from core import features, services
from core.api.v1 import MAX_BODY_BYTES, bearer_profile
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "staleaway", "title": "Staleaway", "version": "1.0.0"}
INSTRUCTIONS = (
    "Staleaway emails website owners a few of their own pages to review on a schedule. "
    "Use list_sitemaps and list_pages to see what is tracked and what still needs review. "
    "Only call set_page_reviewed after the page's content has actually been checked. "
    "delete_sitemap and delete_recipient are permanent; confirm with the person first. "
    "Billing links must be opened by a person."
)

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602


PREVIEW_INSTRUCTIONS = (
    " Stale content detection: list_findings returns statements that look out of date with "
    "evidence and a suggested replacement. Check the evidence before acting. Approve or "
    "dismiss with decide_finding only on the person's say-so, make corrections as a change "
    "the person reviews (for example a pull request), and call mark_finding_fixed once the "
    "correction is live."
)


def tool_definitions(profile=None) -> list[dict]:
    definitions = []
    for tool in services.tools_for(profile) if profile else services.TOOLS:
        schema = tool.input.model_json_schema()
        schema.pop("title", None)
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        definitions.append(
            {
                "name": tool.name,
                "title": tool.title,
                "description": tool.description,
                "inputSchema": schema,
                "annotations": {
                    "title": tool.title,
                    "readOnlyHint": tool.read_only,
                    "destructiveHint": tool.destructive,
                    "idempotentHint": tool.read_only,
                    "openWorldHint": False,
                },
            }
        )
    return definitions


def _result(message_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def _error(message_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}}


def _call_tool(profile, params: dict) -> dict:
    tool = services.TOOLS_BY_NAME.get(params.get("name"))
    if tool and tool.feature and not features.enabled(tool.feature, profile):
        tool = None
    if not tool:
        raise LookupError(f"Unknown tool: {params.get('name')}")
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise TypeError("arguments must be an object")
    try:
        payload = services.run(tool, profile, arguments)
    except services.ServiceError as exc:
        # Tool failures are results the model can read and act on, not protocol errors.
        payload = {"error": {"code": exc.code, "message": exc.message}}
        return {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": True}
    logger.info("MCP tool call", tool=tool.name, profile_id=profile.pk)
    return {
        "content": [{"type": "text", "text": json.dumps(payload)}],
        "structuredContent": payload,
        "isError": False,
    }


def handle(profile, message) -> dict | None:
    """Answer one JSON-RPC message. Notifications return None."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, INVALID_REQUEST, "Expected a JSON-RPC 2.0 message.")
    method, message_id = message.get("method"), message.get("id")
    if not isinstance(method, str):
        return _error(message_id, INVALID_REQUEST, "Missing method.")
    if "id" not in message:
        return None
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(message_id, INVALID_PARAMS, "params must be an object.")
    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return _result(
            message_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": INSTRUCTIONS
                + (
                    PREVIEW_INSTRUCTIONS
                    if features.enabled(features.STALE_DETECTION, profile)
                    else ""
                ),
            },
        )
    if method == "ping":
        return _result(message_id, {})
    if method == "tools/list":
        return _result(message_id, {"tools": tool_definitions(profile)})
    if method == "tools/call":
        try:
            return _result(message_id, _call_tool(profile, params))
        except (LookupError, TypeError) as exc:
            return _error(message_id, INVALID_PARAMS, str(exc))
    return _error(message_id, METHOD_NOT_FOUND, f"Method not found: {method}")


def _origin_allowed(request) -> bool:
    """Browsers send Origin; only this site's pages may call the endpoint from one."""
    origin = request.headers.get("Origin")
    if not origin:
        return True
    return urlsplit(origin).netloc == urlsplit(settings.SITE_URL).netloc


@csrf_exempt
def endpoint(request):
    if request.method != "POST":
        # No server-initiated stream is offered.
        response = HttpResponse(status=405)
        response["Allow"] = "POST"
        return response
    if not _origin_allowed(request):
        return JsonResponse(_error(None, INVALID_REQUEST, "Origin not allowed."), status=403)
    profile = bearer_profile(request)
    if not profile:
        response = JsonResponse(
            _error(None, INVALID_REQUEST, "Send a valid API token as a Bearer token."), status=401
        )
        # Points OAuth-capable clients at the metadata they need to start sign-in.
        metadata = settings.SITE_URL.rstrip("/") + "/.well-known/oauth-protected-resource"
        response["WWW-Authenticate"] = (
            f'Bearer realm="Staleaway MCP", resource_metadata="{metadata}"'
        )
        return response
    if len(request.body) > MAX_BODY_BYTES:
        return JsonResponse(_error(None, INVALID_REQUEST, "Message too large."), status=413)
    try:
        message = json.loads(request.body)
    except ValueError:
        return JsonResponse(_error(None, PARSE_ERROR, "Body must be JSON."), status=400)
    if isinstance(message, list):
        return JsonResponse(_error(None, INVALID_REQUEST, "Batches are not supported."), status=400)
    reply = handle(profile, message)
    if reply is None:
        return HttpResponse(status=202)
    return JsonResponse(reply)
