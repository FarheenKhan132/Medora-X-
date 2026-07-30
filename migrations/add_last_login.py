from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from app import app, db

def upgrade():
    with app.app_context():
        # Add last_login column to retailer table
        db.engine.execute('ALTER TABLE retailer ADD COLUMN last_login DATETIME DEFAULT CURRENT_TIMESTAMP')

def downgrade():
    with app.app_context():
        # Remove last_login column from retailer table
        db.engine.execute('ALTER TABLE retailer DROP COLUMN last_login')

if __name__ == '__main__':
    upgrade() 