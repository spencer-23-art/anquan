import os
from pathlib import Path
from dotenv import load_dotenv

APP_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(APP_DIR / '.env')

DATA = Path(os.getenv('EDU_DATA_DIR', str(APP_DIR / 'data' / 'edu'))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
FILES = DATA / 'files'
FILES.mkdir(parents=True, exist_ok=True)
TEMP = DATA / 'temp'
TEMP.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv('EDU_DATABASE_URL', 'sqlite:///' + (DATA / 'edu.db').as_posix())
SECURE_COOKIE = os.getenv('EDU_SECURE_COOKIE', os.getenv('SECURE_COOKIE', '0')) == '1'
PUBLIC_ORIGIN = os.getenv('EDU_PUBLIC_ORIGIN', os.getenv('PUBLIC_ORIGIN', '')).rstrip('/')

_raw_base = os.getenv('EDU_BASE_PATH', os.getenv('VITE_BASE_PATH', '')).strip()
BASE_PATH = '' if _raw_base in ('', '/') else '/' + _raw_base.strip('/')

COOKIE = 'edu_session'
