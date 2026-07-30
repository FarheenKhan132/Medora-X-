from flask import Flask, jsonify, make_response, render_template, redirect, request, url_for, flash, session, send_from_directory
from flask_login import current_user, login_required
from flask_mail import Mail, Message
from flask_sqlalchemy import SQLAlchemy
import mysql
from sqlalchemy import func, literal, text
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash
import os
from config import Config
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

from models import DistributorRetailerApproval, Inventory, Notification, PasswordReset, db, Admin, Distributor, Retailer, Medicine, Order, OrderItem, Invoice, Reward, Delivery, Payment
from datetime import date, datetime, timedelta
from sqlalchemy.orm import joinedload
import secrets

# Add to imports at the top
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

app = Flask(__name__)
app.config.from_object(Config)

# Initialize SQLAlchemy
db.init_app(app)

# Email configuration
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USE_SSL'] = False
app.config['MAIL_USERNAME'] = 'medorax8@gmail.com'
app.config['MAIL_PASSWORD'] = 'itam sqbv kmiz layt'  # Replace with your new App Password
app.config['MAIL_DEFAULT_SENDER'] = 'medorax8@gmail.com'
app.config['MAIL_DEBUG'] = True
app.config['MAIL_MAX_EMAILS'] = 5
app.config['MAIL_ASCII_ATTACHMENTS'] = False
app.config['MAIL_SUPPRESS_SEND'] = False
mail = Mail(app)

# Ensure upload folders exist
overlay = app.config['UPLOAD_FOLDER']
for sub in ['licenses', 'medicines', 'logos']:
    os.makedirs(os.path.join(overlay, sub), exist_ok=True)

@app.route('/')
def home():
    return render_template('base.html')

@app.route('/test-db')
def test_db():
    try:
        result = db.session.execute(text('SELECT 1'))
        return '✅ MySQL is connected and working!'
    except Exception as e:
        return f'❌ MySQL connection failed: {e}'

@app.route('/check-admin')
def check_admin():
    admin = Admin.query.first()
    if admin:
        return f'✅ Connected! Admin found: {admin.username}'
    else:
        return '✅ Connected, but no admin data yet.'

# ========== Authentication ===========
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        role = request.form.get('role')
        
        user = None

        if role == 'admin':
            user = Admin.query.filter_by(email=email).first()
        elif role == 'distributor':
            user = Distributor.query.filter_by(email=email).first()
            if user and user.approval_status != 'Approved':
                flash('Your account is not yet approved by admin')
                return render_template('login.html')
        elif role == 'retailer':
            user = Retailer.query.filter_by(email=email).first()
            if user:
                # Check if retailer is approved by any distributor
                approval = DistributorRetailerApproval.query.filter_by(
                    retailer_id=user.retailer_id,
                    status='Approved'
                ).first()
                
                if not approval:
                    flash('Your account is not yet approved by any distributor')
                    return render_template('login.html')

        # Logging for debug
        print(f"Role: {role}, Email: {email}")
        print(f"User found: {user is not None}")

        if user and user.check_password(password):
            session['user_id'] = getattr(user, f"{role}_id")
            session['role'] = role
            session['name'] = user.username
            print("✅ Login successful")
            session.permanent = True 

            return redirect(url_for(f"{role}_dashboard"))
        else:
            flash('Invalid email or password',"danger")
            print("❌ Invalid credentials")

    return render_template('login.html')

@app.route('/register', methods=['GET','POST'])
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        role = request.form.get('role')
        name = request.form['name']
        email = request.form['email']
        pwd = request.form['password']
        phone = request.form['phone']

        user = None  # ← Initialize here to avoid "local variable" error

        # Check for duplicate emails
        if role == 'distributor' and Distributor.query.filter_by(email=email).first():
            flash('Email already registered as distributor')
            return redirect(url_for('register'))
        elif role == 'retailer' and Retailer.query.filter_by(email=email).first():
            flash('Email already registered as retailer')
            return redirect(url_for('register'))

        hashed_pwd = generate_password_hash(pwd)

        if role == 'distributor':
            dl_no = request.form['distributorLicense']
            business_name = request.form.get('businessName')
            photo = request.files['licensePhoto']

            if not photo:
                flash('License photo is required')
                return redirect(url_for('register'))

            fn = secure_filename(f"{datetime.now().timestamp()}_{photo.filename}")
            photo_path = os.path.join(app.config['UPLOAD_FOLDER'], 'licenses', fn)
            photo.save(photo_path)

            user = Distributor(
                username=name,
                email=email,
                password=hashed_pwd,
                phone=phone,
                business_name=business_name,
                drug_license_number=dl_no,
                license_photo=fn,
                approval_status='Pending'
            )

        elif role == 'retailer':
            bl_no = request.form['retailerLicense']
            business_name = request.form['businessName']
            address = request.form.get('address', '')

            user = Retailer(
                username=name,
                email=email,
                password=hashed_pwd,
                phone=phone,
                business_name=business_name,
                business_license_number=bl_no,
                address=address,
                approval_status='Pending'
            )

        else:
            flash("Invalid role selected.")
            return redirect(url_for('register'))

        try:
            db.session.add(user)
            db.session.commit()
            print("✔ Registered user:", user.email)
            flash('Registered successfully. Please wait for approval.')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            print("❌ Commit failed:", e)
            flash(f"Registration failed: {str(e)}")
            return redirect(url_for('register'))

    return render_template('register.html')

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form['email']
        print(f"Attempting password reset for email: {email}")  # Debug log

        # Check user exists in any role
        user = None
        for model in [Admin, Distributor, Retailer]:
            user = model.query.filter_by(email=email).first()
            if user:
                print(f"Found user in {model.__name__}")  # Debug log
                break

        if user:
            # Generate a secure token
            token = secrets.token_urlsafe(32)
            expires_at = datetime.utcnow() + timedelta(minutes=30)

            # Delete any existing tokens for this email
            PasswordReset.query.filter_by(email=email).delete()
            
            reset_entry = PasswordReset(
                email=email, 
                token=token, 
                expires_at=expires_at
            )
            db.session.add(reset_entry)
            db.session.commit()

            # Create reset link using the configured domain
            reset_link = f"{app.config['RESET_DOMAIN']}/reset_password/{token}"
            print(f"Generated reset link: {reset_link}")  # Debug log
            
            # Send email
            msg = Message(
                'Password Reset Request - MedoraX',
                recipients=[email]
            )
            msg.body = f'''To reset your password, visit the following link:
{reset_link}

This link will expire in 30 minutes.

If you did not make this request then simply ignore this email and no changes will be made.
'''
            try:
                print("Attempting to send email...")  # Debug log
                print(f"Mail server: {app.config['MAIL_SERVER']}")  # Debug log
                print(f"Mail port: {app.config['MAIL_PORT']}")  # Debug log
                print(f"Mail username: {app.config['MAIL_USERNAME']}")  # Debug log
                mail.send(msg)
                print("Email sent successfully!")  # Debug log
                flash("Password reset instructions have been sent to your email.", "success")
            except Exception as e:
                print(f"Failed to send email. Error: {str(e)}")  # Debug log
                print(f"Error type: {type(e)}")  # Debug log
                flash("Failed to send reset email. Please try again later.", "danger")
                return redirect(url_for('forgot_password'))
        else:
            # Don't reveal whether the email exists for security
            flash("If an account with that email exists, a password reset link has been sent.", "success")
            return redirect(url_for('forgot_password'))

    return render_template('forgot_password.html')

@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    reset_entry = PasswordReset.query.filter_by(token=token).first()

    if not reset_entry:
        flash("Invalid password reset link.", "danger")
        return redirect(url_for('login'))
    
    if reset_entry.expires_at < datetime.utcnow():
        # Delete expired token
        db.session.delete(reset_entry)
        db.session.commit()
        flash("The password reset link has expired. Please request a new one.", "danger")
        return redirect(url_for('forgot_password'))

    if request.method == 'POST':
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        
        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return redirect(url_for('reset_password', token=token))
        
        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "danger")
            return redirect(url_for('reset_password', token=token))
        
        # Update password in appropriate role table
        user = None
        for model in [Admin, Distributor, Retailer]:
            user = model.query.filter_by(email=reset_entry.email).first()
            if user:
                user.set_password(password)
                try:
                    db.session.commit()
                    # Delete the reset entry
                    db.session.delete(reset_entry)
                    db.session.commit()
                    
                    flash("Your password has been reset successfully. You can now log in with your new password.", "success")
                    return redirect(url_for('login'))
                except Exception as e:
                    db.session.rollback()
                    flash(f"Error updating password: {str(e)}", "danger")
                    return redirect(url_for('reset_password', token=token))
        
        if not user:
            flash("User not found.", "danger")
            return redirect(url_for('login'))

    return render_template('reset_password.html', token=token)

