import os

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'your_secret_key_here'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///database.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = 'uploads'
    RAZORPAY_KEY_ID = 'your_razorpay_key_id'  # Replace with actual
    RAZORPAY_KEY_SECRET = 'your_razorpay_key_secret'  # Replace with actual