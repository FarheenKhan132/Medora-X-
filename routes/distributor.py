from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
import os
from datetime import datetime
from ..models import db, User, Medicine, Order, OrderItem
from .. import app

distributor_bp = Blueprint('distributor', __name__)

@distributor_bp.before_request
@login_required
def require_distributor():
    if not current_user.is_authenticated or current_user.role != 'distributor' or not current_user.is_approved:
        flash('You do not have permission to access this page', 'danger')
        return redirect(url_for('auth.login'))

@distributor_bp.route('/dashboard')
def dashboard():
    # Get counts for dashboard cards
    total_medicines = Medicine.query.filter_by(distributor_id=current_user.id).count()
    total_retailers = User.query.filter_by(role='retailer').count()  # In real app, might want to track relationships
    pending_orders = Order.query.filter_by(distributor_id=current_user.id, status='pending').count()
    
    # Get low stock items (stock <= threshold)
    low_stock_items = Medicine.query.filter(
        Medicine.distributor_id == current_user.id,
        Medicine.stock <= Medicine.threshold
    ).count()
    
    return render_template('distributor_dashboard.html',
                         total_medicines=total_medicines,
                         total_retailers=total_retailers,
                         pending_orders=pending_orders,
                         low_stock_items=low_stock_items)

@distributor_bp.route('/medicines')
def manage_medicines():
    medicines = Medicine.query.filter_by(distributor_id=current_user.id).all()
    return render_template('distributor_medicines.html', medicines=medicines)

@distributor_bp.route('/medicine/add', methods=['GET', 'POST'])
def add_medicine():
    if request.method == 'POST':
        name = request.form.get('medicineName')
        category = request.form.get('medicineCategory')
        batch = request.form.get('medicineBatch')
        expiry = request.form.get('medicineExpiry')
        price = request.form.get('medicinePrice')
        stock = request.form.get('medicineStock')
        threshold = request.form.get('medicineThreshold')
        description = request.form.get('medicineDescription')
        image = request.files.get('medicineImage')
        
        # Validate and process data
        if not all([name, category, batch, expiry, price, stock]):
            flash('Please fill all required fields', 'danger')
            return redirect(url_for('distributor.add_medicine'))
        
        # Process image upload
        filename = None
        if image and allowed_file(image.filename):
            filename = secure_filename(f"{datetime.now().timestamp()}-{image.filename}")
            image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        
        # Create new medicine
        new_medicine = Medicine(
            name=name,
            category=category,
            batch_number=batch,
            expiry_date=datetime.strptime(expiry, '%Y-%m-%d').date(),
            price=float(price),
            stock=int(stock),
            threshold=int(threshold) if threshold else 10,
            description=description,
            image=filename,
            distributor_id=current_user.id
        )
        
        db.session.add(new_medicine)
        db.session.commit()
        
        flash('Medicine added successfully', 'success')
        return redirect(url_for('distributor.manage_medicines'))
    
    return render_template('add_medicine.html')

@distributor_bp.route('/medicine/<int:medicine_id>/edit', methods=['GET', 'POST'])
def edit_medicine(medicine_id):
    medicine = Medicine.query.get_or_404(medicine_id)
    
    if medicine.distributor_id != current_user.id:
        flash('You do not have permission to edit this medicine', 'danger')
        return redirect(url_for('distributor.manage_medicines'))
    
    if request.method == 'POST':
        medicine.name = request.form.get('medicineName')
        medicine.category = request.form.get('medicineCategory')
        medicine.batch_number = request.form.get('medicineBatch')
        medicine.expiry_date = datetime.strptime(request.form.get('medicineExpiry'), '%Y-%m-%d').date()
        medicine.price = float(request.form.get('medicinePrice'))
        medicine.stock = int(request.form.get('medicineStock'))
        medicine.threshold = int(request.form.get('medicineThreshold'))
        medicine.description = request.form.get('medicineDescription')
        
        image = request.files.get('medicineImage')
        if image and allowed_file(image.filename):
            # Delete old image if exists
            if medicine.image:
                try:
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'], medicine.image))
                except OSError:
                    pass
            
            # Save new image
            filename = secure_filename(f"{datetime.now().timestamp()}-{image.filename}")
            image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            medicine.image = filename
        
        db.session.commit()
        flash('Medicine updated successfully', 'success')
        return redirect(url_for('distributor.manage_medicines'))
    
    return render_template('edit_medicine.html', medicine=medicine)

@distributor_bp.route('/medicine/<int:medicine_id>/delete')
def delete_medicine(medicine_id):
    medicine = Medicine.query.get_or_404(medicine_id)
    
    if medicine.distributor_id != current_user.id:
        flash('You do not have permission to delete this medicine', 'danger')
        return redirect(url_for('distributor.manage_medicines'))
    
    # Delete associated image if exists
    if medicine.image:
        try:
            os.remove(os.path.join(app.config['UPLOAD_FOLDER'], medicine.image))
        except OSError:
            pass
    
    db.session.delete(medicine)
    db.session.commit()
    
    flash('Medicine deleted successfully', 'success')
    return redirect(url_for('distributor.manage_medicines'))

@distributor_bp.route('/orders')
def process_orders():
    status = request.args.get('status', 'pending')
    
    if status == 'all':
        orders = Order.query.filter_by(distributor_id=current_user.id).all()
    elif status == 'processed':
        orders = Order.query.filter_by(distributor_id=current_user.id, status='processed').all()
    else:  # pending
        orders = Order.query.filter_by(distributor_id=current_user.id, status='pending').all()
    
    return render_template('distributor_orders.html', orders=orders, status=status)

@distributor_bp.route('/order/<int:order_id>/process')
def process_order(order_id):
    order = Order.query.get_or_404(order_id)
    
    if order.distributor_id != current_user.id:
        flash('You do not have permission to process this order', 'danger')
        return redirect(url_for('distributor.process_orders'))
    
    # Update order status
    order.status = 'processed'
    db.session.commit()
    
    flash('Order processed successfully', 'success')
    return redirect(url_for('distributor.process_orders'))

@distributor_bp.route('/invoices')
def custom_invoices():
    return render_template('distributor_invoices.html')

@distributor_bp.route('/history')
def order_history():
    return render_template('distributor_history.html')

@distributor_bp.route('/reports')
def reports():
    return render_template('distributor_reports.html')

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']