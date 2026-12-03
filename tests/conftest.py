import os
import sys
from pathlib import Path

# Настройки окружения для тестов — до импорта config
os.environ["ADMIN_IDS"] = "999"
os.environ["BOT_TOKEN"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
