# Credits

## AI involvement

Parts of this repository were written or modified with the help of an AI assistant
(Claude, by Anthropic). AI-assisted changes are marked in their commit messages with
`[AI-assisted: Claude]`, not only through the commit author.

| Change | Files | AI involvement |
|--------|-------|----------------|
| Fix infinite recursion in the `list_installed_packages` MCP tool (name shadowing) + regression test | `src/python_mcp/server.py`, `tests/test_basic.py` | Written by Claude (AI), reviewed and requested by the maintainer |
| Explicit `name` and human-readable `title` for the four MCP tools | `src/python_mcp/server.py` | Written by Claude (AI), requested by the maintainer |
