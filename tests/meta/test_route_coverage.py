"""Completeness gate: every app route must be claimed by at least one test.

Routes come from tests/route_inventory.json (regenerate with
tests/tools/list_routes.py). Tests claim routes with
@pytest.mark.route('<pattern as in the inventory>'). Markers are read from the
test sources with `ast`, so this works no matter which tests are collected.
"""
import ast
import json
import pathlib

TESTS = pathlib.Path(__file__).resolve().parents[1]
INVENTORY = json.loads((TESTS / 'route_inventory.json').read_text())


def _module_constants(tree):
    """Module-level NAME = 'str' (incl. 'a' + 'b' / NAME + 'b') assignments."""
    consts = {}
    for stmt in tree.body:
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)):
            value = _const_str(stmt.value, consts)
            if value is not None:
                consts[stmt.targets[0].id] = value
    return consts


def _const_str(node, consts):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return consts.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _const_str(node.left, consts), _const_str(node.right, consts)
        if left is not None and right is not None:
            return left + right
    return None


def claimed_routes():
    claimed = {}
    for path in TESTS.rglob('test_*.py'):
        if '.venv' in path.parts:
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        consts = _module_constants(tree)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == 'route'
                    and isinstance(node.func.value, ast.Attribute)
                    and node.func.value.attr == 'mark'):
                for arg in node.args:
                    value = _const_str(arg, consts)
                    if value is not None:
                        claimed.setdefault(value, []).append(
                            f'{path.relative_to(TESTS)}:{node.lineno}')
    return claimed


def test_every_route_is_covered():
    claimed = claimed_routes()
    missing = sorted({r['pattern'] for r in INVENTORY} - set(claimed))
    assert not missing, (
        f'{len(missing)} route(s) have no test claiming them via '
        f'@pytest.mark.route(...):\n  ' + '\n  '.join(missing))


def test_no_test_claims_an_unknown_route():
    """Catches routes removed/renamed by an upgrade (stale tests)."""
    known = {r['pattern'] for r in INVENTORY}
    stale = {k: v for k, v in claimed_routes().items() if k not in known}
    assert not stale, f'tests claim routes not in the inventory: {stale}'
