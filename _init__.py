# init_db.py
from app import app
from models import db

with app.app_context():
    db.create_all()
    print("Database tables created successfully.")
from flask import Flask, jsonify, make_response, render_template, redirect, request, url_for, flash, session, send_from_directory
from flask_login import current_user
import mysql
from sqlalchemy import func, text
from werkzeug.utils import secure_filename
import os
from config import Config
from models import Inventory, Notification, PasswordReset, db, Admin, Distributor, Retailer, Medicine, Order, OrderItem, Invoice, Reward, Delivery, Payment
from datetime import datetime, timedelta
from sqlalchemy.orm import joinedload


#from weasyprint import HTML
#import io

app = Flask(__name__)
app.config.from_object(Config)

# Initialize extensions
db.init_app(app)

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
                return render_template(url_for('login'))
        elif role == 'retailer':
            user = Retailer.query.filter_by(email=email).first()
            if user and user.approval_status != 'Approved':
                flash('Your account is not yet approved by distributor')
                return render_template(url_for('login'))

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

        from werkzeug.security import generate_password_hash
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
from itsdangerous import URLSafeTimedSerializer
from datetime import datetime, timedelta
import secrets

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form['email']

        # Check user exists in any role
        user = None
        for model in [Admin, Distributor, Retailer]:
            user = model.query.filter_by(email=email).first()
            if user:
                break

        if user:
            token = secrets.token_urlsafe(32)
            expiration = datetime.utcnow() + timedelta(minutes=30)

            reset_entry = PasswordReset(email=email, token=token, expiration=expiration)
            db.session.add(reset_entry)
            db.session.commit()

            # Simulate email sending by printing the reset link
            print(f"Reset link: http://localhost:5000/reset_password/{token}")

            flash("Reset link has been sent to your email (simulated).", "success")
        else:
            flash("Email not found.", "danger")

        return redirect(url_for('forgot_password'))

    return render_template('forgot_password.html')
from werkzeug.security import generate_password_hash, check_password_hash

@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    reset_entry = PasswordReset.query.filter_by(token=token).first()

    if not reset_entry or reset_entry.expiration < datetime.utcnow():
        flash("The reset link is invalid or expired.", "danger")
        return redirect(url_for('login'))

    if request.method == 'POST':
        new_password = generate_password_hash(request.form['password'])

        # Update password in appropriate role table
        for model in [Admin, Distributor, Retailer]:
            user = model.query.filter_by(email=reset_entry.email).first()
            if user:
                user.password = new_password
                break

        db.session.delete(reset_entry)
        db.session.commit()

        flash("Password has been reset. You can now log in.", "success")
        return redirect(url_for('login'))

    return render_template('reset_password.html')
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

    # Get stats for dashboard
    total_distributors = len(distributors)
    approved_distributors = len([d for d in distributors if d.approval_status == 'Approved'])
    pending_approvals = len([d for d in distributors if d.approval_status == 'Pending'])
    total_retailers = len(retailers)
    
    return render_template('admin_dashboard.html',
                         distributors=distributors,
                         retailers=retailers,
                         pending_distributors=pending_distributors,
                         total_distributors=total_distributors,
                         approved_distributors=approved_distributors,
                         pending_approvals=pending_approvals,
                         total_retailers=total_retailers)
@app.route('/admin/delete-user/<user_type>/<int:user_id>', methods=['POST'])
def admin_delete_user(user_type, user_id):
    if 'role' not in session or session['role'] != 'admin':
        flash('Unauthorized access', 'error')
        return redirect(url_for('login'))
    
    try:
        if user_type == 'distributor':
            user = Distributor.query.get_or_404(user_id)
            # Delete associated license photo if exists
            if user.license_photo:
                try:
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'licenses', user.license_photo))
                except OSError:
                    pass
        elif user_type == 'retailer':
            user = Retailer.query.get_or_404(user_id)
        else:
            flash('Invalid user type', 'error')
            return redirect(url_for('admin_dashboard'))
        
        db.session.delete(user)
        db.session.commit()
        flash(f'{user_type.capitalize()} deleted successfully', 'success')
    except Exception as e:
        db.session.rollback()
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
    total_retailers = Retailer.query.filter_by(approved_by=distributor_id).count()
    total_pending_orders = Order.query.filter_by(distributor_id=distributor_id, status='Pending').count()
    
    # Get all medicines for the distributor
    medicines = Medicine.query.filter_by(distributor_id=distributor_id).all()
    
    # Get low stock medicines
    low_stock_medicines = Medicine.query.filter(
    Medicine.distributor_id == distributor_id,
    Medicine.stock_quantity <= 10  # assuming threshold
).limit(5).all()

    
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
                         today=today,pending_invoices=pending_invoices,pending_payments=pending_payments,low_stock_medicines=low_stock_medicines)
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

