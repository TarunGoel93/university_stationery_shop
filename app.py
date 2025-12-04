# app.py
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory, jsonify
from werkzeug.utils import secure_filename
import os
from config import Config
from models import db, User, Order, OrderItem, UploadedFile, Inventory

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

def setup_database():
    with app.app_context():
        db.create_all()
        
        # 1. SETUP INVENTORY (If empty)
        if db.session.query(Inventory.id).first() is None:
            items = [
                Inventory(item_name="Notebook (200 Pages)", quantity=100, price=50, image_url="https://via.placeholder.com/300/4CAF50/white?text=Notebook"),
                Inventory(item_name="Blue Ball Pen", quantity=200, price=10, image_url="https://via.placeholder.com/300/2196F3/white?text=Blue+Pen"),
                Inventory(item_name="HB Pencil", quantity=150, price=5, image_url="https://via.placeholder.com/300/FF9800/white?text=Pencil"),
                Inventory(item_name="A4 Sheets (100)", quantity=50, price=180, image_url="https://via.placeholder.com/300/9C27B0/white?text=A4"),
                Inventory(item_name="Highlighter", quantity=80, price=25, image_url="https://via.placeholder.com/300/FFC107/black?text=Highlighter"),
            ]
            db.session.bulk_save_objects(items)
            db.session.commit()
            print("Inventory items added!")

        # 2. SETUP FIXED OWNER LOGIN
        # Check if an admin exists, if not, create the fixed owner account
        admin_user = User.query.filter_by(role='admin').first()
        if not admin_user:
            owner = User(name='Shop Owner', email='owner@shop.com', role='admin')
            owner.set_password('owner123') # <--- FIXED PASSWORD
            db.session.add(owner)
            db.session.commit()
            print("Owner account created: owner@shop.com / owner123")

def get_or_create_cart():
    if 'cart_order_id' not in session:
        order = Order(user_id=session['user_id'], status='Cart', submitted=False)
        db.session.add(order)
        db.session.commit()
        session['cart_order_id'] = order.id
        return order

    order = Order.query.get(session['cart_order_id'])
    
    if order and not order.submitted and order.user_id == session['user_id']:
        return order
    
    order = Order(user_id=session['user_id'], status='Cart', submitted=False)
    db.session.add(order)
    db.session.commit()
    session['cart_order_id'] = order.id
    return order

