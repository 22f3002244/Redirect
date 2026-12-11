import pytest

from app import _normalize_database_url
from conftest import upload


@pytest.mark.parametrize(
    ("database_url", "expected"),
    [
        (
            "postgres://user:password@host/database",
            "postgresql+psycopg2://user:password@host/database",
        ),
        (
            "postgresql://user:password@host/database",
            "postgresql+psycopg2://user:password@host/database",
        ),
        (
            "postgresql+psycopg://user:password@host/database",
            "postgresql+psycopg://user:password@host/database",
        ),
        ("sqlite:///:memory:", "sqlite:///:memory:"),
    ],
)
def test_database_url_uses_available_postgres_driver(database_url, expected):
    assert _normalize_database_url(database_url) == expected


def test_upload_rejects_bad_extension(client):
    response = upload(client, "schema.txt")
    assert response.status_code == 400
    assert response.get_json()["error"] == "File type not allowed"


def test_upload_rejects_non_utf8(client):
    response = upload(client, content=b"\xff\xfe")
    assert response.status_code == 400
    assert response.get_json()["error"] == "File must be UTF-8 encoded"


def test_upload_rejects_files_over_5_mb(client):
    response = upload(client, content=b"x" * (5 * 1024 * 1024 + 1))
    assert response.status_code == 400
    assert response.get_json()["error"] == "File size exceeds 5MB limit"


def test_upload_rejects_schema_without_tables(client):
    response = upload(client, content=b"SELECT 1;")
    assert response.status_code == 400
    assert response.get_json()["error"] == "No tables found in schema"


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        (
            "schema.ts",
            b'export const users = pgTable("users", { id: serial("id").primaryKey() });',
        ),
        (
            "schema.js",
            b'const User = sequelize.define("users", { id: { type: DataTypes.INTEGER, primaryKey: true } });',
        ),
        (
            "schema.py",
            b'class User(Base):\n    __tablename__ = "users"\n    id = Column(Integer, primary_key=True)',
        ),
        (
            "schema.cs",
            b'[Table("users")]\npublic class User {\n    [Key]\n    public int Id { get; set; }\n}',
        ),
    ],
)
def test_upload_accepts_orm_schema_sources(client, filename, content):
    response = upload(client, filename, content)
    assert response.status_code == 201


def test_generation_requires_the_session_project(client):
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "GET",
            "auth_mode": "Token",
            "language": "FastAPI",
        },
    )
    assert response.status_code == 404


def test_generate_returns_files_and_notes(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "GET",
            "auth_mode": "Token",
            "language": "Flask",
        },
    )
    body = response.get_json()
    assert response.status_code == 200
    assert body["files"][0]["name"] == "users_routes.py"
    assert body["notes"]


def test_generate_returns_nestjs_controller(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "POST",
            "auth_mode": "Token",
            "language": "NestJS",
            "database_dialect": "sqlite",
            "output_mode": "crud",
        },
    )
    body = response.get_json()
    assert response.status_code == 200
    assert body["files"][0]["name"] == "users.controller.ts"
    assert '@Controller("users")' in body["files"][0]["code"]
    assert body["database_dialect"] == "sqlite"


def test_generate_returns_fastify_plugin_and_tests(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "GET",
            "auth_mode": "API Keys",
            "language": "Fastify",
            "database_dialect": "sqlite",
            "output_mode": "tests",
        },
    )
    body = response.get_json()
    assert response.status_code == 200
    assert [file["name"] for file in body["files"]] == [
        "users.routes.ts",
        "test_users.routes.ts",
    ]
    assert 'fastify.addHook("preHandler", requireAuth)' in body["files"][0]["code"]


def test_generate_returns_koa_router_and_tests(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "POST",
            "auth_mode": "Session",
            "language": "Koa.js",
            "database_dialect": "mysql",
            "output_mode": "tests",
        },
    )
    body = response.get_json()
    assert response.status_code == 200
    assert [file["name"] for file in body["files"]] == [
        "users.routes.js",
        "test_users.routes.js",
    ]
    assert "router.use(requireAuth)" in body["files"][0]["code"]
    assert body["database_dialect"] == "mysql"


def test_generate_returns_hapi_plugin_and_tests(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "DELETE",
            "auth_mode": "Token",
            "language": "Hapi.js",
            "database_dialect": "oracle",
            "output_mode": "tests",
        },
    )
    body = response.get_json()
    assert response.status_code == 200
    assert [file["name"] for file in body["files"]] == [
        "users.routes.js",
        "test_users.routes.js",
    ]
    assert 'server.ext("onPreHandler"' in body["files"][0]["code"]
    assert body["database_dialect"] == "oracle"