@app.route('/download_invoice/<int:invoice_id>')
def download_invoice(invoice_id):
    if 'role' not in session or session['role'] != 'retailer':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    # Get the invoice with related data
    invoice = Invoice.query.options(
        joinedload(Invoice.order).joinedload(Order.items).joinedload(OrderItem.medicine),
        joinedload(Invoice.distributor),
        joinedload(Invoice.retailer)
    ).get_or_404(invoice_id)
    
    # Verify the invoice belongs to the logged-in retailer
    if invoice.retailer_id != session['user_id']:
        flash('Unauthorized to access this invoice', 'error')
        return redirect(url_for('retailer_dashboard'))
    
    # Render the invoice template
    html = render_template('invoices_template.html', invoice=invoice)
    
    # Create a response with the invoice HTML
    response = make_response(html)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename=invoice_{invoice.invoice_id}.html'
    
    return response

# ========== Admin Routes ===========
@app.route('/admin/dashboard')
def admin_dashboard():
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
    
    # Get all distributors and retailers
    distributors = Distributor.query.all()
    retailers = Retailer.query.all()
    pending_distributors = Distributor.query.filter_by(approval_status='Pending').all()
    
    # Get recent activities (combining different types of events)
    recent_activities = []
    
    # Add recent user registrations
    recent_users = db.session.query(
        Distributor.username,
        Distributor.registered_on,
        literal('distributor').label('user_type')
    ).order_by(Distributor.registered_on.desc()).limit(3).union_all(
        db.session.query(
            Retailer.username,
            Retailer.registered_on,
            literal('retailer').label('user_type')
        ).order_by(Retailer.registered_on.desc()).limit(3)
    ).all()
    
    for user in recent_users:
        recent_activities.append({
            'type': 'user_registration',
            'message': f"New {user.user_type} registered: {user.username}",
            'timestamp': user.registered_on
        })
    
    # Add recent orders
    recent_orders = Order.query.options(
        joinedload(Order.retailer),
        joinedload(Order.distributor)
    ).order_by(Order.order_date.desc()).limit(3).all()
    
    for order in recent_orders:
        recent_activities.append({
            'type': 'order_placed',
            'message': f"New order #{order.order_id} from {order.retailer.business_name} to {order.distributor.business_name} (${order.total_amount:.2f})",
            'timestamp': order.order_date
        })
    
    # Add recent approvals
    recent_approvals = Distributor.query.filter(
        Distributor.approval_status == 'Approved').order_by(Distributor.approval_date.desc()).limit(3).all()
    
    for dist in recent_approvals:
        if dist.approval_date:  # Only include if approval date exists
            recent_activities.append({
                'type': 'distributor_approval',
                'message': f"Distributor approved: {dist.business_name}",
                'timestamp': dist.approval_date
            })
    
    # Sort all activities by timestamp (newest first)
    recent_activities.sort(key=lambda x: x['timestamp'], reverse=True)
    recent_activities = recent_activities[:5]  # Limit to 5 most recent
    
    # Get stats for dashboard
    total_distributors = len(distributors)
    approved_distributors = len([d for d in distributors if d.approval_status == 'Approved'])
    pending_approvals = len([d for d in distributors if d.approval_status == 'Pending'])
    total_retailers = len(retailers)
    
    # Load distributor approvals for retailers
    for retailer in retailers:
        retailer.distributor_approvals = DistributorRetailerApproval.query.filter_by(
            retailer_id=retailer.retailer_id
        ).options(
            joinedload(DistributorRetailerApproval.distributor)
        ).all()
    
    return render_template('admin_dashboard.html',
                         distributors=distributors,
                         retailers=retailers,
                         pending_distributors=pending_distributors,
                         total_distributors=total_distributors,
                         approved_distributors=approved_distributors,
                         pending_approvals=pending_approvals,
                         total_retailers=total_retailers,
                         recent_activities=recent_activities)

@app.route('/admin/delete-user/<user_type>/<int:user_id>', methods=['POST'])
def admin_delete_user(user_type, user_id):
    if 'role' not in session or session['role'] != 'admin':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    try:
        if user_type == 'distributor':
            # First delete all related data
            # Delete medicines and their inventory
            medicines = Medicine.query.filter_by(distributor_id=user_id).all()
            for medicine in medicines:
                # Delete inventory items
                Inventory.query.filter_by(medicine_id=medicine.medicine_id).delete()
                # Delete order items
                OrderItem.query.filter_by(medicine_id=medicine.medicine_id).delete()
                # Delete medicine image if exists
                if medicine.image_path:
                    try:
                        os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', medicine.image_path))
                    except OSError:
                        pass
            Medicine.query.filter_by(distributor_id=user_id).delete()

            # Delete orders and related data
            orders = Order.query.filter_by(distributor_id=user_id).all()
            for order in orders:
                # Delete order items
                OrderItem.query.filter_by(order_id=order.order_id).delete()
                # Delete invoices
                Invoice.query.filter_by(order_id=order.order_id).delete()
                # Delete payments
                Payment.query.filter_by(order_id=order.order_id).delete()
                # Delete deliveries
                Delivery.query.filter_by(order_id=order.order_id).delete()
            Order.query.filter_by(distributor_id=user_id).delete()

            # Delete remaining invoices
            Invoice.query.filter_by(distributor_id=user_id).delete()
            
            # Delete remaining payments
            Payment.query.filter_by(distributor_id=user_id).delete()
            
            # Delete notifications
            Notification.query.filter_by(distributor_id=user_id).delete()
            
            # Delete rewards
            Reward.query.filter_by(distributor_id=user_id).delete()

            # Get the distributor and delete license photo
            distributor = Distributor.query.get_or_404(user_id)
            if distributor.license_photo:
                try:
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'licenses', distributor.license_photo))
                except OSError:
                    pass

            # Finally delete the distributor
            db.session.delete(distributor)

        elif user_type == 'retailer':
            # First delete all related data
            # Delete orders and related data
            orders = Order.query.filter_by(retailer_id=user_id).all()
            for order in orders:
                # Delete order items
                OrderItem.query.filter_by(order_id=order.order_id).delete()
                # Delete invoices
                Invoice.query.filter_by(order_id=order.order_id).delete()
                # Delete payments
                Payment.query.filter_by(order_id=order.order_id).delete()
                # Delete deliveries
                Delivery.query.filter_by(order_id=order.order_id).delete()
            Order.query.filter_by(retailer_id=user_id).delete()

            # Delete remaining invoices
            Invoice.query.filter_by(retailer_id=user_id).delete()
            
            # Delete remaining payments
            Payment.query.filter_by(retailer_id=user_id).delete()
            
            # Delete notifications
            Notification.query.filter_by(retailer_id=user_id).delete()
            
            # Delete rewards
            Reward.query.filter_by(retailer_id=user_id).delete()

            # Delete distributor-retailer approvals
            DistributorRetailerApproval.query.filter_by(retailer_id=user_id).delete()

            # Finally delete the retailer
            retailer = Retailer.query.get_or_404(user_id)
            db.session.delete(retailer)

        else:
            flash('Invalid user type', 'error')
            return redirect(url_for('admin_dashboard'))
        
        # Commit all changes
        db.session.commit()
        flash(f'{user_type.capitalize()} and all associated data deleted successfully', 'success')
    except Exception as e:
        db.session.rollback()
        print(f"Error deleting {user_type}: {str(e)}")  # For debugging
        flash(f'Error deleting {user_type}: {str(e)}', 'error')
    
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/approve-distributor/<int:distributor_id>', methods=['POST'])
def approve_distributor(distributor_id):
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
    
    distributor = Distributor.query.get_or_404(distributor_id)
    distributor.approval_status = 'Approved'
    db.session.commit()
    
    flash(f'Distributor {distributor.username} approved successfully')
    return redirect(url_for('admin_dashboard'))

def get_shelf_life_status(expiry_date):
    days_remaining = (expiry_date - date.today()).days
    if days_remaining > 90:
        return 'Good'
    elif days_remaining > 0:
        return 'Warning'
    else:
        return 'Expired'

@app.route('/admin/reject-distributor/<int:distributor_id>', methods=['POST'])
def reject_distributor(distributor_id):
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
    
    distributor = Distributor.query.get_or_404(distributor_id)
    distributor.approval_status = 'Rejected'
    db.session.commit()
    
    flash(f'Distributor {distributor.username} rejected')
    return redirect(url_for('admin_dashboard'))

