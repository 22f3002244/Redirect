import os
import uuid
from datetime import datetime, timedelta

from dotenv import load_dotenv
from flask import Blueprint, current_app, jsonify, render_template, request, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from sqlalchemy import text
from werkzeug.utils import secure_filename

from generator import DATABASE_DIALECTS, FRAMEWORKS, GenerationError, find_table, parse_schema, render
from models.db import Project, db

load_dotenv()

main = Blueprint("main", __name__)
limiter = Limiter(key_func=get_remote_address, default_limits=[])

ALLOWED_EXTENSIONS = {"sql", "prisma", "ts", "js", "py", "cs"}
MAX_FILE_SIZE = 5 * 1024 * 1024
PROJECT_TTL = timedelta(hours=24)
SAMPLE_SCHEMA = """CREATE TABLE users (
    id INT PRIMARY KEY,
    username VARCHAR(50) NOT NULL,
    email VARCHAR(100) NOT NULL
);

CREATE TABLE posts (
    id INT PRIMARY KEY,
    user_id INT NOT NULL,
    title VARCHAR(200) NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);"""


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def purge_expired_projects():
    cutoff = datetime.utcnow() - PROJECT_TTL
    Project.query.filter(Project.created_at < cutoff).delete(synchronize_session=False)
    db.session.commit()


def csrf_is_valid():
    return (
        current_app.config.get("TESTING")
        or request.headers.get("X-CSRF-Token") == session.get("csrf_token")
    )


def csrf_error():
    if not csrf_is_valid():
        return jsonify({"success": False, "error": "Invalid security token"}), 403
    return None


def get_session_user_id():
    if "user_id" not in session:
        session["user_id"] = str(uuid.uuid4())
    return session["user_id"]


def verify_project_owner(project_id, user_id=None):
    if not project_id:
        return None, (jsonify({"success": False, "error": "Project ID required"}), 400)
    project = Project.query.filter_by(project_id=project_id).first()
    if not project:
        return None, (jsonify({"success": False, "error": "Project not found"}), 404)
    current_user_id = user_id or get_session_user_id()
    if project.owner_id and project.owner_id != current_user_id:
        return None, (
            jsonify({
                "success": False,
                "error": "Forbidden: You do not have permission to access this project",
            }),
            403,
        )
    return project, None


def session_project(project_id=None):
    user_id = get_session_user_id()
    target_id = project_id or session.get("current_project_id")
    if not target_id:
        return None
    project = Project.query.filter_by(project_id=target_id).first()
    if not project:
        return None
    if project.owner_id and project.owner_id != user_id:
        return None
    return project


def table_names(content, extension):
    return [table.name for table in parse_schema(content, extension).values()]


@main.route("/")
def home():
    session.setdefault("csrf_token", os.urandom(24).hex())
    get_session_user_id()
    return render_template("home.html")


@main.route("/generate")
def generator():
    project_id = request.args.get("project_id")
    schema_preview = ""
    tables = []

    if project_id:
        project, err_response = verify_project_owner(project_id)
        if err_response:
            return err_response
        session["current_project_id"] = project.project_id
    else:
        project = session_project()
        if project:
            project_id = project.project_id

    session.setdefault("csrf_token", os.urandom(24).hex())
    if project:
        schema_preview = project.file_content[:5000]
        if project.extracted_tables is None:
            project.extracted_tables = table_names(project.file_content, project.file_extension)
            db.session.commit()
        tables = project.extracted_tables or []
    else:
        project_id = None

    return render_template(
        "generator.html",
        tables=tables,
        project_id=project_id,
        schema_preview=schema_preview,
        frameworks=[(name, framework.modes) for name, framework in FRAMEWORKS.items()],
        database_dialects=[(key, value["label"]) for key, value in DATABASE_DIALECTS.items()],
    )


@main.route("/api/project/<project_id>", methods=["GET"])
def get_project(project_id):
    project, err_response = verify_project_owner(project_id)
    if err_response:
        return err_response
    return jsonify({"success": True, "project": project.to_dict()}), 200


@main.route("/api/project/<project_id>", methods=["DELETE"])
def delete_project(project_id):
    error = csrf_error()
    if error:
        return error
    project, err_response = verify_project_owner(project_id)
    if err_response:
        return err_response
    db.session.delete(project)
    db.session.commit()
    if session.get("current_project_id") == project_id:
        session.pop("current_project_id", None)
    return jsonify({"success": True, "message": "Project deleted successfully"}), 200


