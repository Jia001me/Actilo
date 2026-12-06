"""``RequestApproval`` tool logic: derive scope and risk, then trust the call or ask the operator."""

from __future__ import annotations

from actilo.runtime import call_on_desktop


def request_approval(runtime, tool: str, arguments: dict, description: str) -> dict:
    """Return TRUSTED when local trust already covers the call, else file a signed request."""
    normalized = runtime.normalize(tool, arguments)
    scope = call_on_desktop(runtime.scope_resolver, tool, normalized, runtime.current())
    risk = runtime.policy.risk(tool, normalized, scope)
    network_origins = runtime.policy.network_origins(tool, normalized, scope)
    if runtime.policy.trust and runtime.policy.trust.automatic() and (risk < 3 or runtime.policy.allow_r3):
        return {"status": "TRUSTED", "risk": risk, "approval_required": False,
                "authorization_scope": runtime.policy.trust.status(),
                "operator_guidance": "Local automatic approval is enabled. Check Session.full_access for the current grant. It persists across restarts and reconnects until the local operator disables it."}
    if risk == 2 and runtime.policy.trusted(runtime.current().session_id, tool, normalized, scope) and not network_origins:
        return {"status": "TRUSTED", "risk": risk, "approval_required": False,
                "authorization_scope": scope,
                "operator_guidance": "The local operator approved this client session and application scope. Use matching tools directly. Other applications and network destinations require their own grant."}
    request = runtime.policy.approvals.request(runtime.current().session_id, tool, normalized, risk, description,
                                              authorization_scope=scope, network_origins=network_origins)
    from actilo.infrastructure.operator_ui import notify_operator
    notified = notify_operator(request["request_id"])
    return {"status": "NEEDS_APPROVAL", "request_id": request["request_id"], "risk": risk,
            "expires_at": request["expires_at"], "scope": request["scope"],
            "authorization_scope": scope, "network_origins": network_origins,
            "operator_ui_opened": notified,
            "operator_guidance": "The local operator can select Approve once, or enable Always automatic for ongoing access. Only the local operator can approve requests or change approval settings.",
            "operator_command": f"actilo approve {request['request_id']}"}
