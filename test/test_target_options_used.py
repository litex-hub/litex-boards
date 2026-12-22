#
# This file is part of LiteX-Boards.
#
# SPDX-License-Identifier: BSD-2-Clause

"""Check that the options declared by the targets are used: an option only declared is accepted by the
command line but silently ignored."""

import ast

from pathlib import Path

import pytest

TARGETS_DIR = Path(__file__).resolve().parent.parent / "litex_boards" / "targets"

# Options accepted but not used by the targets: the feature is always enabled.
UNUSED_OPTIONS = {
    "alchitry_cu"           : {"--with-led-chaser"},
    "antmicro_artix_dc_scm" : {"--with-sdram"},
    "machdyne_krote"        : {"--with-led-chaser"},
}

# Destinations used by the LiteX parser (parser.soc_argdict).
PARSER_DESTS = {"uart_name"}

# Helpers ------------------------------------------------------------------------------------------

def get_target_names():
    return sorted(p.stem for p in TARGETS_DIR.glob("*.py") if p.stem != "__init__")

def get_target_options(name):
    """Return the options declared by a target as {option: (dest, action)}."""
    options = {}
    for node in ast.walk(ast.parse((TARGETS_DIR / f"{name}.py").read_text())):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in ["add_argument", "add_target_argument"]:
            continue
        flags = [a.value for a in node.args if isinstance(a, ast.Constant) and str(a.value).startswith("--")]
        if not flags:
            continue
        keywords = {k.arg: k.value.value for k in node.keywords if isinstance(k.value, ast.Constant)}
        dest     = keywords.get("dest", flags[0][2:].replace("-", "_"))
        options[flags[0]] = (dest, keywords.get("action"))
    return options

# Tests --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", get_target_names())
def test_target_options_are_used(name):
    tree = ast.parse((TARGETS_DIR / f"{name}.py").read_text())
    used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "args"}
    unused = {option for option, (dest, _) in get_target_options(name).items() if dest not in used | PARSER_DESTS}
    assert unused == UNUSED_OPTIONS.get(name, set())
