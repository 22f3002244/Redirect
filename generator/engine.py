import json
import re
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

TEMPLATES = Path(__file__).parent / "templates"
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
MODES = ("endpoint", "crud", "tests")
AUTH_KEYS = {
    "Session": "session",
    "Token": "token",
    "OAuth (Google/GitHub login)": "oauth",
    "API Keys": "apikey",
}


class GenerationError(ValueError):
    pass


@dataclass(frozen=True)
class Framework:
    key: str
    extension: str
    module: str
    modes: tuple = ("endpoint", "crud", "tests")
    tests: str = ""


FRAMEWORKS = {
    "Flask": Framework("flask", "py", "{slug}_routes", tests="python_tests.j2"),
    "FastAPI": Framework("fastapi", "py", "{slug}_router", tests="python_tests.j2"),
    "Express.js": Framework("express", "js", "{slug}.routes", modes=("endpoint", "crud")),
}


def pyrepr(value):
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(k)}: {pyrepr(v)}" for k, v in value.items()) + "}"
    return json.dumps(value)


def pytype(column):
    return {"int": "int", "float": "float", "bool": "bool", "json": "Any"}.get(column.category, "str")


env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
    undefined=StrictUndefined,
)
env.filters.update(jsonlist=json.dumps, pyrepr=pyrepr, pytype=pytype)


def samples(columns, changed=False):
    values = {}
    for column in columns:
        if column.category == "int":
            values[column.name] = 2 if changed else 1
        elif column.category == "float":
            values[column.name] = 2.5 if changed else 1.5
        elif column.category == "bool":
            values[column.name] = not changed
        elif column.category == "json":
            values[column.name] = "{}"
        else:
            values[column.name] = "updated" if changed else "sample"
    return values


def sqlite_ddl(table):
    pk = table.pk
    parts = []
    for column in table.columns:
        affinity = {"int": "INTEGER", "float": "REAL", "bool": "INTEGER"}.get(column.category, "TEXT")
        if column.name == pk.name and column.auto and column.category == "int":
            parts.append(f"{column.name} INTEGER PRIMARY KEY AUTOINCREMENT")
            continue
        part = f"{column.name} {affinity}"
        if column.name == pk.name:
            part += " PRIMARY KEY"
        elif column.required:
            part += " NOT NULL"
        parts.append(part)
    return f"CREATE TABLE {table.name} ({', '.join(parts)})"


def _clean(source):
    return re.sub(r"\n{4,}", "\n\n\n", source).strip() + "\n"


def render(framework_name, table, method, auth_name, mode):
    framework = FRAMEWORKS.get(framework_name)
    if framework is None:
        raise GenerationError("Framework is not supported yet")
    if method not in METHODS:
        raise GenerationError("Invalid HTTP method")
    auth_key = AUTH_KEYS.get(auth_name)
    if auth_key is None:
        raise GenerationError("Invalid authentication mode")
    if mode not in MODES:
        raise GenerationError("Invalid output mode")
    if mode not in framework.modes:
        raise GenerationError(f"{framework_name} does not support the {mode} output mode yet")

    methods = list(METHODS) if mode == "crud" else [method]
    module = framework.module.format(slug=table.slug)
    body_methods = bool(set(methods) & {"POST", "PUT", "PATCH"})
    optional = (
        ("POST" in methods and any(not c.required for c in table.writable))
        or ("PUT" in methods and any(not c.required for c in table.updatable))
        or ("PATCH" in methods and bool(table.updatable))
    )
    uses_any = body_methods and any(c.category == "json" for c in table.writable)
    context = {
        "framework_key": framework.key,
        "table": table,
        "method": method,
        "methods": methods,
        "mode": mode,
        "auth_key": auth_key,
        "module": module,
        "has_body": body_methods,
        "writes": methods != ["GET"],
        "typing_names": [n for n, needed in (("Any", uses_any), ("Optional", optional)) if needed],
        "sample": samples(table.writable),
        "changed": samples(table.updatable, True),
        "ddl": sqlite_ddl(table),
    }
    files = [{
        "name": f"{module}.{framework.extension}",
        "code": _clean(env.get_template(f"{framework.key}/main.j2").render(context)),
    }]
    if mode == "tests":
        files.append({
            "name": f"test_{module}.{framework.extension}",
            "code": _clean(env.get_template(framework.tests).render(context)),
        })
    notes = [
        line.strip()
        for line in env.get_template(f"{framework.key}/notes.j2").render(context).splitlines()
        if line.strip()
    ]
    return {"files": files, "notes": notes, "language": framework_name, "output_mode": mode}