def test_generate_returns_adonis_controller_and_tests(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "POST",
            "auth_mode": "Token",
            "language": "AdonisJS",
            "database_dialect": "postgresql",
            "output_mode": "tests",
        },
    )
    body = response.get_json()
    assert response.status_code == 200
    assert [file["name"] for file in body["files"]] == [
        "users_controller.ts",
        "test_users_controller.ts",
    ]
    assert "class UsersController" in body["files"][0]["code"]
    assert body["database_dialect"] == "postgresql"


@pytest.mark.parametrize("database_dialect", ["postgresql", "mysql", "sqlite", "sqlserver", "oracle"])
def test_generate_accepts_database_dialects(client, database_dialect):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "GET",
            "auth_mode": "Token",
            "language": "FastAPI",
            "database_dialect": database_dialect,
        },
    )
    assert response.status_code == 200
    assert response.get_json()["success"] is True


def test_generate_rejects_unknown_database_dialect(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "GET",
            "auth_mode": "Token",
            "language": "FastAPI",
            "database_dialect": "unknown",
        },
    )
    assert response.status_code == 400


def test_generate_rejects_unsupported_mode_and_framework(client):
    assert upload(client).status_code == 201
    base = {"table_name": "users", "method": "GET", "auth_mode": "Token"}
    assert client.post("/api/generate-code", json={**base, "language": "Gin"}).status_code == 400
    response = client.post(
        "/api/generate-code",
        json={**base, "language": "Express.js", "output_mode": "tests"},
    )
    assert response.status_code == 400


def test_invalid_output_mode_is_rejected(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "GET",
            "auth_mode": "Token",
            "language": "FastAPI",
            "output_mode": "unknown",
        },
    )
    assert response.status_code == 400


def test_generate_code_rejects_empty_and_invalid_parameters(client):
    assert upload(client).status_code == 201
    assert client.post("/api/generate-code", json={}).status_code == 400
    assert client.post(
        "/api/generate-code",
        json={"table_name": "users", "method": "GET"},
    ).status_code == 400
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "users",
            "method": "INVALID_METHOD",
            "auth_mode": "Token",
            "language": "FastAPI",
        },
    )
    assert response.status_code == 400


def test_generation_rejects_unknown_table(client):
    assert upload(client).status_code == 201
    response = client.post(
        "/api/generate-code",
        json={
            "table_name": "unknown",
            "method": "GET",
            "auth_mode": "Token",
            "language": "FastAPI",
        },
    )
    assert response.status_code == 400


def test_health_endpoint_checks_database(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "ok"}


def test_sample_upload_creates_a_project(client):
    response = client.post("/api/sample-upload")
    assert response.status_code == 201
    assert response.get_json()["filename"] == "sample.sql"


def test_project_read_endpoint_is_not_exposed(client):
    assert client.get("/api/project/unknown").status_code == 404


def test_ownership_verification_forbidden(client):
    upload_resp = upload(client)
    assert upload_resp.status_code == 201
    project_id = upload_resp.get_json()["project_id"]
    user_b_client = client.application.test_client()

    assert user_b_client.get(f"/api/project/{project_id}").status_code == 403
    assert user_b_client.delete(f"/api/project/{project_id}").status_code == 403
    assert user_b_client.post(f"/api/cleanup/{project_id}").status_code == 403
    assert user_b_client.get(f"/generate?project_id={project_id}").status_code == 403


def test_ownership_verification_allowed(client):
    upload_resp = upload(client)
    project_id = upload_resp.get_json()["project_id"]

    response = client.get(f"/api/project/{project_id}")
    assert response.status_code == 200
    assert response.get_json()["project"]["project_id"] == project_id

    assert client.delete(f"/api/project/{project_id}").status_code == 200
    assert client.get(f"/api/project/{project_id}").status_code == 404


def test_cleanup_explicit_with_project_id(client):
    upload_resp = upload(client)
    project_id = upload_resp.get_json()["project_id"]

    response = client.post(f"/api/cleanup/{project_id}")
    assert response.status_code == 200
    assert client.get(f"/api/project/{project_id}").status_code == 404


def test_rate_limiter_blocks_31st_call(rate_limited_client):
    assert upload(rate_limited_client).status_code == 201
    payload = {
        "table_name": "users",
        "method": "GET",
        "auth_mode": "Token",
        "language": "Flask",
    }
    for _ in range(30):
        assert rate_limited_client.post("/api/generate-code", json=payload).status_code == 200
    blocked = rate_limited_client.post("/api/generate-code", json=payload)
    assert blocked.status_code == 429
    assert blocked.get_json()["success"] is False
