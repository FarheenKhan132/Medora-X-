from datetime import timedelta
import os
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    PERMANENT_SESSION_LIFETIME = timedelta(days=30) 

    SECRET_KEY = os.environ.get('SECRET_KEY', ' 123root')
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL',
        'mysql+pymysql://root:skalmane2004@localhost:5200/medorax'
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
    RESET_DOMAIN = 'http://127.0.0.1:5000'