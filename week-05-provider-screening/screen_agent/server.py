"""MCP server: the model's only way to read the lists.

Three read-only tools. Each answer carries the list's release, the date it covers up to and the
file's hash, so whatever the model writes can be checked against what the tool really said.

Run it on its own to try it in the MCP Inspector:
    python -m screen_agent.server --db lists/lists.db
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from mcp.server import MCPServer

from screen_agent import lists as L

mcp = MCPServer("healthcare-list-screening")
_db = None


def db():
    global _db
    if _db is None:
        _db = L.connect(Path(os.environ["SCREEN_LISTS_DB"]), read_only=True)
    return _db


@mcp.tool()
def list_versions() -> dict:
    """List the public lists this server holds and which release of each is in use.

    Returns, per list: its name, publisher, release label, the date the release covers up to,
    when it was loaded, the number of rows and the first 12 characters of the file's SHA-256.
    Quote the release label and covers_through date in every finding."""
    return {"lists": [{k: rel[k] for k in ("list_id", "name", "publisher", "source_url", "version", "release_label",
                                           "published", "covers_through", "rows", "sha256", "loaded_at", "synthetic")}
                      for rel in L.current_releases(db()).values()]}


@mcp.tool()
def search_exclusions(npi: str | None = None, last_name: str | None = None, first_name: str | None = None,
                      business_name: str | None = None) -> dict:
    """Search the HHS-OIG List of Excluded Individuals/Entities (LEIE), current release.

    Give any of:
    - npi: a 10-digit NPI. Many LEIE rows have no NPI (0000000000), so an NPI search alone is not enough.
    - last_name and first_name: a person. The last name must match exactly (accents and punctuation ignored);
      the first name matches on its first three letters. Search again with any other first name the person
      may go by (a nickname or full form), because the list holds the name OIG knew at the time.
    - business_name: a lab or other business. Matches when every distinctive word of the name is in the
      listed business name.
    Returns every matching row with its row_id (list/release/line), what it matched on, and the row itself.
    A row is evidence for a person to check, not a decision."""
    return L.search_exclusions(db(), npi=npi, last_name=last_name, first_name=first_name, business_name=business_name)


@mcp.tool()
def check_npi(npi: str) -> dict:
    """Check one NPI: is its check digit valid, and is it on the current NPPES Deactivated NPI Report?

    Returns check_digit_ok, deactivated, the deactivation row (row_id and date) if there is one, and the release.
    If check_digit_ok is false the NPI was misread or mistyped, and it can't be screened by NPI."""
    return L.check_npi(db(), npi)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    os.environ["SCREEN_LISTS_DB"] = str(Path(args.db).resolve())
    mcp.run()   # stdio


if __name__ == "__main__":
    main()
