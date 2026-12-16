import pymysql
pymysql.install_as_MySQLdb()

# Django is launched from backend/, while the existing ETL package is at the
# repository root. Add that project root so the Admin trigger can call the
# existing pipeline module directly without copying or reimplementing ETL.
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