# ========== Distributor Routes ===========
@app.route('/distributor/dashboard')
def distributor_dashboard():
    if 'role' not in session or session['role'] != 'distributor':
        return redirect(url_for('login'))
    
    distributor_id = session['user_id']
    
    # Get pending retailers for approval
    pending_retailers = Retailer.query.filter_by(approval_status='Pending').all()
    
    # Get distributor stats
    total_medicines = Medicine.query.filter_by(distributor_id=distributor_id).count()
    total_pending_orders = Order.query.filter_by(distributor_id=distributor_id, status='Pending').count()
    
    # Count approved retailers for this distributor
    total_retailers = DistributorRetailerApproval.query.filter_by(
        distributor_id=distributor_id,
        status='Approved'
    ).count()

    # Get all medicines for the distributor
    medicines = Medicine.query.filter_by(distributor_id=distributor_id).all()
    
    # Get low stock medicines
    low_stock_medicines = Medicine.query.filter(
        Medicine.distributor_id == distributor_id,
        Medicine.stock_quantity <= 10  # Assuming 10 is the low stock threshold
    ).limit(5).all()

    # Get all retailers first
    all_retailers = Retailer.query.all()
    for retailer in all_retailers:
        retailer.current_approval = next(
            (a for a in retailer.distributor_approvals if a.distributor_id == distributor_id),
            None
        )

    # Get orders for the distributor
    orders = Order.query.filter_by(distributor_id=distributor_id)\
                       .order_by(Order.order_date.desc())\
                       .limit(5).all()
    
    # Get inventory items with shelf life status
    inventory = db.session.query(Inventory, Medicine).join(Medicine, Inventory.medicine_id == Medicine.medicine_id).filter(Medicine.distributor_id == distributor_id).all()
    # Categorize inventory by shelf life status
    pending_invoices = Invoice.query.filter_by(distributor_id=distributor_id).all()
    pending_payments = Payment.query.filter_by(
        distributor_id=distributor_id,
        status='Pending Verification'
    ).all()

    print(f"Pending Invoices: {pending_invoices}") 
    today = datetime.utcnow().date()
    
    good_items = []
    warning_items = []
    expired_items = []
    
    for med in medicines:
        if med.expiry_date < today:
            med.shelf_life_status = 'Expired'
            expired_items.append(med)
        elif (med.expiry_date - today).days <= 30:
            med.shelf_life_status = 'Warning'
            warning_items.append(med)
        else:
            med.shelf_life_status = 'Good'
            good_items.append(med)

    for med in medicines:
        if med.expiry_date:
             med.days_remaining = (med.expiry_date - date.today()).days
             med.shelf_life_status = get_shelf_life_status(med.expiry_date)
        else:
            med.days_remaining = 'N/A'
            med.shelf_life_status = 'N/A'
    db.session.commit()
    
    return render_template('distributor_dashboard.html',
                           all_retailers=all_retailers,
                         pending_retailers=pending_retailers,
                         total_medicines=total_medicines,
                         total_retailers=total_retailers,
                         total_pendingOrders=total_pending_orders,
                         total_LowStockitems=len(low_stock_medicines),
                         medicines=medicines,
                         orders=orders,
                         inventory=inventory,
                         good_items=good_items,
                         warning_items=warning_items,
                         expired_items=expired_items,
                         today=today,
                         pending_invoices=pending_invoices,
                         pending_payments=pending_payments,
                         low_stock_medicines=low_stock_medicines)

@app.route('/distributor/orders')
def distributor_orders():
    if 'user_id' not in session or session.get('role') != 'distributor':
        return redirect('/login')

    distributor_id = session['user_id']
    
    # Fetch orders placed by this distributor
    orders = db.session.execute(
        '''
        SELECT o.id, o.order_date, o.status, o.total_amount
        FROM `order` o
        WHERE o.distributor_id = :dist_id
        ORDER BY o.order_date DESC
        ''',
        {'dist_id': distributor_id}
    ).fetchall()

    return render_template('distributor_dashboard.html', orders=orders, active_section='order_history')


@app.route('/order/<int:order_id>')
def get_order_details(order_id):
    order = Order.query.get(order_id)
    if not order:
        return jsonify({'error': 'Order not found'}), 404

    items = [{
        'medicine': item.medicine.name,
        'quantity': item.quantity
    } for item in order.items]

    return jsonify({
        'id': order.id,
        'retailer': order.retailer.name,
        'date': order.date.strftime('%Y-%m-%d'),
        'status': order.status,
        'total_amount': order.total_amount,
        'items': items
    })

# Add to app.py
@app.route('/distributor/approve-retailer/<int:retailer_id>', methods=['POST'])
def approve_retailer(retailer_id):
    if 'role' not in session or session['role'] != 'distributor':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    distributor_id = session['user_id']
    
    # Find or create approval record
    approval = DistributorRetailerApproval.query.filter_by(
        distributor_id=distributor_id,
        retailer_id=retailer_id
    ).first()
    
    if not approval:
        approval = DistributorRetailerApproval(
            distributor_id=distributor_id,
            retailer_id=retailer_id,
            status='Approved',
            decision_date=datetime.utcnow()
        )
        db.session.add(approval)
    else:
        approval.status = 'Approved'
        approval.decision_date = datetime.utcnow()
    
    db.session.commit()
    flash('Retailer approved successfully', 'success')
    return redirect(url_for('distributor_dashboard'))

@app.route('/distributor/reject-retailer/<int:retailer_id>', methods=['POST'])
def reject_retailer(retailer_id):
    if 'role' not in session or session['role'] != 'distributor':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    distributor_id = session['user_id']
    
    # Find or create approval record
    approval = DistributorRetailerApproval.query.filter_by(
        distributor_id=distributor_id,
        retailer_id=retailer_id
    ).first()
    
    if not approval:
        approval = DistributorRetailerApproval(
            distributor_id=distributor_id,
            retailer_id=retailer_id,
            status='Rejected',
            decision_date=datetime.utcnow()
        )
        db.session.add(approval)
    else:
        approval.status = 'Rejected'
        approval.decision_date = datetime.utcnow()
    
    db.session.commit()
    flash('Retailer rejected', 'warning')
    return redirect(url_for('distributor_dashboard'))
@app.route('/distributor/inventory')
def distributor_inventory():
    if 'role' not in session or session['role'] != 'distributor':
        return redirect(url_for('login'))
    
    distributor_id = session['user_id']
    
    # Get inventory items
    inventory = Inventory.query.filter_by(distributor_id=distributor_id)\
                              .order_by(Inventory.expiry_date).all()
    
    # Categorize by shelf life status
    good_items = [item for item in inventory if item.shelf_life_status == 'Good']
    warning_items = [item for item in inventory if item.shelf_life_status == 'Warning']
    expired_items = [item for item in inventory if item.shelf_life_status == 'Expired']
    
    return render_template('distributor_dashboard.html',
                         inventory=inventory,
                         good_items=good_items,
                         warning_items=warning_items,
                         expired_items=expired_items)

@app.route('/update_inventory_status', methods=['POST'])
def update_inventory_status():
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    # Update shelf life status for all items
    distributor_id = session['user_id']
    inventory_items = Inventory.query.filter_by(distributor_id=distributor_id).all()
    
    today = datetime.utcnow().date()
    
    for item in inventory_items:
        if item.expiry_date < today:
            item.shelf_life_status = 'Expired'
        elif (item.expiry_date - today).days <= 30:  # 30 days or less
            item.shelf_life_status = 'Warning'
        else:
            item.shelf_life_status = 'Good'
    
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Inventory status updated'})

