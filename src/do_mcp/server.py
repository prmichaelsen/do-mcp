"""Thin MCP wrapper around DigitalOcean.

Tools are organized by entity surface, not by REST endpoint. Each surface
exposes an `action` param (list / read / create / update) that dispatches to
the right call. Destructive ops live on a separate `*_danger` surface and
require user confirmation via MCP elicitation.
"""

from __future__ import annotations

import logging
import os
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import Context, FastMCP
from pydantic import Field
from pydo import Client

logging.getLogger("azure").setLevel(logging.WARNING)

mcp = FastMCP("do-mcp")


def _client() -> Client:
    token = os.environ.get("DIGITALOCEAN_TOKEN")
    if not token:
        raise RuntimeError("DIGITALOCEAN_TOKEN env var not set")
    return Client(token=token)


async def _confirm(ctx: Context, message: str) -> bool:
    """Ask the user to confirm a destructive action via elicitation.

    Returns True only if the user explicitly accepts.
    """
    result = await ctx.elicit(message=message, schema=None)
    return getattr(result, "action", None) == "accept"


# --- droplet surface -------------------------------------------------------


@mcp.tool()
def droplet(
    action: Literal["list", "read", "create"],
    droplet_id: int | None = None,
    name: str | None = None,
    ssh_key_ids: list[int] | None = None,
    region: str = "sfo3",
    size: str = "s-2vcpu-4gb",
    image: str = "ubuntu-24-04-x64",
    tags: list[str] | None = None,
) -> Any:
    """Droplet operations.

    - list: returns all droplets (no other args).
    - read: requires droplet_id.
    - create: requires name and ssh_key_ids (pass [] for password-only — risky).
              Defaults: ipv6 on, monitoring on, no backups.
    """
    c = _client()

    if action == "list":
        return [
            {
                "id": d["id"],
                "name": d["name"],
                "status": d["status"],
                "region": d["region"]["slug"],
                "size": d["size_slug"],
                "ipv4": next(
                    (n["ip_address"] for n in d["networks"]["v4"] if n["type"] == "public"),
                    None,
                ),
                "tags": d.get("tags", []),
            }
            for d in c.droplets.list().get("droplets", [])
        ]

    if action == "read":
        if droplet_id is None:
            raise ValueError("droplet_id required for action=read")
        return c.droplets.get(droplet_id=droplet_id)["droplet"]

    if action == "create":
        if not name or ssh_key_ids is None:
            raise ValueError("name and ssh_key_ids required for action=create")
        body = {
            "name": name,
            "region": region,
            "size": size,
            "image": image,
            "ssh_keys": ssh_key_ids,
            "backups": False,
            "ipv6": True,
            "monitoring": True,
            "tags": tags or [name],
        }
        d = c.droplets.create(body=body)["droplet"]
        return {"id": d["id"], "name": d["name"], "status": d["status"]}

    raise ValueError(f"unknown action: {action}")


@mcp.tool()
async def droplet_danger(
    ctx: Context,
    action: Literal["delete"],
    droplet_id: Annotated[int, Field(description="Droplet to destroy")],
) -> dict[str, Any]:
    """Destructive droplet operations. Requires user confirmation.

    - delete: permanently destroys the droplet (irreversible).
    """
    if action == "delete":
        c = _client()
        d = c.droplets.get(droplet_id=droplet_id)["droplet"]
        ok = await _confirm(
            ctx,
            f"Permanently DELETE droplet {droplet_id} ({d['name']}, "
            f"{d['size_slug']} in {d['region']['slug']})? This cannot be undone.",
        )
        if not ok:
            return {"status": "cancelled", "droplet_id": droplet_id}
        c.droplets.destroy(droplet_id=droplet_id)
        return {"status": "deleted", "droplet_id": droplet_id}

    raise ValueError(f"unknown action: {action}")


# --- ssh_key surface -------------------------------------------------------


@mcp.tool()
def ssh_key(
    action: Literal["list", "create"],
    name: str | None = None,
    public_key: str | None = None,
) -> Any:
    """SSH key operations.

    - list: returns all keys on the account.
    - create: requires name and public_key.
    """
    c = _client()

    if action == "list":
        return [
            {"id": k["id"], "name": k["name"], "fingerprint": k["fingerprint"]}
            for k in c.ssh_keys.list().get("ssh_keys", [])
        ]

    if action == "create":
        if not name or not public_key:
            raise ValueError("name and public_key required for action=create")
        k = c.ssh_keys.create(body={"name": name, "public_key": public_key})["ssh_key"]
        return {"id": k["id"], "name": k["name"], "fingerprint": k["fingerprint"]}

    raise ValueError(f"unknown action: {action}")


@mcp.tool()
async def ssh_key_danger(
    ctx: Context,
    action: Literal["delete"],
    ssh_key_id: int,
) -> dict[str, Any]:
    """Destructive SSH key operations. Requires user confirmation."""
    if action == "delete":
        c = _client()
        k = c.ssh_keys.get(ssh_key_id=ssh_key_id)["ssh_key"]
        ok = await _confirm(
            ctx, f"DELETE SSH key {ssh_key_id} ({k['name']})? This cannot be undone."
        )
        if not ok:
            return {"status": "cancelled", "ssh_key_id": ssh_key_id}
        c.ssh_keys.delete(ssh_key_id=ssh_key_id)
        return {"status": "deleted", "ssh_key_id": ssh_key_id}

    raise ValueError(f"unknown action: {action}")


# --- project surface -------------------------------------------------------


@mcp.tool()
def project(
    action: Literal["list", "assign"],
    project_id: str | None = None,
    resource_urns: list[str] | None = None,
) -> Any:
    """Project operations.

    - list: returns all projects in the team.
    - assign: requires project_id and resource_urns (e.g. ["do:droplet:12345"]).
    """
    c = _client()

    if action == "list":
        return [
            {
                "id": p["id"],
                "name": p["name"],
                "is_default": p["is_default"],
                "environment": p.get("environment", ""),
            }
            for p in c.projects.list().get("projects", [])
        ]

    if action == "assign":
        if not project_id or not resource_urns:
            raise ValueError("project_id and resource_urns required for action=assign")
        return c.projects.assign_resources(
            project_id=project_id, body={"resources": resource_urns}
        )

    raise ValueError(f"unknown action: {action}")


# --- region / size catalogs ------------------------------------------------


@mcp.tool()
def region(action: Literal["list"]) -> Any:
    """Region catalog."""
    if action == "list":
        return [
            {"slug": r["slug"], "name": r["name"], "available": r["available"]}
            for r in _client().regions.list().get("regions", [])
        ]
    raise ValueError(f"unknown action: {action}")


@mcp.tool()
def size(action: Literal["list"], region: str | None = None) -> Any:
    """Size catalog. Pass region to filter to one region's available sizes."""
    if action == "list":
        sizes = _client().sizes.list(per_page=200).get("sizes", [])
        if region:
            sizes = [s for s in sizes if region in s.get("regions", [])]
        return [
            {
                "slug": s["slug"],
                "memory_mb": s["memory"],
                "vcpus": s["vcpus"],
                "disk_gb": s["disk"],
                "price_monthly": s["price_monthly"],
            }
            for s in sizes
        ]
    raise ValueError(f"unknown action: {action}")


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