@app.route('/distributor/approve-retailer/<int:retailer_id>', methods=['POST'])
def approve_retailer(retailer_id):
    if 'role' not in session or session['role'] != 'distributor':
        return redirect(url_for('login'))
    
    retailer = Retailer.query.get_or_404(retailer_id)
    retailer.approval_status = 'Approved'
    db.session.commit()
    
    flash(f'Retailer {retailer.username} approved successfully')
    return redirect(url_for('distributor_dashboard'))

@app.route('/distributor/reject-retailer/<int:retailer_id>', methods=['POST'])
def reject_retailer(retailer_id):
    if 'role' not in session or session['role'] != 'distributor':
        return redirect(url_for('login'))
    
    retailer = Retailer.query.get_or_404(retailer_id)
    retailer.approval_status = 'Rejected'
    db.session.commit()
    
    flash(f'Retailer {retailer.username} rejected')
    return redirect(url_for('distributor_dashboard'))
# Add to app.py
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


# Add to app.py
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

@app.route('/update_inventory/<int:inventory_id>', methods=['POST'])
def update_inventory(inventory_id):
    if 'role' not in session or session['role'] != 'distributor':
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    
    try:
        item = Inventory.query.get_or_404(inventory_id)
        if item.distributor_id != session['user_id']:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 403
        
        # Update fields
        if 'medicine_id' in request.form:
            item.medicine_id = request.form['medicine_id']
        if 'batch_number' in request.form:
            item.batch_number = request.form['batch_number']
        if 'expiry_date' in request.form:
            item.expiry_date = datetime.strptime(request.form['expiry_date'], '%Y-%m-%d').date()
        if 'quantity' in request.form:
            item.quantity = request.form['quantity']
        if 'threshold' in request.form:
            item.threshold = request.form['threshold']
        
        # Update status
        today = datetime.utcnow().date()
        if item.expiry_date < today:
            item.shelf_life_status = 'Expired'
        elif (item.expiry_date - today).days <= 30:
            item.shelf_life_status = 'Warning'
        else:
            item.shelf_life_status = 'Good'
        
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'Inventory item updated'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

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
                           .order_by(Order.order_date.desc())\
                           .all()
    
    # Get order history (all orders except recent 5)
    order_history = Order.query.filter_by(retailer_id=retailer_id)\
                              .order_by(Order.order_date.desc())\
                              .offset(5).all()
    medicines = Medicine.query.filter(Medicine.stock_quantity > 0).all()
    total_medicines = len(medicines)
    # Get all approved distributors
    distributors = Distributor.query.filter_by(approval_status='Approved').all()
    
    # Get all medicines from approved distributors, grouped by category
    medicines = Medicine.query.join(Distributor)\
        .filter(Distributor.approval_status == 'Approved')\
        .order_by(Medicine.category, Medicine.name).all()
    
    # Group medicines by category
    medicines_by_category = {}
    for medicine in medicines:
        if medicine.category not in medicines_by_category:
            medicines_by_category[medicine.category] = []
        medicines_by_category[medicine.category].append(medicine)
   

    # Group medicines by distributor and then by category
    medicines_by_distributor = {}
    for distributor in distributors:
        medicines_by_distributor[distributor.distributor_id] = {}
        dist_medicines = Medicine.query.filter_by(distributor_id=distributor.distributor_id).all()
        for medicine in dist_medicines:
            if medicine.category not in medicines_by_distributor[distributor.distributor_id]:
                medicines_by_distributor[distributor.distributor_id][medicine.category] = []
            medicines_by_distributor[distributor.distributor_id][medicine.category].append(medicine)
    
    # Get unique categories for filtering
    categories = sorted({medicine.category for medicine in medicines})
    
    # Calculate reward points (example calculation)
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
                         distributors=distributors,
                         medicines_by_category=medicines_by_category,
                         medicines_by_distributor=medicines_by_distributor,
                         categories=categories,
                         reward_points=reward_points,medicines=medicines, total_medicines=total_medicines, invoices=invoices)
