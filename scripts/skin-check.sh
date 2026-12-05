#!/bin/bash
# Check the Dark-R bar skins against the installed Omarchy.
#
#   scripts/skin-check.sh
#
# The Dark-R bar widgets copy none of Omarchy's code. Each loads Omarchy's own
# widget from the running shell and restyles it (templates/StockWidget.qml).
# Its manifest names the widget ("skins") and the release it was tried on
# ("testedWith"). Its QML lists, in `contract` and `elementContract`, every
# name the skin reads.
#
# For each skin this checks that the widget file is still there, that every
# listed name is still declared in it or in Omarchy's Ui components, and that
# the widget's settings schema still matches the one the skin's manifest
# offers. It exits 1 when one does not. A failed check costs the Dark-R look
# of that widget, never the widget: the skin turns itself off.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
OMARCHY_PATH=${OMARCHY_PATH:-/usr/share/omarchy}
SHELL_DIR="$OMARCHY_PATH/shell"

if [[ ! -d $SHELL_DIR/plugins ]]; then
  echo "Omarchy shell not found in $SHELL_DIR" >&2
  exit 2
fi

echo "Installed Omarchy: $(omarchy version 2>/dev/null || echo unknown)"

python3 - "$ROOT/plugins" "$SHELL_DIR" <<'PY'
import json, pathlib, re, sys

plugins, shell = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
ui = "".join(f.read_text() for f in sorted((shell / "Ui").glob("*.qml")))
# Item properties every QML element has.
builtin = {"opacity", "visible", "width", "height", "children", "parent"}
status = 0

def declared(name, source):
    return re.search(rf"\b(?:property\s+[\w<>.]+|function|signal)\s+{re.escape(name)}\b", source) \
        or re.search(rf"\brequired\s+property\s+\w+\s+{re.escape(name)}\b", source)

def stock_manifest(stock):
    sibling = stock.with_suffix(".manifest.json")
    return sibling if sibling.exists() else stock.parent / "manifest.json"

for manifest in sorted(plugins.glob("*/manifest.json")):
    data = json.loads(manifest.read_text())
    skins = data.get("omarchy", {}).get("skins")
    if not skins:
        continue
    name = manifest.parent.name
    tested = data["omarchy"].get("testedWith", "?")
    entry = manifest.parent / data["entryPoints"]["barWidget"]
    qml = entry.read_text()
    problems = []

    loaded = re.search(r'\bstock:\s*"([^"]+)"', qml)
    if not loaded or loaded.group(1) != skins:
        problems.append(f"loads {loaded.group(1) if loaded else 'nothing'}, manifest says {skins}")
    stock = shell / skins
    if not stock.exists():
        problems.append(f"{skins} is gone")
    else:
        names = []
        for lst in re.finditer(r"\b(?:element)?[cC]ontract:\s*\[([^\]]*)\]", qml):
            names += re.findall(r'"([^"]+)"', lst.group(1))
        source = stock.read_text() + ui
        gone = [n for n in names if n not in builtin and not declared(n, source)]
        if gone:
            problems.append("reads names Omarchy no longer has: " + " ".join(gone))
        ours = data.get("barWidget", {}).get("schema", [])
        theirs = json.loads(stock_manifest(stock).read_text()).get("barWidget", {}).get("schema", [])
        if ours != theirs:
            problems.append(f"settings schema differs from {stock_manifest(stock).relative_to(shell)}")

    if problems:
        status = 1
        for problem in problems:
            print(f"{name:20} tested with {tested:8} {problem}")
    else:
        print(f"{name:20} tested with {tested:8} contract holds")

sys.exit(status)
PY
