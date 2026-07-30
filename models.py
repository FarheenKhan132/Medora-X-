from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
db = SQLAlchemy()

class Admin(db.Model):
    __tablename__ = 'admin'
    admin_id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(500), nullable=False)

    def set_password(self, password):
        self.password = generate_password_hash(password)
        
    def check_password(self, password):
        return check_password_hash(self.password, password)

class Distributor(db.Model):
    __tablename__ = 'distributor'
    distributor_id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100))
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(500), nullable=False)
    phone = db.Column(db.String(20))
    business_name = db.Column(db.String(100))
    drug_license_number = db.Column(db.String(100))
    license_photo = db.Column(db.String(255))
    approval_status = db.Column(db.Enum('Pending','Approved','Rejected'), default='Pending')
    registered_on = db.Column(db.DateTime, default=datetime.utcnow)
    approval_date = db.Column(db.DateTime, nullable=True)
    
    def set_password(self, plain_password):
        self.password = generate_password_hash(plain_password)

    def check_password(self, plain_password):
        return check_password_hash(self.password, plain_password)

class Retailer(db.Model):
    __tablename__ = 'retailer'
    retailer_id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100))
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(500), nullable=False)
    phone = db.Column(db.String(20))
    business_name = db.Column(db.String(100))
    business_license_number = db.Column(db.String(100))
    address=db.Column(db.String(100))
    approval_status = db.Column(db.Enum('Pending','Approved','Rejected'), default='Pending')
    registered_on = db.Column(db.DateTime, default=datetime.utcnow)
    approved_by = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'))
    approved_at = db.Column(db.DateTime)

    distributor = db.relationship('Distributor', backref='approved_retailers')

    def set_password(self, plain_password):
        self.password = generate_password_hash(plain_password)

    def check_password(self, plain_password):
        return check_password_hash(self.password, plain_password)

class Medicine(db.Model):
    __tablename__ = 'medicine'
    medicine_id = db.Column(db.Integer, primary_key=True)
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'))
    name = db.Column(db.String(100))
    category = db.Column(db.String(50))
    batch_no = db.Column(db.String(50))
    expiry_date = db.Column(db.Date)
    description = db.Column(db.Text)
    price = db.Column(db.Numeric(10,2))
    stock_quantity = db.Column(db.Integer)
    shelf_life_color = db.Column(db.Enum('Green','Yellow','Red'))
    image_path = db.Column(db.String(255))
    registered_on = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationship
    distributor = db.relationship('Distributor', backref='medicines')
    
    def __repr__(self):
        return f'<Medicine {self.name}>'

class Order(db.Model):
    __tablename__ = 'orders'
    order_id = db.Column(db.Integer, primary_key=True)
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'))
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'))
    order_date = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.Enum('Pending','Processing','Shipped','Delivered','Processed','Cancelled','Payment Submitted','Payment Rejected','Payment Verified','Delivery'), default='Pending')
    total_amount = db.Column(db.Numeric(10,2))
    retailer = db.relationship('Retailer', backref='orders')
    items = db.relationship('OrderItem', backref='order')
    distributor = db.relationship('Distributor', backref='orders')
    invoice = db.relationship('Invoice', back_populates='order', uselist=False)

class OrderItem(db.Model):
    __tablename__ = 'order_item'
    order_item_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.order_id'))
    medicine_id = db.Column(db.Integer, db.ForeignKey('medicine.medicine_id'))
    quantity = db.Column(db.Integer)
    price = db.Column(db.Numeric(10,2))
    medicine = db.relationship('Medicine', backref='order_items')

