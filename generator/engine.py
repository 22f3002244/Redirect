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
    "NestJS": Framework("nestjs", "ts", "{slug}.controller", modes=("endpoint", "crud")),
    "Fastify": Framework("fastify", "ts", "{slug}.routes", tests="fastify/fastify_tests.j2"),
    "Koa.js": Framework("koa", "js", "{slug}.routes", tests="koa/koa_tests.j2"),
    "Hapi.js": Framework("hapi", "js", "{slug}.routes", tests="hapi/hapi_tests.j2"),
    "AdonisJS": Framework("adonis", "ts", "{slug}_controller", tests="adonis/adonis_tests.j2"),
}

DATABASE_DIALECTS = {
    "postgresql": {
        "label": "PostgreSQL",
        "python_driver": "postgresql+psycopg2",
        "python_package": "psycopg2-binary",
        "knex_client": "pg",
        "node_package": "pg",
        "url_example": "postgresql+psycopg2://user:password@host/database",
        "node_url_example": "postgres://user:password@host/database",
    },
    "mysql": {
        "label": "MySQL / MariaDB",
        "python_driver": "mysql+pymysql",
        "python_package": "PyMySQL",
        "knex_client": "mysql2",
        "node_package": "mysql2",
        "url_example": "mysql://user:password@host/database",
        "node_url_example": "mysql://user:password@host/database",
    },
    "sqlite": {
        "label": "SQLite",
        "python_driver": "sqlite",
        "python_package": "",
        "knex_client": "better-sqlite3",
        "node_package": "better-sqlite3",
        "url_example": "sqlite:///path/to/database.db",
        "node_url_example": "sqlite:///path/to/database.db",
    },
    "sqlserver": {
        "label": "Microsoft SQL Server",
        "python_driver": "mssql+pyodbc",
        "python_package": "pyodbc",
        "knex_client": "mssql",
        "node_package": "mssql",
        "url_example": "mssql+pyodbc://user:password@host/database?driver=ODBC+Driver+18+for+SQL+Server",
        "node_url_example": "mssql://user:password@host:1433/database?encrypt=true",
    },
    "oracle": {
        "label": "Oracle",
        "python_driver": "oracle+oracledb",
        "python_package": "oracledb",
        "knex_client": "oracledb",
        "node_package": "oracledb",
        "url_example": "oracle+oracledb://user:password@host:1521/?service_name=service",
        "node_url_example": "oracle://user:password@host:1521/service",
    },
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


def render(framework_name, table, method, auth_name, mode, database_dialect="postgresql"):
    framework = FRAMEWORKS.get(framework_name)
    if framework is None:
        raise GenerationError("Framework is not supported yet")
    database = DATABASE_DIALECTS.get(database_dialect)
    if database is None:
        raise GenerationError("Unsupported database dialect")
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
        "database": database,
        "database_key": database_dialect,
        "has_body": body_methods,
        "writes": methods != ["GET"],
        "typing_names": [n for n, needed in (("Any", uses_any), ("Optional", optional)) if needed],
        "sample": samples(table.writable),
        "changed": samples(table.updatable, True),
        "ddl": sqlite_ddl(table),
        "test_method": method,
        "test_url": "/" if method in {"GET", "POST"} else "/1",
        "adonis_test_url": f"/{table.slug}" if method in {"GET", "POST"} else f"/{table.slug}/1",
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
    notes.extend(table.notes)
    if not any(column.primary for column in table.columns):
        notes.append("No primary key was detected; generated routes use the first column as the record key.")
    return {
        "files": files,
        "notes": notes,
        "language": framework_name,
        "output_mode": mode,
        "database_dialect": database_dialect,
    }
