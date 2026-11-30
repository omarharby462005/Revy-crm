import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask
from flask_login import LoginManager
from flask_migrate import Migrate

from config import Config
from models.models import User, db
from routes.dashboard_routes import dashboard_bp

from routes.page_routes import pages_bp
from routes.platform_routes import platforms_bp
from routes.user_routes import users_bp
from routes.webhook_routes import webhook_bp


def setup_app_logging(app):
    level_name = str(app.config.get("LOG_LEVEL", "INFO")).upper()
    log_level = getattr(logging, level_name, logging.INFO)
    log_format = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    logging.basicConfig(level=log_level, format=log_format)

    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    log_file = (log_dir / "revy.log").resolve()

    if not any(
        isinstance(handler, RotatingFileHandler)
        and handler.baseFilename == str(log_file)
        for handler in app.logger.handlers
    ):
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(log_level)
        file_handler.setFormatter(logging.Formatter(log_format))
        app.logger.addHandler(file_handler)

    app.logger.setLevel(log_level)


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.config["SECRET_KEY"] = app.config.get("SECRET_KEY") or os.getenv("SECRET_KEY")
    app.config["LOGIN_DISABLED"] = os.getenv("REVY_LOCAL_NO_LOGIN") == "1"
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Configure SECRET_KEY before starting Revy.")

    setup_app_logging(app)
    db.init_app(app)
    from utils.timeutils import fmt_local
    app.add_template_filter(lambda dt, fmt="%Y-%m-%d %H:%M": fmt_local(dt, fmt, default="—"), "local_dt")

    Migrate(app, db)

    login_manager = LoginManager()
   
    login_manager.login_message = "يرجى تسجيل الدخول للوصول إلى هذه الصفحة"
    login_manager.login_message_category = "warning"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            return None
        return db.session.get(User, user_id)

    
    app.register_blueprint(users_bp)
    app.register_blueprint(platforms_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(webhook_bp)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(port=5000)
