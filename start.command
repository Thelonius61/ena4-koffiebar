#!/bin/zsh
# ENA4 koffiebar | versie: automatisch-v4.4-public.1
set -eu
cd -- "$(dirname -- "$0")"
if [[ ! -x ".venv/bin/python" ]]; then
  print 'Python-omgeving niet gevonden. Zie README.md.'
  read '?Druk op Enter om af te sluiten.'
  exit 1
fi
exec ".venv/bin/python" server.py "$@"
