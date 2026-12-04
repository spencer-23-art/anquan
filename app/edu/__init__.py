from sqlalchemy import update, inspect, text
from .db import Base, engine, SessionLocal
from .models import Attempt, Enrollment, Job, Project
from . import api_auth, api_people, api_files, api_training, api_exams, api_workspace


def initialize_edu():
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    columns = {column['name'] for column in inspector.get_columns('attempts')}
    people_columns = {column['name'] for column in inspector.get_columns('people')}
    area_tables = ('enrollments', 'assets', 'training_events', 'invitations', 'archives')
    missing_area_tables = [
        tbl for tbl in area_tables
        if 'area_id' not in {col['name'] for col in inspector.get_columns(tbl)}
    ]
    with engine.begin() as connection:
        if 'current_index' not in columns:
            connection.execute(text('ALTER TABLE attempts ADD COLUMN current_index INTEGER'))
        if 'progress_revision' not in columns:
            connection.execute(text('ALTER TABLE attempts ADD COLUMN progress_revision INTEGER NOT NULL DEFAULT 0'))
        if 'medical_asset_id' not in people_columns:
            connection.execute(text('ALTER TABLE people ADD COLUMN medical_asset_id VARCHAR(36)'))
        for tbl in missing_area_tables:
            connection.execute(text(f'ALTER TABLE {tbl} ADD COLUMN area_id INTEGER'))
        for tbl in area_tables:
            connection.execute(text(f'CREATE INDEX IF NOT EXISTS ix_{tbl}_area_id ON {tbl} (area_id)'))
    for model in (Attempt, Enrollment):
        for index in model.__table__.indexes:
            index.create(engine, checkfirst=True)
    with SessionLocal() as db:
        if not db.get(Project, 1):
            db.add(Project(id=1))
        db.execute(
            update(Job)
            .where(Job.kind == 'ocr', Job.status.in_(['queued', 'processing']))
            .values(status='failed', error='服务已重新启动，请重新提交识别')
        )
        db.commit()


def start_edu_warmup():
    api_files.pool.submit(api_files.warm_ocr)


edu_routers = (
    api_auth.router,
    api_people.router,
    api_files.router,
    api_training.router,
    api_exams.router,
    api_workspace.router,
)