# ========== Medicine Management ===========
from datetime import date

def get_shelf_life_status(expiry_date):
    days_remaining = (expiry_date - date.today()).days
    if days_remaining > 90:
        return 'Good'
    elif days_remaining > 0:
        return 'Warning'
    else:
        return 'Expired'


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
# ========== Medicine Management ===========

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
    if 'user_id' not in session or session.get('role') != 'distributor':
        flash("Unauthorized access", "danger")
        return redirect(url_for('login'))

    distributor_id = session['user_id']
    name = request.form.get('name')
    category = request.form.get('category')
    batch_number = request.form.get('batch_no')
    expiry_date = request.form.get('expiry_date')
    price = request.form.get('price')
    stock = request.form.get('stock_quantity')
    description = request.form.get('description', '')

    if not all([name, category, batch_number, expiry_date, price, stock]):
        flash("All fields are required.", "danger")
        return redirect(url_for('distributor_dashboard'))

    try:
        image_path = None
        if 'image' in request.files:
            img = request.files['image']
            if img.filename != '':
                filename = secure_filename(f"{datetime.now().timestamp()}_{img.filename}")
                img.save(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', filename))
                image_path = filename

        med = Medicine(
            name=name,
            category=category,
            batch_no=batch_number,
            expiry_date=datetime.strptime(expiry_date, '%Y-%m-%d').date(),
            price=price,
            stock_quantity=stock,
            distributor_id=distributor_id,
            description=description,
            image_path=image_path
        )

        db.session.add(med)
        db.session.commit()
        flash("Medicine added successfully!", "success")
    except Exception as e:
        db.session.rollback()

    return redirect(url_for('distributor_dashboard'))

        

@app.route('/update_medicine/<int:medicine_id>', methods=['POST'])
def update_medicine(medicine_id):
    if 'role' not in session or session['role'] != 'distributor':
        return {'success': False, 'message': 'Unauthorized'}, 401
    
    
    medicine = Medicine.query.get_or_404(medicine_id)

    if medicine.distributor_id != session['user_id']:
        return {'success': False, 'message': 'Unauthorized'}, 403

    # Update fields
    medicine.name = request.form.get('name', medicine.name)
    medicine.category = request.form.get('category', medicine.category)
    medicine.batch_no = request.form.get('batch_number', medicine.batch_no)

    if 'expiry_date' in request.form:
        medicine.expiry_date = datetime.strptime(request.form['expiry_date'], '%Y-%m-%d').date()

    if 'price' in request.form:
        medicine.price = float(request.form['price'])

    if 'stock' in request.form:
        medicine.stock_quantity = int(request.form['stock'])



    if 'description' in request.form:
        medicine.description = request.form['description']

    # Handle image update
    if 'image' in request.files:
        img = request.files['image']
    if img.filename != '':
    # Delete old image if exists
        if medicine.image_path:
            try:
                os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', medicine.image_path))
            except OSError:
                pass

    # Save new image
    filename = secure_filename(f"{datetime.now().timestamp()}_{img.filename}")
    img.save(os.path.join(app.config['UPLOAD_FOLDER'], 'medicines', filename))
    medicine.image_path = filename

    db.session.commit()
    return redirect(url_for('distributor_dashboard'))


    

# Add these routes to your app.py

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
        
        # Update order status
        order.status = 'Processed'
        
        # Reduce stock quantities
        for item in order.items:
            medicine = Medicine.query.get(item.medicine_id)
            medicine.stock_quantity -= item.quantity
        
        existing_invoice = Invoice.query.filter_by(order_id=order_id).first()
        if not existing_invoice:
            invoice = Invoice(
                order_id=order_id,
                retailer_id=order.retailer_id,
                distributor_id=order.distributor_id,
                amount=order.total_amount,
                payment_status='Pending',
                created_at=datetime.utcnow()
            )
            db.session.add(invoice)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Order processed and invoice generated successfully',
            'invoice_id': invoice.invoice_id
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'Error processing order: {str(e)}'
        }), 500
# For retailer submitting payment
# Add this route for generating invoice

# Update the payment submission route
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

if __name__ == '__main__':
    app.run(debug=True)