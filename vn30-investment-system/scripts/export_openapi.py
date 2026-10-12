"""OpenAPI contract snapshot: what clients (dashboard, PDF, scripts) rely on.

  python -m scripts.export_openapi            # exit 1 if the API drifted from the snapshot
  python -m scripts.export_openapi --write    # accept the current API as the new contract

--write also writes the full spec to frontend/openapi.json, from which the dashboard's
TypeScript types are generated (npm run gen:api); the check fails if that file drifted.

The contract keeps, per operation, the parameters (name, location, required), request body
and response status codes with their schema references, and per schema the property names
and required fields. Descriptions and examples are ignored so wording edits do not break it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CONTRACT = (
    Path(__file__).resolve().parents[1]
    / "backend"
    / "tests"
    / "contracts"
    / "openapi_contract.json"
)


FRONTEND_SPEC = Path(__file__).resolve().parents[1] / "frontend" / "openapi.json"


def full_spec(spec: dict) -> str:
    return json.dumps(spec, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def _ref(schema: dict | None) -> str | None:
    if not schema:
        return None
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if schema.get("type") == "array":
        return f"array[{_ref(schema.get('items'))}]"
    if "anyOf" in schema:
        return "|".join(str(_ref(s) or s.get("type")) for s in schema["anyOf"])
    return schema.get("type")


def contract(spec: dict) -> dict:
    operations = {}
    for path, methods in sorted(spec["paths"].items()):
        for method, op in sorted(methods.items()):
            body = (op.get("requestBody") or {}).get("content", {})
            operations[f"{method.upper()} {path}"] = {
                "parameters": sorted(
                    f"{p['in']}:{p['name']}{'!' if p.get('required') else ''}"
                    for p in op.get("parameters", [])
                ),
                "request": {media: _ref(c.get("schema")) for media, c in sorted(body.items())},
                "responses": {
                    status: _ref(
                        (response.get("content") or {}).get("application/json", {}).get("schema")
                    )
                    for status, response in sorted(op["responses"].items())
                },
            }
    schemas = {
        name: {
            "properties": sorted(schema.get("properties", {})),
            "required": sorted(schema.get("required", [])),
        }
        for name, schema in sorted(spec["components"]["schemas"].items())
    }
    return {"operations": operations, "schemas": schemas}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.export_openapi")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    from backend.app.api.main import app

    spec = app.openapi()
    current = contract(spec)
    if args.write:
        CONTRACT.parent.mkdir(parents=True, exist_ok=True)
        CONTRACT.write_text(json.dumps(current, indent=1, ensure_ascii=False) + "\n", "utf-8")
        FRONTEND_SPEC.write_text(full_spec(spec), encoding="utf-8")
        print(f"-> {CONTRACT.name} ({len(current['operations'])} operations), {FRONTEND_SPEC.name}")
        return 0
    stored = json.loads(CONTRACT.read_text(encoding="utf-8"))
    frontend_ok = FRONTEND_SPEC.exists() and FRONTEND_SPEC.read_text(encoding="utf-8") == full_spec(
        spec
    )
    if not frontend_ok:
        print("changed: frontend/openapi.json (python -m scripts.export_openapi --write)")
    if stored == current and frontend_ok:
        print("OpenAPI contract unchanged")
        return 0
    for key in sorted(set(stored["operations"]) | set(current["operations"])):
        if stored["operations"].get(key) != current["operations"].get(key):
            print("changed:", key)
    for key in sorted(set(stored["schemas"]) | set(current["schemas"])):
        if stored["schemas"].get(key) != current["schemas"].get(key):
            print("changed schema:", key)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
