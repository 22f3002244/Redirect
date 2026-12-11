# Redirect - REST API Code Generator

Redirect reads database DDL or ORM model source and generates REST API starter
code locally from framework templates. It does not send schemas or generation
requests to an AI service.

## Supported options

- **Schema formats:** UTF-8 text sources: SQL DDL (`.sql`), Prisma (`.prisma`),
  Drizzle and TypeORM (`.ts`), Sequelize (`.js` or `.ts`), SQLAlchemy and Django
  (`.py`), and Entity Framework Core (`.cs`)
- **Database dialects:** PostgreSQL, MySQL/MariaDB, SQLite, SQL Server, and
  Oracle
- **HTTP methods:** GET (read/list), POST (create), PUT (replace), PATCH
  (partial update), and DELETE
- **Authentication:** Session cookie, JWT bearer token, OAuth bearer token
  validated against a configurable user-info endpoint, and API key via
  `X-API-Key`
- **Output:** one endpoint, a complete CRUD module, or generated tests; outputs
  use the selected framework's native source format and include integration notes

Every listed framework supports each database dialect, HTTP method,
authentication mode, and output mode above. The database selector chooses the
target dialect for generated connection and query code; it does not have to
match the source schema's original database.

Uploads are UTF-8 schema/model source files up to 5 MB, not live connections or
binary database files and backups (for example, `.db`, `.sqlite`, `.bak`, or
`.dmp`). The generator parses common table/column declarations from uploaded
text and renders source files and integration notes from maintained templates.
SQL DDL is parsed using SQLGlot; ORM source files are parsed without executing
the uploaded code. Model parsers cover conventional declarations; verify
inferred table names when the ORM normally derives names from project
configuration. Unsupported formats, methods, or database dialects are rejected
rather than sent to a fallback generator.

## Supported frameworks

- **JavaScript / TypeScript:** Express.js, NestJS, Fastify, Koa.js, Hapi.js,
  AdonisJS, Meteor.js, Sails.js, LoopBack, FeathersJS, Hono, Nitro, Encore.ts
- **Python:** Django, Django REST Framework (DRF), Flask, FastAPI, Tornado,
  Pyramid, Falcon, Sanic, Bottle, Litestar, CherryPy, Hug
- **Java:** Spring Boot, Spring MVC, Spring Framework, Jakarta EE, Quarkus,
  Micronaut, Vert.x, Play Framework, Dropwizard, Helidon, Grails, JHipster
- **C#:** ASP.NET Core, ASP.NET MVC, ASP.NET Web API, NancyFX, ServiceStack,
  Orleans, ABP Framework
- **PHP:** Laravel, Symfony, CodeIgniter, CakePHP, Yii, Laminas, Slim, Phalcon,
  Lumen, Spiral
- **Ruby:** Ruby on Rails, Sinatra, Hanami, Grape, Roda, Padrino
- **Go:** Gin, Echo, Fiber, Beego, Buffalo, Revel, Chi, Gorilla Mux, Hertz,
  Kratos
- **Rust:** Actix Web, Axum, Rocket, Warp, Poem, Tide, Salvo
- **C / C++:** Drogon, Crow, Oat++, Pistache, TreeFrog, Wt, CppCMS
- **Kotlin:** Ktor, Spring Boot, http4k, Javalin, Micronaut, Quarkus
- **Scala:** Play Framework, Akka HTTP, http4s, ZIO HTTP, Lift, Finch
- **Elixir:** Phoenix, Plug, Cowboy, Ash Framework
- **Dart:** Serverpod, Dart Frog, Shelf, Angel3
- **Swift:** Vapor, Hummingbird, Kitura
- **Other languages:** R (Plumber, RestRserve); Perl (Mojolicious, Dancer2);
  Clojure (Luminus, Pedestal, Ring); F# (Giraffe, Saturn); Erlang (Cowboy,
  ChicagoBoss); Lua (OpenResty, Lapis); Crystal (Kemal, Lucky); Haskell
  (Yesod, Servant, Scotty); Julia (Genie, Oxygen); Objective-C (Perfect)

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

Generated code is a starting point: configure the framework-appropriate database
driver and connection URL listed in its notes, along with the selected
authentication provider's environment variables and middleware. Each framework
uses its native routing conventions and a database adapter configured for the
selected dialect.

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
`oracle`. `output_mode` may be `endpoint`, `crud`, or `tests`.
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

The tests cover SQL and ORM schema parsing, every database dialect, generated
framework/authentication/HTTP-method/output combinations, uploads, generation
errors, ownership checks, and rate limiting.
