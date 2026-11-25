"""The only import point for the portal client (D-027).

The client is vendored unchanged in `app/vendor/portal_client.py`. When the shared
`roblemon-auth-client` package exists (R-012), change the import below and delete
the vendored file; nothing else in the app imports it.
"""

from typing import cast

from flask import Flask, current_app

from app.vendor.portal_client import PortalClient, PortalError, entitlement, is_entitled

__all__ = ["PortalClient", "PortalError", "entitlement", "init_portal", "is_entitled", "portal"]

_EXTENSION = "portal_client"


def init_portal(app: Flask) -> None:
    app.extensions[_EXTENSION] = PortalClient(
        app.config["PORTAL_URL"], app.config["SSO_CLIENT_ID"], app.config["SSO_CLIENT_SECRET"]
    )


def portal() -> PortalClient:
    return cast(PortalClient, current_app.extensions[_EXTENSION])