@app.route('/get_inventory/<int:inventory_id>')
def get_inventory(inventory_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    item = Inventory.query.get_or_404(inventory_id)
    if item.distributor_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    return jsonify({
        'success': True,
        'item': {
            'inventory_id': item.inventory_id,
            'medicine_id': item.medicine_id,
            'batch_number': item.batch_number,
            'expiry_date': item.expiry_date.strftime('%Y-%m-%d'),
            'quantity': item.quantity,
            'threshold': item.threshold
        }
    })

@app.route('/add_inventory', methods=['POST'])
def add_inventory():
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    try:
        distributor_id = session['user_id']
        medicine_id = request.form.get('medicine_id')
        batch_number = request.form.get('batch_number')
        expiry_date = request.form.get('expiry_date')
        quantity = request.form.get('quantity')
        threshold = request.form.get('threshold', 10)
        
        if not all([medicine_id, batch_number, expiry_date, quantity]):
            return jsonify({'success': False, 'message': 'Missing required fields'}), 400
        
        # Calculate shelf life status
        expiry_date = datetime.strptime(expiry_date, '%Y-%m-%d').date()
        today = datetime.utcnow().date()
        
        if expiry_date < today:
            status = 'Expired'
        elif (expiry_date - today).days <= 30:
            status = 'Warning'
        else:
            status = 'Good'
        
        item = Inventory(
            medicine_id=medicine_id,
            distributor_id=distributor_id,
            batch_number=batch_number,
            expiry_date=expiry_date,
            quantity=quantity,
            threshold=threshold,
            shelf_life_status=status
        )
        
        db.session.add(item)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'Inventory item added'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/update_medicine/<int:medicine_id>', methods=['POST'])
def update_medicine(medicine_id):
    if 'role' not in session or session['role'] != 'distributor':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    try:
        # Get the medicine record
        medicine = Medicine.query.get_or_404(medicine_id)
        if medicine.distributor_id != session['user_id']:
            flash('Unauthorized to edit this medicine', 'error')
            return redirect(url_for('distributor_dashboard'))

        # Print form data for debugging
        print("Form data:", request.form)
        print("Files:", request.files)

        # Update fields with validation
        if 'name' in request.form and request.form['name'] != 'undefined':
            medicine.name = request.form['name']
        if 'category' in request.form and request.form['category'] != 'undefined':
            medicine.category = request.form['category']
        if 'batch_no' in request.form and request.form['batch_no'] != 'undefined':
            medicine.batch_no = request.form['batch_no']
        if 'expiry_date' in request.form and request.form['expiry_date'] != 'undefined':
            try:
                medicine.expiry_date = datetime.strptime(request.form['expiry_date'], '%Y-%m-%d').date()
            except ValueError as e:
                print(f"Error parsing expiry date: {e}")
                flash('Invalid expiry date format', 'error')
                return redirect(url_for('distributor_dashboard'))
        if 'price' in request.form and request.form['price'] != 'undefined':
            try:
                medicine.price = float(request.form['price'])
            except ValueError as e:
                print(f"Error parsing price: {e}")
                flash('Invalid price format', 'error')
                return redirect(url_for('distributor_dashboard'))
        if 'stock_quantity' in request.form and request.form['stock_quantity'] != 'undefined':
            try:
                medicine.stock_quantity = int(request.form['stock_quantity'])
            except ValueError as e:
                print(f"Error parsing stock quantity: {e}")
                flash('Invalid stock quantity format', 'error')
                return redirect(url_for('distributor_dashboard'))
        if 'description' in request.form:
            medicine.description = request.form['description']
        
        # Handle image update only if a new image is provided
        if 'image' in request.files:
            img = request.files['image']
            if img and img.filename and img.filename != '':
                try:
                    # Delete old image if exists
                    if medicine.image_path:
                        old_image_path = os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', medicine.image_path)
                        if os.path.exists(old_image_path):
                            os.remove(old_image_path)

                    # Save new image
                    filename = secure_filename(f"{datetime.now().timestamp()}_{img.filename}")
                    img.save(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', filename))
                    medicine.image_path = filename
                except Exception as e:
                    print(f"Error handling image: {e}")
                    flash('Error updating image', 'error')
                    return redirect(url_for('distributor_dashboard'))

        # Commit changes
        try:
            db.session.commit()
            flash('Medicine updated successfully', 'success')
        except Exception as e:
            print(f"Database error: {e}")
            db.session.rollback()
            flash('Error saving to database', 'error')
            return redirect(url_for('distributor_dashboard'))

        return redirect(url_for('distributor_dashboard'))
    
    except Exception as e:
        print(f"Unexpected error in update_medicine: {str(e)}")
        db.session.rollback()
        flash('Failed to update medicine', 'error')
        return redirect(url_for('distributor_dashboard'))

@app.route('/delete_inventory/<int:inventory_id>', methods=['POST'])
def delete_inventory(inventory_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    try:
        item = Inventory.query.get_or_404(inventory_id)
        if item.distributor_id != session['user_id']:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 403
        
        db.session.delete(item)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'Inventory item deleted'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

# ========== Retailer Routes ===========
@app.route('/retailer/dashboard')
def retailer_dashboard():
    if 'role' not in session or session['role'] != 'retailer':
        return redirect(url_for('login'))
    
    retailer_id = session['user_id']
    
    # Get retailer stats
    total_orders = Order.query.filter_by(retailer_id=retailer_id).count()
    pending_orders = Order.query.filter_by(retailer_id=retailer_id, status='Pending').count()
    
    # Get recent orders (last 5)
    recent_orders = Order.query.filter_by(retailer_id=retailer_id)\
                              .order_by(Order.order_date.desc())\
                              .limit(5).all()
    
    # Get all orders for track section
    all_orders = Order.query.filter_by(retailer_id=retailer_id)\
                           .options(joinedload(Order.distributor),
                                joinedload(Order.invoice))\
                           .order_by(Order.order_date.desc())\
                           .all()
    
    # Get order history (all orders except recent 5)
    order_history = Order.query.filter_by(retailer_id=retailer_id)\
                          .order_by(Order.order_date.desc())\
                          .all()
    
    # Get only approved distributors for this retailer
    approved_distributors = Distributor.query.join(
        DistributorRetailerApproval,
        Distributor.distributor_id == DistributorRetailerApproval.distributor_id
    ).filter(
        DistributorRetailerApproval.retailer_id == retailer_id,
        DistributorRetailerApproval.status == 'Approved'
    ).all()
    
    # Get recently added medicines from approved distributors (last 7 days)
    recent_medicines = Medicine.query.join(Distributor)\
        .filter(
            Distributor.distributor_id.in_([d.distributor_id for d in approved_distributors]),
            Medicine.registered_on >= datetime.utcnow() - timedelta(days=7)
        )\
        .order_by(Medicine.registered_on.desc())\
        .limit(5).all()
    
    # Get all medicines from approved distributors only
    all_medicines = Medicine.query.join(Distributor)\
        .filter(
            Distributor.distributor_id.in_([d.distributor_id for d in approved_distributors])
        )\
        .order_by(Medicine.category, Medicine.name).all()
    
    # Group medicines by distributor
    distributor_medicines = {}
    for distributor in approved_distributors:
        distributor_medicines[distributor.distributor_id] = []
        dist_medicines = Medicine.query.filter_by(distributor_id=distributor.distributor_id).all()
        for medicine in dist_medicines:
            distributor_medicines[distributor.distributor_id].append(medicine)
    
    # Get unique categories for filtering
    categories = sorted({medicine.category for medicine in all_medicines})
    
    # Calculate reward points
    reward_points = min(int(Order.query.filter_by(retailer_id=retailer_id)
                        .with_entities(func.sum(Order.total_amount))
                        .scalar() or 0 / 100), 100)
    
    invoices = Invoice.query.filter_by(retailer_id=retailer_id)\
                           .options(joinedload(Invoice.order), joinedload(Invoice.distributor))\
                           .order_by(Invoice.created_at.desc())\
                           .all()    
    
    return render_template('retailer_dashboard.html',
                         total_orders=total_orders,
                         pending_orders=pending_orders,
                         recent_orders=recent_orders,
                         all_orders=all_orders,
                         order_history=order_history,
                         distributors=approved_distributors,
                         distributor_medicines=distributor_medicines,
                         categories=categories,
                         reward_points=reward_points,
                         all_medicines=all_medicines,
                         total_medicines=len(all_medicines),
                         recent_medicines=recent_medicines,
                         invoices=invoices)

# ========== File Serving Routes ===========
@app.route('/uploads/licenses/<filename>')
def serve_license(filename):
    return send_from_directory(os.path.join(app.config['UPLOAD_FOLDER'], 'licenses'), filename)

@app.route('/uploads/medicines/<filename>')
def serve_medicine_image(filename):
    return send_from_directory(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines'), filename)

@app.route("/approve_receipt/<int:invoice_id>", methods=["POST"])
def approve_receipt(invoice_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    try:
        action = request.json.get('action', 'approve')
        invoice = Invoice.query.get_or_404(invoice_id)
        
        if action == 'approve':
            invoice.payment_status = "Paid"
            invoice.order.status = "Delivered"
            
            # Create delivery record
            delivery = Delivery(
                order_id=invoice.order_id,
                retailer_id=invoice.retailer_id,
                distributor_id=invoice.distributor_id,
                shipping_date=datetime.now(),
                expected_delivery=datetime.now() + timedelta(days=3),
                status='Delivered'
            )
            db.session.add(delivery)
            existing_invoice = Invoice.query.filter_by(order_id=invoice.order_id).first()
            if not existing_invoice:
                new_invoice = Invoice(
                     retailer_id=invoice.retailer_id,
                    distributor_id=invoice.distributor_id,
                    order_id=invoice.order_id,
                   amount=float(invoice.order.total_amount or 0.0),

                     payment_status='Paid',
                     created_at=datetime.utcnow()
        )
            db.session.add(new_invoice)
            # Create notification for retailer
            notification = Notification(
                user_id=invoice.retailer_id,
                user_type='retailer',
                title='Payment Approved',
                message=f'Your payment for Order #{invoice.order_id} has been approved. The order has been delivered.',
                is_read=False
            )
            db.session.add(notification)
            
            flash('Payment approved and order marked as delivered', 'success')
        else:
            invoice.payment_status = "Rejected"
            invoice.order.status = "Payment Rejected"
            
            # Create notification for retailer
            distributor = Distributor.query.get(invoice.distributor_id)
            notification = Notification(
                user_id=invoice.retailer_id,
                user_type='retailer',
                title='Payment Rejected',
                message=f'Your payment for Order #{invoice.order_id} was rejected. Please contact distributor at {distributor.phone} or make payment again.',
                is_read=False
            )
            db.session.add(notification)
            
            flash('Payment rejected', 'warning')
        
        db.session.commit()
        return jsonify({'success': True})
    
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500
@app.route('/distributor/manage_retailers')
def manage_retailers():
    distributor_id = session.get('user_id')

    if not distributor_id:
        return redirect('/login')

    cur = mysql.connection.cursor(dictionary=True)

    query = """
        SELECT r.*, 
               COALESCE(a.approval_status, 'Pending') AS approval_status
        FROM retailers r
        LEFT JOIN retailer_distributor_approvals a 
        ON r.retailer_id = a.retailer_id AND a.distributor_id = %s
    """
    cur.execute(query, (distributor_id,))
    all_retailers = cur.fetchall()
    cur.close()

    return render_template("distributor_dashboard.html", all_retailers=all_retailers)

# ========== Logout Route ===========
@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out')
    return redirect(url_for('login'))

def create_admin():
    with app.app_context():
        if not Admin.query.filter_by(email='admin@medorax.com').first():
            admin = Admin(
                username='admin',
                email='admin@medorax.com'
            )
            admin.set_password('admin123')
            db.session.add(admin)
            db.session.commit()
            print("✅ Admin user created.")
        else:
            print("ℹ️ Admin already exists.")

@app.route('/get_medicine/<int:medicine_id>')
def get_medicine(medicine_id):
    if 'role' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    medicine = Medicine.query.get_or_404(medicine_id)
    distributor = Distributor.query.get(medicine.distributor_id)
    
    return jsonify({
        'success': True,
        'medicine': {
            'medicine_id': medicine.medicine_id,
            'name': medicine.name,
            'category': medicine.category,
            'batch_no': medicine.batch_no,
            'expiry_date': medicine.expiry_date.strftime('%Y-%m-%d') if medicine.expiry_date else None,
            'price': float(medicine.price),
            'stock': medicine.stock_quantity,
            'description': medicine.description or '',
            'image_url': url_for('serve_medicine_image', filename=medicine.image_path) if medicine.image_path else None,
            'distributor_name': distributor.business_name if distributor else 'Unknown'
        }
    })

@app.route('/add_medicine', methods=['POST'])
def add_medicine():
    if 'user_id' not in session:
        return redirect('/login')
    if 'role' not in session or session['role'] != 'distributor':
        return {'success': False, 'message': 'Unauthorized'}, 401
    
    try:
        distributor_id = session['user_id']
        name = request.form.get('name')
        category = request.form.get('category')
        batch_number = request.form.get('batch_no')
        expiry_date = request.form.get('expiry_date')
        price = request.form.get('price')
        stock = request.form.get('stock_quantity')
        description = request.form.get('description', '')

    # Validate required fields
        if not all([name, category, batch_number, expiry_date, price, stock]):
            return {'success': False, 'message': 'Missing required fields'}, 400

    # Handle image upload
        image_path = None
        if 'image' in request.files:
            img = request.files['image']
        if img.filename != '':
            filename = secure_filename(f"{datetime.now().timestamp()}_{img.filename}")
        img.save(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', filename))
        image_path = filename

    # Create medicine
        medicine = Medicine(
        name=name,
        distributor_id=distributor_id,
        category=category,
        batch_no=batch_number,
        expiry_date=datetime.strptime(expiry_date, '%Y-%m-%d').date(),
        price=float(price),
        stock_quantity=int(stock),
        description=description,
        image_path=image_path
        )
        
        db.session.add(medicine)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'Medicine added successfully'})  # ✅ JSON response
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500
    

        

@app.route('/save_medicine', methods=['POST'])
def save_medicine():
    if 'role' not in session or session['role'] != 'distributor':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    try:
        distributor_id = session['user_id']
        medicine_id = request.form.get('medicine_id')
        
        # Handle image upload
        image_path = None
        if 'image' in request.files:
            img = request.files['image']
            if img.filename != '':
                filename = secure_filename(f"{datetime.now().timestamp()}_{img.filename}")
                img.save(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', filename))
                image_path = filename
        
        if medicine_id:  # Edit existing medicine
            medicine = Medicine.query.get_or_404(medicine_id)
            if medicine.distributor_id != distributor_id:
                flash('Unauthorized to edit this medicine', 'error')
                return redirect(url_for('distributor_dashboard'))
            
            # Update fields
            medicine.name = request.form['name']
            medicine.category = request.form['category']
            medicine.batch_no = request.form['batch_no']
            medicine.expiry_date = datetime.strptime(request.form['expiry_date'], '%Y-%m-%d').date()
            medicine.price = float(request.form['price'])
            medicine.stock_quantity = int(request.form['stock_quantity'])
            medicine.low_stock_threshold = int(request.form.get('low_stock_threshold', 10))
            medicine.description = request.form.get('description', '')
            
            if image_path:
                # Delete old image if exists
                if medicine.image_path:
                    try:
                        os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', medicine.image_path))
                    except OSError:
                        pass
                medicine.image_path = image_path
            
            db.session.commit()
            flash('Medicine updated successfully', 'success')
        else:  # Add new medicine
            medicine = Medicine(
                name=request.form['name'],
                distributor_id=distributor_id,
                category=request.form['category'],
                batch_no=request.form['batch_no'],
                expiry_date=datetime.strptime(request.form['expiry_date'], '%Y-%m-%d').date(),
                price=float(request.form['price']),
                stock_quantity=int(request.form['stock_quantity']),
                low_stock_threshold=int(request.form.get('low_stock_threshold', 10)),
                description=request.form.get('description', ''),
                image_path=image_path
            )
            db.session.add(medicine)
            db.session.commit()
            flash('Medicine added successfully', 'success')
        
        return redirect(url_for('distributor_dashboard'))
    
    except Exception as e:
        db.session.rollback()
        print(f"Error saving medicine: {str(e)}")
        flash('Failed to save medicine', 'error')
        return redirect(url_for('distributor_dashboard'))

@app.route('/delete_medicine/<int:medicine_id>', methods=['POST'])
def delete_medicine(medicine_id):
    if 'role' not in session or session['role'] != 'distributor':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    try:
        medicine = Medicine.query.get_or_404(medicine_id)
        if medicine.distributor_id != session['user_id']:
            flash('Unauthorized to delete this medicine', 'error')
            return redirect(url_for('distributor_dashboard'))
        
        # Delete associated image if exists
        if medicine.image_path:
            try:
                os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', medicine.image_path))
            except OSError:
                pass
        
        db.session.delete(medicine)
        db.session.commit()
        flash('Medicine deleted successfully', 'success')
    
    except Exception as e:
        db.session.rollback()
        print(f"Error deleting medicine: {str(e)}")
        flash('Failed to delete medicine', 'error')
    
    return redirect(url_for('distributor_dashboard'))

# Add these new routes to app.py

@app.route('/place_order', methods=['POST'])
def place_order():
    if 'role' not in session or session['role'] != 'retailer':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    try:
        data = request.get_json()
        retailer_id = session['user_id']
        distributor_id = data['distributor_id']
        items = data['items']
        total_amount = data['total_amount']
        
        # Create order
        order = Order(
            retailer_id=retailer_id,
            distributor_id=distributor_id,
            order_date=datetime.now(),
            total_amount=total_amount,
            status='Pending'
        )
        db.session.add(order)
        db.session.flush()  # To get the order_id
        
        # Add order items
        for item in items:
            order_item = OrderItem(
                order_id=order.order_id,
                medicine_id=item['medicineId'],
                quantity=item['quantity'],
                price=item['price']
            )
            db.session.add(order_item)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Order placed successfully',
            'order_id': order.order_id
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error placing order: {str(e)}'
        }), 500

# For distributor processing the order
@app.route('/process_order/<int:order_id>', methods=['POST'])
def process_order(order_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    order = Order.query.get_or_404(order_id)
    
    if order.distributor_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized to process this order'}), 403
    
    try:
        # Check stock for all items before processing
        for item in order.items:
            medicine = Medicine.query.get(item.medicine_id)
            if medicine.stock_quantity < item.quantity:
                return jsonify({
                    'success': False,
                    'message': f'Not enough stock for {medicine.name} (available: {medicine.stock_quantity}, requested: {item.quantity})'
                }), 400
        
        # Update order status based on current status
        if order.status == 'Pending':
            order.status = 'Processed'
            
            # Reduce stock quantities
            for item in order.items:
                medicine = Medicine.query.get(item.medicine_id)
                medicine.stock_quantity -= item.quantity
            
            # Create invoice
            invoice = Invoice(
                order_id=order_id,
                retailer_id=order.retailer_id,
                distributor_id=order.distributor_id,
                amount=order.total_amount,
                payment_status='Pending',
                created_at=datetime.utcnow()
            )
            db.session.add(invoice)
            
            message = 'Order processed and invoice generated successfully'
            
        elif order.status == 'Payment Verified':
            order.status = 'Delivery'
            
            # Create delivery record
            delivery = Delivery(
                order_id=order_id,
                retailer_id=order.retailer_id,
                distributor_id=order.distributor_id,
                shipping_date=datetime.now(),
                expected_delivery=datetime.now() + timedelta(days=3),
                status='In Transit'
            )
            db.session.add(delivery)
            
            # Create notification for retailer
            notification = Notification(
                user_id=order.retailer_id,
                user_type='retailer',
                title='Order Shipped',
                message=f'Your order #{order.order_id} has been shipped and is on its way.',
                is_read=False
            )
            db.session.add(notification)
            
            message = 'Order marked as shipped and in delivery'
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': message,
            'order_status': order.status
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error processing order: {str(e)}'
        }), 500

@app.route('/confirm_delivery/<int:order_id>', methods=['POST'])
def confirm_delivery(order_id):
    if 'role' not in session or session['role'] != 'retailer':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    order = Order.query.get_or_404(order_id)
    if order.retailer_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    try:
        if order.status != 'Delivery':
            return jsonify({
                'success': False,
                'message': 'Order is not in delivery status'
            }), 400
        
        # Update order status to "Delivered"
        order.status = 'Delivered'
        order.delivery_date = datetime.now()
        
        # Update delivery record
        delivery = Delivery.query.filter_by(order_id=order_id).first()
        if delivery:
            delivery.status = 'Delivered'
            delivery.actual_delivery = datetime.now()
        
        # Create notification for distributor
        notification = Notification(
            user_id=order.distributor_id,
            user_type='distributor',
            title='Order Delivered',
            message=f'Order #{order.order_id} has been delivered to {order.retailer.business_name}.',
            is_read=False
        )
        db.session.add(notification)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Delivery confirmed successfully'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error confirming delivery: {str(e)}'
        }), 500

