from flask import Flask, jsonify
from routes.route import main
from models.db import db
from routes.route import limiter
from flask_limiter.errors import RateLimitExceeded
from flask_migrate import Migrate
import os
from dotenv import load_dotenv

load_dotenv()


def _normalize_database_url(database_url):
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return database_url


def create_app(test_config=None):
    app = Flask(__name__)
    
    # Environment detection
    flask_env = os.getenv("FLASK_ENV", "production")
    
    # Security configurations
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
    if not app.config["SECRET_KEY"]:
        raise ValueError("SECRET_KEY environment variable must be set")
    
    # Database configuration
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL environment variable must be set")
    
    database_url = _normalize_database_url(database_url)
    
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["RATELIMIT_ENABLED"] = flask_env != "testing"
    app.config["TESTING"] = flask_env == "testing"
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
    if not database_url.startswith("sqlite"):
        app.config["SQLALCHEMY_ENGINE_OPTIONS"].update({
            "pool_recycle": 300,
            "pool_size": 2,
            "max_overflow": 0,
        })
    
    # Session configuration
    app.config["SESSION_PERMANENT"] = False
    app.config["SESSION_COOKIE_SECURE"] = flask_env == "production"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    if test_config:
        app.config.update(test_config)
    
    # Initialize extensions
    db.init_app(app)
    Migrate(app, db)
    limiter.init_app(app)

    @app.errorhandler(RateLimitExceeded)
    def handle_rate_limit(e):
        return jsonify({
            "success": False,
            "error": "Rate limit exceeded. Please try again later.",
            "detail": getattr(e, "description", str(e))
        }), 429

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    with app.app_context():
        if flask_env == "development":
            db.create_all()
        print("Database connection established")
    
    # Register blueprints
    app.register_blueprint(main)
    
    return app

if __name__ == '__main__':
    app = create_app()
    debug_mode = os.getenv("FLASK_ENV") == "development"
    app.run(debug=debug_mode, host='0.0.0.0', port=int(os.getenv("PORT", 5000)))