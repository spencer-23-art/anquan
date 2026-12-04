from apscheduler.schedulers.background import BackgroundScheduler

from app.database import SessionLocal
from app.models.work_permit import PermitStatus, WorkPermit
from app.services.permit_clock import permit_now, refresh_permit_status

scheduler = BackgroundScheduler()


def scan_permits():
    """扫描并更新票证状态"""
    db = SessionLocal()
    try:
        now = permit_now()
        active_permits = db.query(WorkPermit).filter(
            WorkPermit.status.in_([PermitStatus.ACTIVE, PermitStatus.WARNING])
        ).all()

        for permit in active_permits:
            refresh_permit_status(permit, now)

        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[Scheduler] 票证扫描异常: {e}")
    finally:
        db.close()


def start_scheduler():
    """启动定时任务"""
    scheduler.add_job(
        scan_permits,
        "interval",
        minutes=1,
        id="permit_scanner",
        replace_existing=True,
    )
    scheduler.start()


def stop_scheduler():
    """停止定时任务"""
    scheduler.shutdown(wait=False)