# Approve delivery by distributor
@app.route('/approve_delivery/<int:order_id>', methods=['POST'])
def approve_delivery(order_id):
    order = Order.query.get(order_id)
    if order and order.status == "Payment Verified":
        order.status = "Delivery"
        db.session.commit()
    return redirect(url_for('distributor_dashboard'))

# Mark as delivered by retailer
@app.route('/mark_delivered/<int:order_id>', methods=['POST'])
def mark_delivered(order_id):
    order = Order.query.get(order_id)
    if order and order.status == "Delivery":
        order.status = "Delivered"
        db.session.commit()
    return redirect(url_for('retailer_dashboard'))

@app.route('/distributor_payment_details/<int:distributor_id>')
def distributor_payment_details(distributor_id):
    if 'role' not in session or session['role'] != 'retailer':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    distributor = Distributor.query.get_or_404(distributor_id)
    return jsonify({
        'success': True,
        'distributor': {
            'distributor_id': distributor.distributor_id,
            'business_name': distributor.business_name,
            'phone': distributor.phone,
            
        }
    })


@app.route('/submit_payment/<int:order_id>', methods=['POST'])
def submit_payment(order_id):
    if 'role' not in session or session['role'] != 'retailer':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    # Check if payment already exists for this order
    existing_payment = Payment.query.filter_by(order_id=order_id).first()
    if existing_payment:
        return jsonify({'success': False, 'message': 'Payment already submitted for this order'}), 400
    
    order = Order.query.get_or_404(order_id)
    if order.retailer_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    if 'payment_proof' not in request.files:
        return jsonify({'success': False, 'message': 'No payment proof uploaded'}), 400
    
    file = request.files['payment_proof']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'No selected file'}), 400
    
    try:
        # Save payment proof
        filename = secure_filename(f"payment_{order_id}_{datetime.now().timestamp()}.{file.filename.split('.')[-1]}")
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'payments', filename)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        file.save(filepath)
        
        # Create payment record
        payment = Payment(
            order_id=order_id,
            retailer_id=order.retailer_id,
            distributor_id=order.distributor_id,
            amount=order.total_amount,
            payment_method=request.form.get('payment_method'),
            transaction_id=request.form.get('transaction_id'),
            status='Pending Verification',
            proof_path=filename,
            submitted_at=datetime.now()
        )
        db.session.add(payment)
        
        # Update order status
        order.status = 'Payment Submitted'
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Payment proof submitted successfully'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error submitting payment: {str(e)}'
        }), 500