@main.route("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "ok"}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.warning("Health check database query failed", exc_info=True)
        return jsonify({"status": "error", "database": "unavailable"}), 503


@main.route("/api/generate-code", methods=["POST"])
@limiter.limit("30 per minute")
def generate_code():
    error = csrf_error()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    table_name = data.get("table_name")
    method = data.get("method")
    auth_mode = data.get("auth_mode")
    language = data.get("language")
    output_mode = data.get("output_mode", "endpoint")
    database_dialect = data.get("database_dialect", "postgresql")

    if not all([table_name, method, auth_mode, language]):
        return jsonify({"success": False, "error": "Missing required parameters"}), 400
    if not isinstance(database_dialect, str) or database_dialect not in DATABASE_DIALECTS:
        return jsonify({"success": False, "error": "Unsupported database dialect"}), 400
    project = session_project()
    if not project:
        return jsonify({"success": False, "error": "Project not found or session expired"}), 404
    table = find_table(parse_schema(project.file_content, project.file_extension), table_name)
    if table is None:
        return jsonify({"success": False, "error": "Selected table was not found in the schema"}), 400
    try:
        result = render(language, table, method, auth_mode, output_mode, database_dialect)
    except GenerationError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    return jsonify({"success": True, **result}), 200


def create_project(filename, content, extension, tables):
    old_project = session_project()
    if old_project:
        db.session.delete(old_project)
    project = Project(
        filename=filename,
        file_content=content,
        file_extension=extension,
        extracted_tables=tables,
        owner_id=get_session_user_id(),
    )
    db.session.add(project)
    db.session.commit()
    session["current_project_id"] = project.project_id
    return project


@main.route("/api/upload", methods=["POST"])
@limiter.limit("10 per hour")
def upload_file():
    error = csrf_error()
    if error:
        return error
    try:
        purge_expired_projects()
        if "file" not in request.files:
            return jsonify({"success": False, "error": "No file provided"}), 400
        file = request.files["file"]
        if not file.filename:
            return jsonify({"success": False, "error": "No file selected"}), 400
        if not allowed_file(file.filename):
            return jsonify({"success": False, "error": "File type not allowed"}), 400

        content = file.read()
        if len(content) > MAX_FILE_SIZE:
            return jsonify({"success": False, "error": "File size exceeds 5MB limit"}), 400
        try:
            content_str = content.decode("utf-8")
        except UnicodeDecodeError:
            return jsonify({"success": False, "error": "File must be UTF-8 encoded"}), 400

        filename = secure_filename(file.filename)
        extension = filename.rsplit(".", 1)[1].lower()
        tables = table_names(content_str, extension)
        if not tables:
            return jsonify({"success": False, "error": "No tables found in schema"}), 400
        project = create_project(filename, content_str, extension, tables)
        return jsonify({
            "success": True,
            "project_id": project.project_id,
            "filename": project.filename,
            "message": "File uploaded successfully",
        }), 201
    except Exception as exc:
        db.session.rollback()
        return jsonify({"success": False, "error": str(exc)}), 500


@main.route("/api/sample-upload", methods=["POST"])
@limiter.limit("10 per hour")
def sample_upload():
    error = csrf_error()
    if error:
        return error
    try:
        purge_expired_projects()
        project = create_project("sample.sql", SAMPLE_SCHEMA, "sql", ["users", "posts"])
        return jsonify({
            "success": True,
            "project_id": project.project_id,
            "filename": project.filename,
            "message": "Sample schema loaded",
        }), 201
    except Exception as exc:
        db.session.rollback()
        return jsonify({"success": False, "error": str(exc)}), 500


@main.route("/api/cleanup", methods=["POST"])
@main.route("/api/cleanup/<project_id>", methods=["POST"])
def cleanup_project(project_id=None):
    error = csrf_error()
    if error:
        return error
    target_id = project_id or session.get("current_project_id")
    if target_id:
        project, err_response = verify_project_owner(target_id)
        if err_response:
            return err_response
        db.session.delete(project)
        db.session.commit()
    session.pop("current_project_id", None)
    return jsonify({"success": True, "message": "Cleanup successful"}), 200
