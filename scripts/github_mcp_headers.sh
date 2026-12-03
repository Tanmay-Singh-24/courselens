#!/bin/sh
# headersHelper for the `github` server in .mcp.json. Claude Code runs it on every
# connect and merges the JSON it prints into that server's static headers.
# The token comes from the macOS Keychain, so it is never in a file, an environment
# variable or shell history. Store it once with:
#   security add-generic-password -a "$USER" -s courselens-github-mcp -w

# Read the token; a missing, empty, locked or denied item stops here with a message.
token=$(security find-generic-password -s courselens-github-mcp -w 2>/dev/null)
if [ -z "$token" ]; then
  echo "github MCP: could not read a token from the Keychain item 'courselens-github-mcp'" >&2
  exit 1
fi

# The one JSON object Claude Code expects on stdout: the Authorization header.
printf '{"Authorization": "Bearer %s"}\n' "$token"