@app.route('/uploads/payments/<filename>')
def serve_payment_proof(filename):
    return send_from_directory(os.path.join(app.config['UPLOAD_FOLDER'], 'payments'), filename)

# For distributor viewing payment proof
@app.route('/pending_payments')
def pending_payments():
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    distributor_id = session['user_id']
    payments = Payment.query.filter_by(
        distributor_id=distributor_id,
        status='Pending Verification'
    ).order_by(Payment.submitted_at.desc()).all()
    
    payments_data = []
    for payment in payments:
        payments_data.append({
            'payment_id': payment.payment_id,
            'invoice_id': payment.invoice_id,
            'amount': float(payment.amount),
            'payment_method': payment.payment_method,
            'transaction_id': payment.transaction_id,
            'submitted_at': payment.submitted_at.isoformat(),
            'proof_path': payment.proof_path,
            'retailer': {
                'retailer_id': payment.retailer.retailer_id,
                'business_name': payment.retailer.business_name
            }
        })
    
    return jsonify({'success': True, 'payments': payments_data})

# For distributor verifying payment
# Add to app.py
@app.route('/verify_payment/<int:payment_id>', methods=['POST'])
def verify_payment(payment_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    payment = Payment.query.get_or_404(payment_id)
    if payment.distributor_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    action = request.json.get('action')
    if action not in ['approve', 'reject']:
        return jsonify({'success': False, 'message': 'Invalid action'}), 400

    try:
        order = Order.query.get(payment.order_id)
        if not order:
            return jsonify({'success': False, 'message': 'Order not found'}), 404

        # Get the invoice associated with this order
        invoice = Invoice.query.filter_by(order_id=order.order_id).first()
        if not invoice:
            # Create invoice if it doesn't exist
            invoice = Invoice(
                order_id=order.order_id,
                retailer_id=order.retailer_id,
                distributor_id=payment.distributor_id,
                amount=order.total_amount,
                payment_status='Pending',
                created_at=datetime.utcnow()
            )
            db.session.add(invoice)

        if action == 'approve':
            payment.status = 'Verified'
            payment.verified_at = datetime.now()
            order.status = 'Payment Verified'
            invoice.status = 'Paid'
            invoice.payment_date = datetime.now()

            # Create delivery record
            delivery = Delivery(
                order_id=order.order_id,
                retailer_id=order.retailer_id,
                distributor_id=payment.distributor_id,
                shipping_date=datetime.now(),
                expected_delivery=datetime.now() + timedelta(days=3),
                status='Processing'
            )
            db.session.add(delivery)
        else:  # reject
            payment.status = 'Rejected'
            order.status = 'Payment Rejected'
            invoice.status = 'Payment Rejected'
            payment.rejection_reason = request.json.get('reason', '')

        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'Payment {action}d successfully'
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error verifying payment: {str(e)}'
        }), 500

@app.route('/invoice_details/<int:invoice_id>')
def invoice_details(invoice_id):
    if 'role' not in session or session['role'] != 'retailer':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    invoice = Invoice.query.options(
        joinedload(Invoice.order).joinedload(Order.items).joinedload(OrderItem.medicine)
    ).get_or_404(invoice_id)
    
    if invoice.retailer_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    return jsonify({
        'success': True,
        'invoice': {
            'invoice_id': invoice.invoice_id,
            'order_id': invoice.order_id,
            'invoice_date': invoice.invoice_date.strftime('%Y-%m-%d'),
            'due_date': invoice.due_date.strftime('%Y-%m-%d') if invoice.due_date else None,
            'payment_date': invoice.payment_date.strftime('%Y-%m-%d') if invoice.payment_date else None,
            'status': invoice.status,
            'total_amount': float(invoice.total_amount),
            'order': {
                'order_id': invoice.order.order_id,
                'order_date': invoice.order.order_date.strftime('%Y-%m-%d'),
                'status': invoice.order.status,
                'items': [{
                    'medicine': {
                        'name': item.medicine.name,
                        'price': float(item.medicine.price)
                    },
                    'quantity': item.quantity,
                    'price': float(item.price)
                } for item in invoice.order.items]
            }
        }
    })

