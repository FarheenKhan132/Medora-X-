from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from ..models import db, User
from .. import app

admin_bp = Blueprint('admin', __name__)

@admin_bp.before_request
@login_required
def require_admin():
    if not current_user.is_authenticated or current_user.role != 'admin':
        flash('You do not have permission to access this page', 'danger')
        return redirect(url_for('auth.login'))

@admin_bp.route('/dashboard')
def dashboard():
    # Get counts for dashboard cards
    total_users = User.query.count()
    approved_distributors = User.query.filter_by(role='distributor', is_approved=True).count()
    active_retailers = User.query.filter_by(role='retailer').count()
    pending_approvals = User.query.filter_by(role='distributor', is_approved=False).count()
    
    return render_template('admin_dashboard.html',
                         total_users=total_users,
                         approved_distributors=approved_distributors,
                         active_retailers=active_retailers,
                         pending_approvals=pending_approvals)

@admin_bp.route('/users')
def manage_users():
    users = User.query.all()
    return render_template('admin_users.html', users=users)

@admin_bp.route('/distributors')
def approve_distributors():
    status = request.args.get('status', 'pending')
    
    if status == 'all':
        distributors = User.query.filter_by(role='distributor').all()
    elif status == 'approved':
        distributors = User.query.filter_by(role='distributor', is_approved=True).all()
    elif status == 'rejected':
        distributors = User.query.filter_by(role='distributor', is_approved=False).all()
    else:  # pending
        distributors = User.query.filter_by(role='distributor', is_approved=False).all()
    
    return render_template('admin_distributors.html', distributors=distributors, status=status)

@admin_bp.route('/distributor/<int:distributor_id>/approve')
def approve_distributor(distributor_id):
    distributor = User.query.get_or_404(distributor_id)
    if distributor.role != 'distributor':
        flash('Invalid distributor', 'danger')
        return redirect(url_for('admin.approve_distributors'))
    
    distributor.is_approved = True
    db.session.commit()
    
    flash('Distributor approved successfully', 'success')
    return redirect(url_for('admin.approve_distributors'))

@admin_bp.route('/distributor/<int:distributor_id>/reject')
def reject_distributor(distributor_id):
    distributor = User.query.get_or_404(distributor_id)
    if distributor.role != 'distributor':
        flash('Invalid distributor', 'danger')
        return redirect(url_for('admin.approve_distributors'))
    
    # In a real app, you might want to archive instead of delete
    db.session.delete(distributor)
    db.session.commit()
    
    flash('Distributor rejected and removed', 'success')
    return redirect(url_for('admin.approve_distributors'))

@admin_bp.route('/reports')
def reports():
    return render_template('admin_reports.html')