import ast
import subprocess
import sys

import pytest

from generator import FRAMEWORKS, GenerationError, find_table, parse_schema, render
from generator.engine import AUTH_KEYS, METHODS

SCHEMA = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTO_INCREMENT,
    username VARCHAR(50) NOT NULL UNIQUE,
    email VARCHAR(100) NOT NULL,
    age INT,
    active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

PRISMA = """
model Post {
  id        Int     @id @default(autoincrement())
  title     String
  published Boolean @default(false)
  author    User    @relation(fields: [authorId], references: [id])
  authorId  Int
}
"""


@pytest.fixture(scope="module")
def users():
    return find_table(parse_schema(SCHEMA, "sql"), "users")


def test_sql_schema_is_parsed(users):
    assert users.pk.name == "id"
    assert users.pk.auto
    assert users.names == ["id", "username", "email", "age", "active", "created_at"]
    assert users.required_names == ["username", "email"]
    assert "id" not in users.writable_names


def test_prisma_schema_is_parsed():
    post = find_table(parse_schema(PRISMA, "prisma"), "Post")
    assert post.names == ["id", "title", "published", "authorId"]
    assert post.required_names == ["title", "authorId"]


def test_invalid_sql_yields_no_tables():
    assert parse_schema("THIS IS NOT SQL 12345!@#", "sql") == {}


@pytest.mark.parametrize("framework", list(FRAMEWORKS))
@pytest.mark.parametrize("auth", list(AUTH_KEYS))
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("mode", ["endpoint", "crud"])
def test_outputs_render(users, framework, auth, method, mode):
    result = render(framework, users, method, auth, mode)
    assert result["notes"]
    for file in result["files"]:
        assert file["code"].strip()
        if file["name"].endswith(".py"):
            ast.parse(file["code"])


def test_unsupported_mode_is_rejected(users):
    with pytest.raises(GenerationError):
        render("Express.js", users, "GET", "Token", "tests")


E2E_CASES = [(f, m, "Session") for f in ("Flask", "FastAPI") for m in METHODS] + [
    (f, "GET", a) for f in ("Flask", "FastAPI") for a in ("Token", "OAuth (Google/GitHub login)", "API Keys")
]


@pytest.mark.parametrize("framework,method,auth", E2E_CASES)
def test_generated_tests_pass(tmp_path, users, framework, method, auth):
    for name in ("flask", "fastapi", "httpx", "jwt", "requests", "itsdangerous", "sqlalchemy"):
        pytest.importorskip(name)
    if auth == "Token":
        import jwt

        if not hasattr(jwt, "encode"):
            pytest.skip("PyJWT is not installed")
    result = render(framework, users, method, auth, "tests")
    for file in result["files"]:
        (tmp_path / file["name"]).write_text(file["code"])
    process = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert process.returncode == 0, process.stdout + process.stderr