class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    
    # Use one of these based on your use case
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'), nullable=True)
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'), nullable=True)
    
    order_id = db.Column(db.Integer, db.ForeignKey('orders.order_id'), nullable=True)
    title = db.Column(db.String(100), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    notification_type = db.Column(db.String(50))  # 'order', 'payment', 'system'

    # Relationships
    retailer = db.relationship('Retailer', backref='notifications')
    distributor = db.relationship('Distributor', backref='notifications')
    order = db.relationship('Order', backref='notifications')

    
    def __repr__(self):
        return f'<Notification {self.id} - {self.title}>'

class Invoice(db.Model):
    __tablename__ = 'invoice'
    invoice_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.order_id'))
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'))
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id')) 
    invoice_date = db.Column(db.DateTime, default=datetime.utcnow)
    due_date = db.Column(db.DateTime)
    status = db.Column(db.String(50))  # Pending, Paid, Overdue, etc.
    total_amount = db.Column(db.Float)
    payment_date = db.Column(db.DateTime)
    amount = db.Column(db.Float) 
    payment_id = db.Column(db.Integer, db.ForeignKey('payment.payment_id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    payment_status = db.Column(db.String(20), default='Pending') 
    payment_proof = db.Column(db.String(255))
    # Relationshipsw
    order = db.relationship('Order', back_populates='invoice')
    payment = db.relationship('Payment', foreign_keys=[payment_id], backref='invoices')
    
    retailer = db.relationship('Retailer', backref='invoices')
    distributor = db.relationship('Distributor', backref='invoices')
   
class PasswordReset(db.Model):
    __tablename__ = 'password_reset'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False)
    token = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime)


# In models.py (add these if not existing)
class Reward(db.Model):
    reward_id = db.Column(db.Integer, primary_key=True)
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'))
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'))
    points = db.Column(db.Integer, nullable=False)
    description = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expiry_date = db.Column(db.DateTime)
    is_redeemed = db.Column(db.Boolean, default=False)
    redeemed_at = db.Column(db.DateTime)

class RetailerRewardPoints(db.Model):
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'), primary_key=True)
    total_points = db.Column(db.Integer, default=0)
    redeemed_points = db.Column(db.Integer, default=0)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow)

class Delivery(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.order_id'))
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'))  # ← Make sure this exists
    status = db.Column(db.String(50))
    delivery_date = db.Column(db.DateTime)
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'))
    shipping_date = db.Column(db.DateTime) 
    expected_delivery = db.Column(db.DateTime)
    # Add relationship if needed
    retailer = db.relationship('Retailer', backref='deliveries')
    
    distributor = db.relationship('Distributor', backref='deliveries') 


class Payment(db.Model):
    payment_id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.order_id'), nullable=False)
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'), nullable=False)
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'), nullable=False)
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoice.invoice_id'))  # 👈 ADD THIS LINE
    amount = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(50), nullable=False)
    transaction_id = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(50), default='Pending Verification')
    proof_path = db.Column(db.String(255))
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)
    verified_at = db.Column(db.DateTime)
    rejection_reason = db.Column(db.Text)

    # Relationships
    order = db.relationship('Order', backref='payments')
    retailer = db.relationship('Retailer', backref='payments')
    distributor = db.relationship('Distributor', backref='payments')
    invoice = db.relationship('Invoice', foreign_keys=[invoice_id], backref='payments', overlaps="payment")

    __table_args__ = (
    db.UniqueConstraint('order_id', 'retailer_id', 'status', name='unique_payment_per_status'),
)

# Add to models.py
class DistributorRetailerApproval(db.Model):
    __tablename__ = 'distributor_retailer_approval'
    id = db.Column(db.Integer, primary_key=True)
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'))
    retailer_id = db.Column(db.Integer, db.ForeignKey('retailer.retailer_id'))
    status = db.Column(db.Enum('Pending', 'Approved', 'Rejected'), default='Pending')
    decision_date = db.Column(db.DateTime)
    
    distributor = db.relationship('Distributor', backref='retailer_approvals')
    retailer = db.relationship('Retailer', backref='distributor_approvals')
    
    __table_args__ = (
        db.UniqueConstraint('distributor_id', 'retailer_id', name='unique_distributor_retailer'),
    )

class Inventory(db.Model):
    __tablename__ = 'inventory'
    inventory_id = db.Column(db.Integer, primary_key=True)
    medicine_id = db.Column(db.Integer, db.ForeignKey('medicine.medicine_id'))
    distributor_id = db.Column(db.Integer, db.ForeignKey('distributor.distributor_id'))
    batch_number = db.Column(db.String(50))
    expiry_date = db.Column(db.Date)
    quantity = db.Column(db.Integer)
    threshold = db.Column(db.Integer, default=10)
    shelf_life_status = db.Column(db.Enum('Good', 'Warning', 'Expired'))
    last_updated = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    medicine = db.relationship('Medicine', backref='inventory_items')
    distributor = db.relationship('Distributor', backref='inventory')

# In your models.py or app.py (if you're using SQLAlchemy directly)