@app.route('/payment_proof/<int:payment_id>')
def payment_proof(payment_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    payment = Payment.query.get_or_404(payment_id)
    if payment.distributor_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    return jsonify({
        'success': True,
        'payment': {
            'payment_id': payment.payment_id,
            'invoice_id': payment.invoice_id,
            'amount': float(payment.amount),
            'payment_method': payment.payment_method,
            'transaction_id': payment.transaction_id,
            'submitted_at': payment.submitted_at.isoformat(),
            'proof_path': payment.proof_path,
            'retailer': {
                'retailer_id': payment.retailer.retailer_id,
                'business_name': payment.retailer.business_name
            }
        }
    })

@app.route('/ship_order/<int:order_id>', methods=['POST'])
def ship_order(order_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    order = Order.query.get_or_404(order_id)
    if order.distributor_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    try:
        # Update order status
        order.status = 'Shipped'
        
        # Create delivery record
        delivery = Delivery(
            order_id=order_id,
            shipping_date=datetime.now(),
            expected_delivery=datetime.now() + timedelta(days=3),  # 3 days from now
            status='In Transit'
        )
        db.session.add(delivery)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Order marked as shipped'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error shipping order: {str(e)}'
        }), 500

@app.route('/order_details/<int:order_id>')
def order_details(order_id):
    if 'role' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    order = Order.query.get_or_404(order_id)
    
    # Check authorization
    if session['role'] == 'retailer' and order.retailer_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    if session['role'] == 'distributor' and order.distributor_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    # Get order details
    order_data = {
        'order_id': order.order_id,
        'order_date': order.order_date,
        'status': order.status,
        'total_amount': float(order.total_amount),
        'retailer': {
            'business_name': order.retailer.business_name,
            'email': order.retailer.email,
            'phone': order.retailer.phone
        },
        'items': [],
        'payment': None
    }
    
    # Add order items
    for item in order.items:
        order_data['items'].append({
            'medicine': {
                'name': item.medicine.name,
                'price': float(item.medicine.price)
            },
            'quantity': item.quantity,
            'price': float(item.price)
        })
    
    # Add payment details if exists
    payment = Payment.query.filter_by(order_id=order_id).first()
    if payment:
        order_data['payment'] = {
            'amount': float(payment.amount),
            'method': payment.method,
            'transaction_id': payment.transaction_id,
            'payment_date': payment.payment_date,
            'status': payment.status,
            'proof_path': payment.proof_path
        }
    
    return jsonify({'success': True, 'order': order_data})

# Add this route for serving payment proofs


@app.route('/retailer/invoices', methods=['GET'])
def get_invoices():
    # Assuming you're passing the retailer_id as a parameter (from the session, etc.)
    retailer_id = 1  # This should be dynamically fetched based on the logged-in retailer

    # Query invoices for this retailer
    invoice = Invoice.query.filter_by(retailer_id=retailer_id).all()
    for invoice, payment in invoice:
        if payment and payment.status == 'Verified' and invoice.status != 'Paid':
            invoice.status = 'Paid'
            db.session.commit()

    # Convert invoices to a list of dictionaries
    invoices_list = [invoice.to_dict() for invoice in invoice]

   
    return render_template('invoice_template.html', invoice=invoice,invoices_list=invoices_list)

from datetime import datetime, timedelta
from collections import defaultdict

@app.route('/admin/reports-data')
def admin_reports_data():
    if 'role' not in session or session['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 401

    # Get user registration data (last 30 days)
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=30)
    
    # Distributor registrations
    distributor_registrations = defaultdict(int)
    distributors = Distributor.query.filter(
        Distributor.registered_on.between(start_date, end_date)
    ).all()
    
    for dist in distributors:
        date = dist.registered_on.strftime('%Y-%m-%d')
        distributor_registrations[date] += 1

    # Retailer registrations
    retailer_registrations = defaultdict(int)
    retailers = Retailer.query.filter(
        Retailer.registered_on.between(start_date, end_date)
    ).all()
    
    for ret in retailers:
        date = ret.registered_on.strftime('%Y-%m-%d')
        retailer_registrations[date] += 1

    # Order volume by distributor
    order_volume = []
    distributors = Distributor.query.all()
    for dist in distributors:
        order_count = Order.query.filter_by(distributor_id=dist.distributor_id).count()
        order_volume.append({
            'distributor': dist.business_name,
            'order_count': order_count
        })

    return jsonify({
        'distributor_registrations': distributor_registrations,
        'retailer_registrations': retailer_registrations,
        'order_volume': order_volume
    })

@app.route('/distributor/reports-data')
def distributor_reports_data():
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    distributor_id = session['user_id']
    
    try:
        # Get sales data for last 30 days
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=30)
        
        # Daily sales data
        sales_data = db.session.query(
            func.date(Order.order_date).label('date'),
            func.sum(Order.total_amount).label('total_amount')
        ).filter(
            Order.distributor_id == distributor_id,
            Order.order_date.between(start_date, end_date),
            Order.status.in_(['Processed', 'Shipped', 'Delivered'])
        ).group_by(
            func.date(Order.order_date)
        ).order_by(
            func.date(Order.order_date)
        ).all()
        
        # Format sales data for chart
        sales_dates = [(start_date + timedelta(days=i)).strftime('%Y-%m-%d') for i in range(31)]
        sales_amounts = [0.0] * 31
        
        for sale in sales_data:
            date_str = sale.date.strftime('%Y-%m-%d')
            if date_str in sales_dates:
                index = sales_dates.index(date_str)
                sales_amounts[index] = float(sale.total_amount or 0)
        
        # Top selling medicines
        top_medicines = db.session.query(
            Medicine.name,
            func.sum(OrderItem.quantity).label('total_quantity'),
            func.sum(OrderItem.price * OrderItem.quantity).label('total_revenue')
        ).join(
            OrderItem, OrderItem.medicine_id == Medicine.medicine_id
        ).join(
            Order, Order.order_id == OrderItem.order_id
        ).filter(
            Order.distributor_id == distributor_id,
            Order.status.in_(['Processed', 'Shipped', 'Delivered']),
            Order.order_date >= start_date
        ).group_by(
            Medicine.name
        ).order_by(
            func.sum(OrderItem.quantity).desc()
        ).limit(10).all()
        
        # Retailer order volume
        retailer_orders = db.session.query(
            Retailer.business_name,
            func.count(Order.order_id).label('order_count'),
            func.sum(Order.total_amount).label('total_amount')
        ).join(
            Order, Order.retailer_id == Retailer.retailer_id
        ).filter(
            Order.distributor_id == distributor_id,
            Order.status.in_(['Processed', 'Shipped', 'Delivered']),
            Order.order_date >= start_date
        ).group_by(
            Retailer.business_name
        ).order_by(
            func.sum(Order.total_amount).desc()
        ).all()
        
        return jsonify({
            'success': True,
            'sales_data': {
                'dates': sales_dates,
                'amounts': sales_amounts
            },
            'top_medicines': {
                'names': [m.name for m in top_medicines],
                'quantities': [int(m.total_quantity) for m in top_medicines],
                'revenues': [float(m.total_revenue or 0) for m in top_medicines]
            },
            'retailer_orders': {
                'names': [r.business_name for r in retailer_orders],
                'counts': [r.order_count for r in retailer_orders],
                'amounts': [float(r.total_amount or 0) for r in retailer_orders]
            }
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error generating reports: {str(e)}'
        }), 500

@app.route('/admin/medicine-sales-data')
def admin_medicine_sales_data():
    if 'role' not in session or session['role'] != 'admin':
        return jsonify({'error': 'Unauthorized'}), 401

    # Get medicine sales data
    medicine_sales = db.session.query(
        Medicine.name,
        func.sum(OrderItem.quantity).label('total_quantity'),
        func.sum(OrderItem.quantity * OrderItem.price).label('total_revenue')
    ).join(
        OrderItem, OrderItem.medicine_id == Medicine.medicine_id
    ).join(
        Order, Order.order_id == OrderItem.order_id
    ).filter(
        Order.status.in_(['Processed', 'Shipped', 'Delivered'])
    ).group_by(
        Medicine.name
    ).order_by(
        func.sum(OrderItem.quantity).desc()
    ).all()

    return jsonify({
        'medicine_sales': [{
            'medicine_name': item.name,
            'total_quantity': int(item.total_quantity),
            'total_revenue': float(item.total_revenue)
        } for item in medicine_sales]
    })

# Add this route to check for new medicines
@app.route('/check_new_medicines')
@login_required
def check_new_medicines():
    try:
        # Get the retailer
        retailer = Retailer.query.filter_by(user_id=current_user.id).first()
        if not retailer:
            return jsonify({'success': False, 'message': 'Retailer not found'})

        # Get all medicines
        medicines = Medicine.query.all()

        # Format the medicines data
        medicines_data = [{
            'medicine_id': medicine.medicine_id,
            'name': medicine.name,
            'category': medicine.category,
            'distributor_name': medicine.distributor.business_name,
            'price': float(medicine.price)
        } for medicine in medicines]

        return jsonify({
            'success': True,
            'new_medicines': medicines_data
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })

