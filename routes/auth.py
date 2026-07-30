from flask import Blueprint, render_template, redirect, url_for, flash, request
from werkzeug.utils import secure_filename
from flask_login import login_user, logout_user, current_user, login_required
import os
from datetime import datetime
from ..models import db, User
from .. import app

auth_bp = Blueprint('auth', __name__)

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('admin.dashboard'))
        elif current_user.role == 'distributor':
            return redirect(url_for('distributor.dashboard'))
        else:
            return redirect(url_for('retailer.dashboard'))
    
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        role = request.form.get('role')
        
        user = User.query.filter_by(email=email, role=role).first()
        
        if user and user.check_password(password):
            if user.role == 'distributor' and not user.is_approved:
                flash('Your distributor account is pending approval', 'warning')
                return redirect(url_for('auth.login'))
            
            login_user(user)
            flash('Logged in successfully!', 'success')
            
            if user.role == 'admin':
                return redirect(url_for('admin.dashboard'))
            elif user.role == 'distributor':
                return redirect(url_for('distributor.dashboard'))
            else:
                return redirect(url_for('retailer.dashboard'))
        else:
            flash('Invalid email, password, or role selection', 'danger')
    
    return render_template('login.html')

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirmPassword')
        business_name = request.form.get('businessName')
        phone = request.form.get('phone')
        address = request.form.get('address')
        role = request.form.get('role')
        
        if password != confirm_password:
            flash('Passwords do not match', 'danger')
            return redirect(url_for('auth.register'))
        
        if User.query.filter_by(email=email).first():
            flash('Email already registered', 'danger')
            return redirect(url_for('auth.register'))
        
        # Handle distributor-specific fields
        if role == 'distributor':
            license_number = request.form.get('distributorLicense')
            license_photo = request.files.get('licensePhoto')
            
            if not license_number:
                flash('Drug license number is required', 'danger')
                return redirect(url_for('auth.register'))
            
            if license_photo and allowed_file(license_photo.filename):
                filename = secure_filename(f"{datetime.now().timestamp()}-{license_photo.filename}")
                license_photo.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            else:
                flash('Valid license photo is required', 'danger')
                return redirect(url_for('auth.register'))
        else:
            license_number = request.form.get('retailerLicense')
            filename = None
        
        # Create new user
        new_user = User(
            name=name,
            email=email,
            business_name=business_name,
            phone=phone,
            address=address,
            license_number=license_number,
            license_photo=filename if role == 'distributor' else None,
            role=role,
            is_approved=True if role != 'distributor' else False
        )
        new_user.set_password(password)
        
        db.session.add(new_user)
        db.session.commit()
        
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('auth.login'))
    
    return render_template('register.html')

@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))

@auth_bp.route('/forgot_password')
def forgot_password():
    return render_template('forgot_password.html')