"""Initialize the SmartLoad AI database. Run: python -m modules.init_db"""
from .database import db_path, init_db

if __name__ == "__main__":
    init_db()
    print(f"Database ready: {db_path()}")
