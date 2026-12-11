# Redirect - REST API Code Generator

Redirect reads a SQL or Prisma schema and generates REST API starter code locally
from framework templates. It does not send schemas or generation requests to an
AI service.

## Supported options

- **Schema formats:** `.sql` and `.prisma`
- **Frameworks:** Flask, FastAPI, and Express.js
- **HTTP methods:** GET, POST, PUT, PATCH, DELETE
- **Authentication:** Session, Token (JWT), OAuth user-info endpoint, and API key
- **Output:** one selected endpoint or a full CRUD module; Flask and FastAPI also
  support generated test files

The UI disables output modes that a selected framework does not support. The
generator parses table/column metadata from the uploaded schema, then renders
source files and integration notes from maintained Jinja templates. Unsupported
frameworks, output modes, methods, and authentication modes are rejected rather
than sent to a fallback generator.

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

1. Upload a `.sql` or `.prisma` schema, or load the sample schema.
2. Select a table, HTTP method, authentication mode, framework, and output mode.
3. Generate, inspect the generated files and notes, then copy or download them.

Generated code is a starting point: configure its database connection and the
selected authentication provider's environment variables and middleware for
your application. Generated database examples use PostgreSQL-compatible SQL.

## API

`POST /api/upload` accepts a schema file as multipart form data. The active
project belongs to the current browser session.

`POST /api/generate-code` accepts JSON:

```json
{
  "table_name": "users",
  "method": "GET",
  "auth_mode": "Token",
  "language": "FastAPI",
  "output_mode": "endpoint"
}
```

`output_mode` may be `endpoint`, `crud`, or `tests` where supported. The response
includes a `files` array (`name` and `code`) and `notes` for integration.
Generation is rate-limited to 30 requests per minute.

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

The tests cover schema parsing, generated framework/auth/method combinations,
generated Flask/FastAPI tests, uploads, generation errors, ownership checks, and
rate limiting.