def check_low_stock_and_notify():
    """Check for low stock items and expired medicines and create notifications"""
    try:
        today = datetime.utcnow().date()
        thirty_days_from_now = today + timedelta(days=30)
        
        # Get all medicines
        medicines = Medicine.query.all()
        
        # Initialize lists for different types of medicines
        low_stock_medicines = []
        expiring_medicines = []
        expired_medicines = []
        
        # Categorize medicines
        for medicine in medicines:
            if medicine.stock_quantity <= 10:
                low_stock_medicines.append(medicine)
            
            days_until_expiry = (medicine.expiry_date - today).days
            if 0 < days_until_expiry <= 30:
                expiring_medicines.append(medicine)
            elif days_until_expiry <= 0:
                expired_medicines.append(medicine)
        
        # Process low stock notifications
        for medicine in low_stock_medicines:
            distributor = Distributor.query.get(medicine.distributor_id)
            if not distributor:
                continue
                
            # Check if notification already exists for this medicine
            existing_notification = Notification.query.filter_by(
                distributor_id=distributor.distributor_id,
                notification_type='low_stock',
                message=f"Low stock alert for {medicine.name}"
            ).first()
            
            if not existing_notification:
                # Create in-app notification
                notification = Notification(
                    distributor_id=distributor.distributor_id,
                    title='Low Stock Alert',
                    message=f"Low stock alert for {medicine.name}. Current stock: {medicine.stock_quantity}",
                    notification_type='low_stock',
                    is_read=False,
                    created_at=datetime.utcnow()
                )
                db.session.add(notification)
                db.session.commit()  # Commit after adding each notification
                
                # Send email notification
                msg = Message(
                    'Low Stock Alert - MedoraX',
                    recipients=[distributor.email]
                )
                msg.body = f'''Dear {distributor.business_name},

This is an automated alert to inform you that the following medicine is running low on stock:

Medicine: {medicine.name}
Current Stock: {medicine.stock_quantity}
Category: {medicine.category}
Batch Number: {medicine.batch_no}

Please take necessary action to replenish the stock.

Best regards,
MedoraX Team
'''
                try:
                    mail.send(msg)
                    print(f"Low stock email sent to {distributor.email} for {medicine.name}")
                except Exception as e:
                    print(f"Failed to send low stock email: {str(e)}")
        
        # Process expiring medicines notifications
        for medicine in expiring_medicines:
            distributor = Distributor.query.get(medicine.distributor_id)
            if not distributor:
                continue
                
            days_until_expiry = (medicine.expiry_date - today).days
            
            # Check if notification already exists for this medicine
            existing_notification = Notification.query.filter_by(
                distributor_id=distributor.distributor_id,
                notification_type='expiring',
                message=f"Medicine {medicine.name} is expiring in {days_until_expiry} days"
            ).first()
            
            if not existing_notification:
                # Create in-app notification
                notification = Notification(
                    distributor_id=distributor.distributor_id,
                    title='Medicine Expiring Soon',
                    message=f"Medicine {medicine.name} is expiring in {days_until_expiry} days. Current stock: {medicine.stock_quantity}",
                    notification_type='expiring',
                    is_read=False,
                    created_at=datetime.utcnow()
                )
                db.session.add(notification)
                db.session.commit()  # Commit after adding each notification
                
                # Send email notification
                msg = Message(
                    'Medicine Expiring Soon - MedoraX',
                    recipients=[distributor.email]
                )
                msg.body = f'''Dear {distributor.business_name},

This is an automated alert to inform you that the following medicine is expiring soon:

Medicine: {medicine.name}
Days until expiry: {days_until_expiry}
Expiry Date: {medicine.expiry_date}
Current Stock: {medicine.stock_quantity}
Category: {medicine.category}
Batch Number: {medicine.batch_no}

Please take necessary action to manage this stock.

Best regards,
MedoraX Team
'''
                try:
                    mail.send(msg)
                    print(f"Expiring medicine email sent to {distributor.email} for {medicine.name}")
                except Exception as e:
                    print(f"Failed to send expiring medicine email: {str(e)}")
        
        # Process expired medicines notifications
        for medicine in expired_medicines:
            distributor = Distributor.query.get(medicine.distributor_id)
            if not distributor:
                continue
                
            # Check if notification already exists for this medicine
            existing_notification = Notification.query.filter_by(
                distributor_id=distributor.distributor_id,
                notification_type='expired',
                message=f"Medicine {medicine.name} has expired on {medicine.expiry_date}"
            ).first()
            
            if not existing_notification:
                # Create in-app notification
                notification = Notification(
                    distributor_id=distributor.distributor_id,
                    title='Expired Medicine Alert',
                    message=f"Medicine {medicine.name} has expired on {medicine.expiry_date}. Current stock: {medicine.stock_quantity}",
                    notification_type='expired',
                    is_read=False,
                    created_at=datetime.utcnow()
                )
                db.session.add(notification)
                db.session.commit()  # Commit after adding each notification
                
                # Send email notification
                msg = Message(
                    'Expired Medicine Alert - MedoraX',
                    recipients=[distributor.email]
                )
                msg.body = f'''Dear {distributor.business_name},

This is an automated alert to inform you that the following medicine has expired:

Medicine: {medicine.name}
Expiry Date: {medicine.expiry_date}
Current Stock: {medicine.stock_quantity}
Category: {medicine.category}
Batch Number: {medicine.batch_no}

Please take necessary action to remove this medicine from your inventory.

Best regards,
MedoraX Team
'''
                try:
                    mail.send(msg)
                    print(f"Expired medicine email sent to {distributor.email} for {medicine.name}")
                except Exception as e:
                    print(f"Failed to send expired medicine email: {str(e)}")
        
        # Remove notifications for medicines that are no longer low in stock or expired
        all_medicines = Medicine.query.all()
        for medicine in all_medicines:
            if medicine.stock_quantity > 10:  # If stock is now above threshold
                # Find and remove any low stock notifications for this medicine
                Notification.query.filter_by(
                    distributor_id=medicine.distributor_id,
                    notification_type='low_stock',
                    message=f"Low stock alert for {medicine.name}"
                ).delete()
            
            if medicine.expiry_date > thirty_days_from_now:  # If medicine is not expiring soon
                # Find and remove any expiring notifications for this medicine
                Notification.query.filter_by(
                    distributor_id=medicine.distributor_id,
                    notification_type='expiring',
                    message__like=f"Medicine {medicine.name} is expiring in%"
                ).delete()
        
        db.session.commit()
        print("✅ Notifications checked and created successfully")
    except Exception as e:
        print(f"❌ Error in check_low_stock_and_notify: {str(e)}")
        db.session.rollback()

# Add this route to check stock levels when distributor logs in
@app.route('/check-stock-on-login')
def check_stock_on_login():
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    try:
        check_low_stock_and_notify()
        return jsonify({'success': True, 'message': 'Stock levels checked'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

# Add this route to manually trigger stock check (for testing)
@app.route('/check-stock-levels')
def check_stock_levels():
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    check_low_stock_and_notify()
    return jsonify({'success': True, 'message': 'Stock levels checked'})

# Add this route to get notifications
@app.route('/get-notifications')
def get_notifications():
    if 'role' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    user_id = session['user_id']
    role = session['role']
    
    notifications = Notification.query.filter_by(
        **{f'{role}_id': user_id}
    ).order_by(Notification.created_at.desc()).all()
    
    return jsonify({
        'success': True,
        'notifications': [{
            'id': n.id,
            'title': n.title,
            'message': n.message,
            'is_read': n.is_read,
            'created_at': n.created_at.strftime('%Y-%m-%d %H:%M:%S') if n.created_at else None,
            'type': n.notification_type
        } for n in notifications]
    })

# Add this route to mark notification as read
@app.route('/mark-notification-read/<int:notification_id>', methods=['POST'])
def mark_notification_read(notification_id):
    if 'role' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    notification = Notification.query.get_or_404(notification_id)
    notification.is_read = True
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Notification marked as read'})

# Add after app initialization
scheduler = None

def init_scheduler():
    global scheduler
    if scheduler is None:
        scheduler = BackgroundScheduler()
        scheduler.add_job(
            func=check_low_stock_and_notify,
            trigger=IntervalTrigger(minutes=5),  # Check every 5 minutes
            id='check_stock_levels',
            name='Check medicine stock levels',
            replace_existing=True
        )
        try:
            scheduler.start()
            print("✅ Scheduler started successfully")
            # Run an initial check
            check_low_stock_and_notify()
        except Exception as e:
            print(f"❌ Error starting scheduler: {str(e)}")

# Initialize scheduler when app starts
with app.app_context():
    init_scheduler()

# Update the teardown function
@app.teardown_appcontext
def shutdown_scheduler(exception=None):
    global scheduler
    if scheduler is not None and scheduler.running:
        try:
            scheduler.shutdown()
            print("✅ Scheduler shut down successfully")
        except Exception as e:
            print(f"❌ Error shutting down scheduler: {str(e)}")
    scheduler = None

# Add a manual trigger route for testing
@app.route('/trigger-notifications')
def trigger_notifications():
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    try:
        check_low_stock_and_notify()
        return jsonify({'success': True, 'message': 'Notifications checked'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True)