@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return redirect(url_for('student_dashboard' if session.get('role') == 'student' else 'admin_dashboard'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(email=request.form['email']).first()
        if user and user.check_password(request.form['password']):
            session['user_id'] = user.id
            session['role'] = user.role
            # Redirect based on role
            if user.role == 'admin':
                return redirect(url_for('admin_dashboard'))
            else:
                return redirect(url_for('student_dashboard'))
        flash('Invalid credentials. Try again.')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        if User.query.filter_by(email=request.form['email']).first():
            flash('Email already exists')
        else:
            # FORCE ROLE TO STUDENT (Security: Users can only register as students)
            user = User(name=request.form['name'], email=request.form['email'], role='student')
            user.set_password(request.form['password'])
            db.session.add(user)
            db.session.commit()
            flash('Registered successfully! Please Login.')
            return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/student_dashboard')
def student_dashboard():
    if session.get('role') != 'student':
        return redirect(url_for('login'))
    return render_template('student_dashboard.html')

# ==================== OWNER DASHBOARD ROUTES ====================
@app.route('/admin_dashboard')
def admin_dashboard():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
    # Show orders that are submitted (Received, Packed, etc.)
    orders = Order.query.filter(Order.submitted == True).order_by(Order.created_at.desc()).all()
    return render_template('admin_dashboard.html', orders=orders)

@app.route('/pack_order/<int:order_id>', methods=['POST'])
def pack_order(order_id):
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
    order = Order.query.get_or_404(order_id)
    order.status = 'Packed - Ready for Pickup'
    db.session.commit()
    flash(f'Order #{order.id} marked as Packed!')
    return redirect(url_for('admin_dashboard'))

@app.route('/mark_delivered/<int:order_id>', methods=['POST'])
def mark_delivered(order_id):
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
    order = Order.query.get_or_404(order_id)
    order.status = 'Delivered'
    db.session.commit()
    flash(f'Order #{order.id} marked as Delivered')
    return redirect(url_for('admin_dashboard'))

# ==================== STUDENT SHOPPING ROUTES ====================
@app.route('/stationery_shop')
def stationery_shop():
    if session.get('role') != 'student':
        return redirect(url_for('login'))
    items = Inventory.query.all()
    order = get_or_create_cart()
    cart_qty = {i.item_name: i.quantity for i in order.items}
    return render_template('stationery_shop.html', items=items, cart_qty=cart_qty, total=order.total_amount)

@app.route('/update_cart', methods=['POST'])
def update_cart():
    if session.get('role') != 'student':
        return jsonify({'error': 'Login required'}), 401
    data = request.get_json()
    item = Inventory.query.get(data['item_id'])
    delta = data['delta']
    order = get_or_create_cart()
    existing = next((i for i in order.items if i.item_name == item.item_name), None)

    if existing:
        new_qty = existing.quantity + delta
        if new_qty <= 0:
            order.total_amount -= existing.quantity * existing.price
            item.quantity += existing.quantity
            db.session.delete(existing)
        else:
            if delta > 0 and item.quantity < delta:
                return jsonify({'error': 'Not enough stock'}), 400
            existing.quantity = new_qty
            order.total_amount += delta * item.price
            item.quantity -= delta
    else:
        if delta > 0 and item.quantity >= 1:
            new_item = OrderItem(order_id=order.id, item_name=item.item_name, quantity=1, price=item.price)
            db.session.add(new_item)
            order.total_amount += item.price
            item.quantity -= 1
    db.session.commit()
    return jsonify({'cart_qty': {i.item_name: i.quantity for i in order.items}, 'total': order.total_amount})

@app.route('/upload_document', methods=['GET', 'POST'])
def upload_document():
    if session.get('role') != 'student':
        return redirect(url_for('login'))
    if request.method == 'POST':
        file = request.files['file']
        copies = int(request.form['copies'])
        page_type = request.form['page_type']
        print_type = request.form['print_type']
        if file:
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            order = get_or_create_cart()
            cost = copies * (10 if print_type == 'color' else 5)
            db.session.add(UploadedFile(order_id=order.id, filename=filename, copies=copies, page_type=page_type, print_type=print_type))
            order.total_amount += cost
            db.session.commit()
            flash('Document added to cart!')
            return redirect(url_for('cart'))
    return render_template('upload_document.html')

@app.route('/cart')
def cart():
    if session.get('role') != 'student':
        return redirect(url_for('login'))
    order = get_or_create_cart()
    return render_template('cart.html', order=order)

@app.route('/checkout')
def checkout():
    order = get_or_create_cart()
    if order.total_amount <= 0:
        flash('Cart is empty!')
        return redirect(url_for('cart'))
    return render_template('checkout_cod.html', order=order)

@app.route('/place_order_cod', methods=['POST'])
def place_order_cod():
    order = get_or_create_cart()
    if order.total_amount <= 0:
        return redirect(url_for('cart'))
    
    # Set status to Received
    order.submitted = True
    order.status = 'Received (COD)'
    db.session.commit()
    session.pop('cart_order_id', None)
    
    return redirect(url_for('order_success', amount=order.total_amount))

@app.route('/order_success')
def order_success():
    amount = request.args.get('amount', '0')
    return render_template('order_success.html', amount=amount)

@app.route('/order_tracking')
def order_tracking():
    if session.get('role') != 'student':
        return redirect(url_for('login'))
    orders = Order.query.filter_by(user_id=session['user_id'], submitted=True).order_by(Order.created_at.desc()).all()
    return render_template('order_tracking.html', orders=orders)

@app.route('/remove_file/<int:file_id>')
def remove_file(file_id):
    file = UploadedFile.query.get(file_id)
    if file and file.order.user_id == session['user_id'] and not file.order.submitted:
        cost = file.copies * (10 if file.print_type == 'color' else 5)
        file.order.total_amount -= cost
        db.session.delete(file)
        db.session.commit()
    return redirect(url_for('cart'))

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == '__main__':
    setup_database()
    app.run(debug=True)