# Redirect - REST API Code Generator

Redirect reads database DDL or ORM model source and generates REST API starter
code locally from framework templates. It does not send schemas or generation
requests to an AI service.

## Supported options

- **Schema formats:** SQL DDL (`.sql`), Prisma (`.prisma`), Drizzle and TypeORM
  (`.ts`), Sequelize (`.js` or `.ts`), SQLAlchemy and Django (`.py`), and
  Entity Framework Core (`.cs`)
- **Database dialects:** PostgreSQL, MySQL/MariaDB, SQLite, SQL Server, and
  Oracle
- **Frameworks:** Flask, FastAPI, and Express.js
- **HTTP methods:** GET, POST, PUT, PATCH, DELETE
- **Authentication:** Session, Token (JWT), OAuth user-info endpoint, and API key
- **Output:** one selected endpoint or a full CRUD module; Flask and FastAPI also
  support generated test files

The UI disables output modes that a selected framework does not support. The
generator parses common table/column declarations from the uploaded source,
then renders source files and integration notes from maintained Jinja templates.
SQL DDL is parsed using SQLGlot; ORM source files are parsed without executing
the uploaded code. Model parsers cover conventional model/entity declarations;
verify inferred table names when the ORM normally derives names from project
configuration. Unsupported frameworks, output modes, methods, and database
dialects are rejected rather than sent to a fallback generator.

## Setup

Requirements: Python 3.9+ and pip.

```bash
python -m venv venv
# Windows: venv\Scripts\activate
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

Set the application environment before starting:

```env
FLASK_ENV=development
SECRET_KEY=replace-with-a-long-random-secret
DATABASE_URL=sqlite:///redirect.db
```

Run the app:

```bash
flask --app app run
```

For production, set `FLASK_ENV=production` and use a production database URL.
Database migrations run with `flask --app app db upgrade`.

## Use

1. Upload a supported schema/model file, or load the sample schema.
2. Select a table, HTTP method, authentication mode, framework, database, and output mode.
3. Generate, inspect the generated files and notes, then copy or download them.

Generated code is a starting point: configure the database driver and connection
URL listed in its notes, along with the selected authentication provider's
environment variables and middleware. Flask and FastAPI output uses SQLAlchemy
Core; Express.js output uses Knex to adapt queries to the selected dialect.

## API

`POST /api/upload` accepts a supported schema/model source file as multipart
form data. The active project belongs to the current browser session.

`POST /api/generate-code` accepts JSON:

```json
{
  "table_name": "users",
  "method": "GET",
  "auth_mode": "Token",
  "language": "FastAPI",
  "database_dialect": "postgresql",
  "output_mode": "endpoint"
}
```

`database_dialect` may be `postgresql`, `mysql`, `sqlite`, `sqlserver`, or
`oracle`. `output_mode` may be `endpoint`, `crud`, or `tests` where supported.
The response includes a `files` array (`name` and `code`) and `notes` for
integration. Generation is rate-limited to 30 requests per minute.

Other endpoints:

- `POST /api/sample-upload` loads the sample schema.
- `GET /api/project/<project_id>` returns the session-owned project.
- `DELETE /api/project/<project_id>` deletes a project.
- `POST /api/cleanup` or `POST /api/cleanup/<project_id>` explicitly closes it.
- `GET /health` checks database availability.

All state-changing requests require the CSRF token provided by the page in the
`X-CSRF-Token` header.

## Tests

```bash
pytest
```

The tests cover SQL and ORM schema parsing, all supported database dialects,
generated framework/auth/method combinations, generated Flask/FastAPI tests,
uploads, generation errors, ownership checks, and rate limiting.
