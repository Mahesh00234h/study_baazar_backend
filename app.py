
import os
import random
import string
import logging
import base64
from io import BytesIO
from datetime import datetime, timedelta
from typing import Dict, Any
from datetime import datetime, timedelta, timezone
import json

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_mail import Mail, Message
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, PyMongoError
from cloudinary.uploader import upload
from cloudinary import config
from werkzeug.utils import secure_filename
from gridfs import GridFS
import jwt
import bcrypt

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("StudyBaazarApp")

# Initialize Flask app
app = Flask(__name__)

# Enable CORS for specific origins (include your frontend ports)
CORS(
    app,
    origins=['https://study-baazar.vercel.app'],  # Include localhost for dev if needed
    methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
    allow_headers=['Content-Type', 'Authorization'],
    supports_credentials=True,
    max_age=600
)

# Force headers after response for CORS compatibility
@app.after_request
def after_request(response):
    origin = request.headers.get('Origin')
    if origin:
        response.headers.add('Access-Control-Allow-Origin', origin)
    response.headers.add('Access-Control-Allow-Credentials', 'true')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,POST,PUT,DELETE,OPTIONS')
    return response

# Configure Cloudinary
config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)

# MongoDB Configuration
mongo_uri = os.getenv("MONGO_URI")
client = MongoClient(mongo_uri)
try:
    client.admin.command('ping')
    logger.info("MongoDB connection successful")
except ConnectionFailure as e:
    logger.error(f"MongoDB connection failed: {str(e)}")
    raise

# MongoDB Collections
db = client.study_baazar_new
users_collection = db.users
otp_collection = db.otp
products_collection = db.products
carts_collection = db.carts
wishlist_collection = db.wishlist
orders_collection = db.orders

# Flask-Mail Configuration
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_USERNAME')
mail = Mail(app)

# JWT Configuration
SECRET_KEY = os.getenv('SECRET_KEY', 'your-secret-key')

# Utility: Send Email
def send_email(to: str, subject: str, body: str) -> bool:
    try:
        msg = Message(subject, recipients=[to], body=body)
        mail.send(msg)
        logger.debug(f"Email sent successfully to {to}")
        return True
    except Exception as e:
        logger.error(f"Failed to send email to {to}: {str(e)}")
        return False

# Utility: Generate OTP
def generate_otp() -> str:
    return ''.join(random.choices(string.digits, k=6))

def generate_order_id() -> str:
    return 'ORD' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=5))   




def authenticate_token():
    token = request.headers.get('Authorization')
    if not token:
        logger.error("No authorization token provided")
        return jsonify({'error': 'Authorization token required'}), 401
    try:
        token = token.replace('Bearer ', '')
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        return payload
    except jwt.ExpiredSignatureError:
        logger.error("Token has expired")
        return jsonify({'error': 'Token has expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401

# Health check endpoint
@app.route('/api/health', methods=['GET'])
def health_check():
    try:
        client.admin.command('ping')
        return jsonify({'status': 'healthy', 'mongodb': 'connected'}), 200
    except PyMongoError:
        return jsonify({'status': 'unhealthy', 'mongodb': 'disconnected'}), 500

# User Signup
@app.route('/api/auth/signup', methods=['POST', 'OPTIONS'])
def user_signup():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    data = request.get_json()
    logger.debug(f"Signup request received: {data}")

    required_fields = ['name', 'email', 'phone', 'college', 'course', 'password']
    if not all(field in data for field in required_fields):
        logger.error("Missing required fields in signup request")
        return jsonify({'error': 'Missing required fields'}), 400

    email = data['email']
    if users_collection.find_one({'email': email}):
        logger.error(f"Email already registered: {email}")
        return jsonify({'error': 'Email already registered'}), 409

    # Hash password and store as string
    hashed_password = bcrypt.hashpw(data['password'].encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    otp = generate_otp()
    user_data = {
        'name': data['name'],
        'email': email,
        'phone': data['phone'],
        'college': data['college'],
        'course': data['course'],
        'password': hashed_password,
        'is_verified': False,
        'created_at': datetime.utcnow()
    }

    try:
        users_collection.insert_one(user_data)
        otp_collection.insert_one({
            'email': email,
            'otp': otp,
            'created_at': datetime.utcnow(),
            'expires_at': datetime.utcnow() + timedelta(minutes=10)
        })
        email_sent = send_email(
            email,
            'Study Baazar - OTP Verification',
            f'Your OTP for account verification is: {otp}'
        )
        if not email_sent:
            users_collection.delete_one({'email': email})
            otp_collection.delete_one({'email': email})
            logger.error(f"Failed to send OTP to {email}")
            return jsonify({'error': 'Failed to send OTP'}), 500

        logger.info(f"OTP sent to {email}")
        return jsonify({'message': f'OTP sent to {email}'}), 201
    except PyMongoError as e:
        logger.error(f"Database error during signup: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Unexpected error during signup: {str(e)}")
        return jsonify({'error': 'Unexpected error'}), 500

# User Signin
@app.route('/api/auth/signin', methods=['POST', 'OPTIONS'])
def user_signin():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    data = request.get_json()
    logger.debug(f"Signin request received: {data}")

    required_fields = ['email', 'password']
    if not all(field in data for field in required_fields):
        logger.error("Missing required fields in signin request")
        return jsonify({'error': 'Missing required fields'}), 400

    user = users_collection.find_one({'email': data['email']})
    if not user:
        logger.error(f"User not found: {data['email']}")
        return jsonify({'error': 'Invalid credentials'}), 401

    if not user.get('is_verified', False):
        logger.error(f"Email not verified for user: {data['email']}")
        return jsonify({'error': 'Email not verified'}), 403

    # Handle both string and bytes passwords
    stored_password = user['password']
    if isinstance(stored_password, str):
        stored_password = stored_password.encode('utf-8')
    # If it's already bytes, no conversion needed

    if not bcrypt.checkpw(data['password'].encode('utf-8'), stored_password):
        logger.error(f"Invalid password for user: {data['email']}")
        return jsonify({'error': 'Invalid credentials'}), 401

    token = jwt.encode({
        'email': user['email'],
        'exp': datetime.utcnow() + timedelta(hours=24)
    }, SECRET_KEY, algorithm='HS256')

    logger.info(f"User signed in: {data['email']}")
    return jsonify({
        'message': 'Sign in successful',
        'access_token': token,
        'user': {
            'name': user['name'],
            'email': user['email'],
            'phone': user['phone'],
            'college': user['college'],
            'course': user['course']
        }
    }), 200

# Verify OTP
@app.route('/api/auth/verify-otp', methods=['POST', 'OPTIONS'])
def verify_otp():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    data = request.get_json()
    logger.debug(f"OTP verification request received: {data}")

    required_fields = ['email', 'otp']
    if not all(field in data for field in required_fields):
        logger.error("Missing required fields in OTP verification request")
        return jsonify({'error': 'Missing required fields'}), 400

    otp_record = otp_collection.find_one({
        'email': data['email'],
        'otp': data['otp'],
        'expires_at': {'$gt': datetime.utcnow()}
    })

    if not otp_record:
        logger.error(f"Invalid or expired OTP for email: {data['email']}")
        return jsonify({'error': 'Invalid or expired OTP'}), 400

    users_collection.update_one(
        {'email': data['email']},
        {'$set': {'is_verified': True}}
    )
    otp_collection.delete_one({'email': data['email']})

    token = jwt.encode({
        'email': data['email'],
        'exp': datetime.utcnow() + timedelta(hours=24)
    }, SECRET_KEY, algorithm='HS256')

    logger.info(f"OTP verified for email: {data['email']}")
    return jsonify({
        'message': 'OTP verified successfully',
        'access_token': token
    }), 200

# Resend OTP
@app.route('/api/auth/resend-otp', methods=['POST', 'OPTIONS'])
def resend_otp():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    data = request.get_json()
    logger.debug(f"Resend OTP request received: {data}")

    if 'email' not in data:
        logger.error("Missing email in resend OTP request")
        return jsonify({'error': 'Email is required'}), 400

    user = users_collection.find_one({'email': data['email']})
    if not user:
        logger.error(f"User not found for resend OTP: {data['email']}")
        return jsonify({'error': 'User not found'}), 404

    if user.get('is_verified', False):
        logger.error(f"User already verified: {data['email']}")
        return jsonify({'error': 'User already verified'}), 400

    otp = generate_otp()
    otp_collection.delete_one({'email': data['email']})
    otp_collection.insert_one({
        'email': data['email'],
        'otp': otp,
        'created_at': datetime.utcnow(),
        'expires_at': datetime.utcnow() + timedelta(minutes=10)
    })

    email_sent = send_email(
        data['email'],
        'Study Baazar - OTP Verification',
        f'Your new OTP for account verification is: {otp}'
    )
    if not email_sent:
        logger.error(f"Failed to send OTP to {data['email']}")
        return jsonify({'error': 'Failed to send OTP'}), 500

    logger.info(f"New OTP sent to {data['email']}")
    return jsonify({'message': f'New OTP sent to {data['email']}'}), 200

# Test Email Endpoint
@app.route('/api/test-email', methods=['GET'])
def test_email():
    logger.debug("Test email request received")
    success = send_email(
        "test@example.com",
        "Test Email",
        "This is a test email from Study Baazar."
    )
    logger.debug(f"Test email result: {'Success' if success else 'Failed'}")
    return jsonify({'success': success}), 200

# Other Endpoints (unchanged from original)
@app.route('/api/products', methods=['GET'])
def get_products():
    try:
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            logger.error("No token provided for get_products")
            return jsonify({'error': 'No token provided'}), 401
        try:
            token = auth_header.split(' ')[1]
            jwt.decode(token, SECRET_KEY, algorithms=['HS256'])  # Validate token
            products = products_collection.find()
            product_list = [
                {
                    'id': product['product_id'],  # Map to id (number)
                    'title': product.get('title', ''),
                    'price': product.get('price', 0),
                    'originalPrice': product.get('original_price', 0),
                    'seller': product.get('seller', ''),
                    'college': product.get('college', ''),
                    'image': product.get('image', ''),
                    'rating': product.get('rating', 0),
                    'condition': product.get('condition', ''),
                    'category': product.get('category', '').lower()  # Normalize to lowercase
                }
                for product in products
            ]
            logger.debug(f"Retrieved {len(product_list)} products: {[p['id'] for p in product_list]}")
            return jsonify(product_list), 200
        except jwt.ExpiredSignatureError:
            logger.error("Token expired")
            return jsonify({'error': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            logger.error("Invalid token")
            return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving products: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

@app.route('/api/cart', methods=['GET'])
def get_cart():
    try:
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            logger.error("No token provided for get_cart")
            return jsonify({'error': 'No token provided'}), 401
        try:
            token = auth_header.split(' ')[1]
            payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
            email = payload['email']
            cart = carts_collection.find_one({'email': email})
            if not cart:
                logger.debug(f"No cart found for user: {email}")
                return jsonify({'items': []}), 200
            items = [
                {
                    'id': item['product_id'],
                    'title': product.get('title', ''),
                    'price': product.get('price', 0),
                    'originalPrice': product.get('original_price', 0),
                    'seller': product.get('seller', ''),
                    'sellerEmail': product.get('seller_email', ''),  # Ensure this is included
                    'college': product.get('college', ''),
                    'image': product.get('image', ''),
                    'rating': product.get('rating', 0),
                    'condition': product.get('condition', ''),
                    'quantity': item['quantity']
                }
                for item in cart.get('items', [])
                for product in [products_collection.find_one({'product_id': item['product_id']})]
                if product
            ]
            logger.debug(f"Retrieved cart for user: {email}, items: {len(items)}")
            return jsonify({'items': items}), 200
        except jwt.ExpiredSignatureError:
            logger.error("Token expired")
            return jsonify({'error': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            logger.error("Invalid token")
            return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving cart: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
# Remove from Cart (optimized with $pull)
@app.route('/api/cart/<product_id>', methods=['DELETE'])
def remove_from_cart(product_id):
    logger.debug(f"Received remove_from_cart request: product_id={product_id}, method=DELETE")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for removing from cart")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']

        try:
            product_id = int(product_id)
        except (ValueError, TypeError):
            logger.error(f"Invalid product_id: {product_id}")
            return jsonify({'error': 'Invalid product_id'}), 400

        result = carts_collection.update_one(
            {'email': email},
            {'$pull': {'items': {'product_id': product_id}}}
        )
        if result.modified_count == 0:
            logger.error(f"Item not found in cart: {product_id} for user: {email}")
            return jsonify({'error': 'Item not found in cart'}), 404

        logger.info(f"Removed item {product_id} from cart for user: {email}")
        return jsonify({'message': 'Item removed from cart'}), 200

    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error removing from cart: {str(e)}")
        return jsonify({'error': 'Database error'}), 500




@app.route('/api/categories', methods=['GET'])
def get_categories():
    try:
        categories = [
            {"name": "Textbooks", "count": products_collection.count_documents({"category": {"$regex": "^textbooks$", "$options": "i"}}), "color": "bg-primary"},
            {"name": "Stationery", "count": products_collection.count_documents({"category": {"$regex": "^stationery$", "$options": "i"}}), "color": "bg-secondary"},
            {"name": "Lab Equipment", "count": products_collection.count_documents({"category": {"$regex": "^lab equipment$", "$options": "i"}}), "color": "bg-accent"},
            {"name": "Electronics", "count": products_collection.count_documents({"category": {"$regex": "^electronics$", "$options": "i"}}), "color": "bg-success"}
        ]
        logger.debug(f"Retrieved {len(categories)} categories: {[c['name'] + ': ' + str(c['count']) for c in categories]}")
        return jsonify(categories), 200
    except PyMongoError as e:
        logger.error(f"Database error retrieving categories: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Recent Products
@app.route('/api/products/recent', methods=['GET'])
def get_recent_products():
    try:
        products = products_collection.find().sort('created_at', -1).limit(10)
        product_list = [
            {
                'id': product['product_id'],  # Map product_id to id
                'title': product.get('title', ''),
                'price': product.get('price', 0),
                'originalPrice': product.get('original_price', 0),
                'seller': product.get('seller', ''),
                'college': product.get('college', ''),
                'image': product.get('image', ''),
                'rating': product.get('rating', 0),
                'condition': product.get('condition', ''),
                'category': product.get('category', '')
            }
            for product in products
        ]
        logger.info(f"Retrieved {len(product_list)} recent products: {[p['id'] for p in product_list]}")
        return jsonify(product_list), 200
    except Exception as e:
        logger.error(f"Error in get_recent_products: {str(e)}")
        return jsonify({'error': 'Server error'}), 500

# Recent Orders
@app.route('/api/orders/recent', methods=['GET'])
def get_recent_orders():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for orders")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        orders = list(orders_collection.find(
            {'email': email}, {'_id': 0, 'id': 1, 'item': 1, 'amount': 1, 'status': 1, 'date': 1}
        ).sort('created_at', -1).limit(3))
        logger.debug(f"Retrieved {len(orders)} recent orders for user: {email}")
        return jsonify(orders), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving orders: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# User Activity Stats
@app.route('/api/user/activity', methods=['GET'])
def get_user_activity():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for activity stats")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        total_orders = orders_collection.count_documents({'email': email})
        money_saved = sum(order.get('amount', 0) for order in orders_collection.find({'email': email}))
        wishlist_count = wishlist_collection.count_documents({'email': email})
        cart = carts_collection.find_one({'email': email}) or {'items': []}
        cart_count = sum(item.get('quantity', 0) for item in cart['items'])
        logger.debug(f"Retrieved activity stats for user: {email}")
        return jsonify({
            'totalOrders': total_orders,
            'moneySaved': money_saved,
            'wishlistItems': wishlist_count,
            'cartItems': cart_count
        }), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving activity stats: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Add to Cart
@app.route('/api/cart', methods=['POST'])
@app.route('/api/cart/<product_id>', methods=['POST'])
def add_to_cart(product_id=None):
    logger.debug(f"Received add_to_cart request: product_id={product_id}, method=POST")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for adding to cart")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        data = request.get_json() or {}
        product_id = product_id or data.get('product_id')
        if not product_id:
            logger.error("No product_id provided")
            return jsonify({'error': 'No product_id provided'}), 400
        try:
            product_id = int(product_id)
        except (ValueError, TypeError):
            logger.error(f"Invalid product_id: {product_id}")
            return jsonify({'error': 'Invalid product_id'}), 400
        quantity = data.get('quantity', 1)
        if not isinstance(quantity, int) or quantity < 1:
            logger.error(f"Invalid quantity: {quantity}")
            return jsonify({'error': 'Invalid quantity'}), 400
        product = products_collection.find_one({'product_id': product_id})
        if not product:
            logger.error(f"Product not found: {product_id}")
            return jsonify({'error': 'Product not found'}), 404
        result = carts_collection.update_one(
            {'email': email, 'items.product_id': product_id},
            {'$set': {'items.$.quantity': quantity}},  # Use $set to update exact quantity
        )
        if result.matched_count:
            logger.info(f"Updated cart for user: {email}, product_id: {product_id}, quantity: {quantity}")
            return jsonify({'message': 'Product quantity updated'}), 200
        carts_collection.update_one(
            {'email': email},
            {'$push': {'items': {'product_id': product_id, 'quantity': quantity}}},
            upsert=True
        )
        logger.info(f"Added to cart for user: {email}, product_id: {product_id}, quantity: {quantity}")
        return jsonify({'message': 'Product added to cart'}), 201
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error adding to cart: {str(e)}, product_id: {product_id}")
        return jsonify({'error': 'Database error'}), 500
    

# Add to Wishlist
@app.route('/api/wishlist', methods=['GET'])
def get_wishlist():
    logger.debug("Received get_wishlist request: method=GET")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for fetching wishlist")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']

        wishlist = wishlist_collection.find_one({'email': email}, {'_id': 0})
        if not wishlist:
            logger.debug(f"No wishlist found for user: {email}")
            return jsonify({'items': []}), 200

        wishlist_items = []
        for item in wishlist.get('items', []):
            product = products_collection.find_one({'product_id': item['product_id']})
            if product:
                wishlist_items.append({
                    'id': item['product_id'],
                    'title': product.get('title', 'Unknown Product'),
                    'price': product.get('price', 0),
                    'originalPrice': product.get('original_price', product.get('price', 0)),
                    'image': product.get('image', '/placeholder.svg'),
                    'condition': product.get('condition', 'Good'),
                    'seller': product.get('seller', 'Unknown'),
                    'college': product.get('college', 'Unknown'),
                })

        logger.info(f"Fetched wishlist for user: {email}")
        return jsonify({'items': wishlist_items}), 200

    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error fetching wishlist: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

@app.route('/api/wishlist/<int:product_id>', methods=['POST'])
def add_to_wishlist(product_id):
    logger.debug(f"Received add_to_wishlist request: product_id={product_id}")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for adding to wishlist")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']

        product = products_collection.find_one({'product_id': product_id})
        if not product:
            logger.error(f"Product not found: {product_id}")
            return jsonify({'error': 'Product not found'}), 404

        wishlist = wishlist_collection.find_one({'email': email})
        if wishlist and any(item['product_id'] == product_id for item in wishlist.get('items', [])):
            logger.debug(f"Product already in wishlist: {product_id}")
            return jsonify({'message': 'Product already in wishlist'}), 200

        wishlist_collection.update_one(
            {'email': email},
            {'$push': {'items': {'product_id': product_id, 'added_at': datetime.utcnow()}}},
            upsert=True
        )
        logger.info(f"Added product {product_id} to wishlist for user: {email}")
        return jsonify({'message': 'Added to wishlist'}), 200

    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error adding to wishlist: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

@app.route('/api/wishlist/<int:product_id>', methods=['DELETE'])
def remove_from_wishlist(product_id):
    logger.debug(f"Received remove_from_wishlist request: product_id={product_id}")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for removing from wishlist")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']

        result = wishlist_collection.update_one(
            {'email': email},
            {'$pull': {'items': {'product_id': product_id}}}
        )
        if result.modified_count == 0:
            logger.debug(f"Product not found in wishlist: {product_id}")
            return jsonify({'message': 'Product not found in wishlist'}), 200

        logger.info(f"Removed product {product_id} from wishlist for user: {email}")
        return jsonify({'message': 'Removed from wishlist'}), 200

    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error removing from wishlist: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    


@app.route('/api/user/avatar', methods=['POST'])
def upload_avatar():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for avatar upload")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        
        if 'avatar' not in request.files:
            logger.error("No avatar file provided")
            return jsonify({'error': 'No avatar file provided'}), 400
        
        file = request.files['avatar']
        if file.filename == '':
            logger.error("No file selected")
            return jsonify({'error': 'No file selected'}), 400
            
        # Upload to Cloudinary
        upload_result = upload(
            file,
            folder="study_baazar/avatars",
            resource_type="image",
            public_id=f"user_{email}_{file.filename}",
            overwrite=True
        )
        
        # Get the secure URL
        avatar_url = upload_result.get('secure_url')
        if not avatar_url:
            logger.error("Failed to get Cloudinary URL")
            return jsonify({'error': 'Failed to upload to Cloudinary'}), 500
            
        # Update user's avatar URL in MongoDB
        result = users_collection.update_one(
            {'email': email},
            {'$set': {'avatar': avatar_url}}
        )
        if result.matched_count == 0:
            logger.error(f"User not found: {email}")
            return jsonify({'error': 'User not found'}), 404
            
        logger.info(f"Avatar uploaded and updated for user: {email}")
        return jsonify({'message': 'Avatar uploaded successfully', 'avatar': avatar_url}), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error uploading avatar: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Cloudinary upload error: {str(e)}")
        return jsonify({'error': 'Cloudinary upload error'}), 500
    


@app.route('/api/user/profile', methods=['GET'])
def get_user_profile():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for profile")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        user = users_collection.find_one({'email': email}, {'_id': 0, 'password': 0})
        if not user:
            logger.error(f"User not found: {email}")
            return jsonify({'error': 'User not found'}), 404
        logger.debug(f"Retrieved profile for user: {email}")
        return jsonify(user), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving profile: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Update User Profile
@app.route('/api/user/profile', methods=['PUT'])
def update_user_profile():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for updating profile")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        data = request.get_json() or {}
        allowed_fields = {'name', 'college', 'phone', 'avatar'}
        update_data = {k: v for k, v in data.items() if k in allowed_fields}
        if not update_data:
            logger.error("No valid fields provided for update")
            return jsonify({'error': 'No valid fields provided'}), 400
        result = users_collection.update_one({'email': email}, {'$set': update_data})
        if result.matched_count == 0:
            logger.error(f"User not found: {email}")
            return jsonify({'error': 'User not found'}), 404
        logger.info(f"Updated profile for user: {email}")
        return jsonify({'message': 'Profile updated successfully'}), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error updating profile: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Change Password
@app.route('/api/user/change-password', methods=['POST'])
def change_password():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for changing password")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        data = request.get_json() or {}
        password = data.get('password')
        confirm_password = data.get('confirmPassword')
        if not password or not confirm_password:
            logger.error("Password or confirm password missing")
            return jsonify({'error': 'Password and confirm password are required'}), 400
        if password != confirm_password:
            logger.error("Passwords do not match")
            return jsonify({'error': 'Passwords do not match'}), 400
        hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        result = users_collection.update_one({'email': email}, {'$set': {'password': hashed_password}})
        if result.matched_count == 0:
            logger.error(f"User not found: {email}")
            return jsonify({'error': 'User not found'}), 404
        logger.info(f"Password changed for user: {email}")
        return jsonify({'message': 'Password changed successfully'}), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error changing password: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Fetch Purchase History
@app.route('/api/orders', methods=['GET'])
def get_orders():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for orders")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        orders = list(orders_collection.find(
            {'email': email}, {'_id': 0, 'id': 1, 'item': 1, 'amount': 1, 'status': 1, 'date': 1}
        ).sort('created_at', -1))
        logger.debug(f"Retrieved {len(orders)} orders for user: {email}")
        return jsonify(orders), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving orders: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Fetch Profile Stats
@app.route('/api/user/stats', methods=['GET'])
def get_user_stats():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for stats")
        return jsonify({'error': 'No token provided'}), 401
    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        total_orders = orders_collection.count_documents({'email': email})
        money_saved = sum(order.get('amount', 0) for order in orders_collection.find({'email': email}))
        wishlist_count = wishlist_collection.count_documents({'email': email})
        cart = carts_collection.find_one({'email': email}) or {'items': []}
        cart_count = sum(item.get('quantity', 0) for item in cart['items'])
        logger.debug(f"Retrieved stats for user: {email}")
        return jsonify({
            'totalOrders': total_orders,
            'moneySaved': money_saved,
            'wishlistItems': wishlist_count,
            'cartItems': cart_count
        }), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving stats: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    


@app.route('/api/user/notifications', methods=['PUT'])
def update_notifications():
  auth_header = request.headers.get('Authorization')
  if not auth_header or not auth_header.startswith('Bearer '):
    return jsonify({'error': 'No token provided'}), 401
  try:
    token = auth_header.split(' ')[1]
    payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
    email = payload['email']
    data = request.get_json() or {}
    notifications = data.get('notifications', False)
    result = users_collection.update_one(
      {'email': email},
      {'$set': {'notifications': notifications}}
    )
    if result.matched_count == 0:
      return jsonify({'error': 'User not found'}), 404
    return jsonify({'message': 'Notifications updated successfully'}), 200
  except jwt.ExpiredSignatureError:
    return jsonify({'error': 'Token expired'}), 401
  except jwt.InvalidTokenError:
    return jsonify({'error': 'Invalid token'}), 401
  except PyMongoError as e:
    return jsonify({'error': 'Database error'}), 500
  









#seller-----------------------------------------------------------------------------------




@app.route('/api/seller/auth/signin', methods=['POST', 'OPTIONS'])
def seller_signin():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    data = request.get_json()
    logger.debug(f"Seller signin request received: {data}")

    required_fields = ['email', 'password']
    if not all(field in data for field in required_fields):
        logger.error("Missing required fields in seller signin request")
        return jsonify({'error': 'Missing required fields'}), 400

    email = data['email']
    password = data['password']

    user = users_collection.find_one({'email': email, 'role': 'seller'})
    if not user:
        logger.error(f"Seller not found or not a seller: {email}")
        return jsonify({'error': 'Invalid credentials'}), 401

    if not user.get('is_verified', False):
        logger.error(f"Email not verified for seller: {email}")
        return jsonify({'error': 'Email not verified'}), 403

    stored_password = user['password']
    if isinstance(stored_password, str):
        stored_password = stored_password.encode('utf-8')

    if not bcrypt.checkpw(password.encode('utf-8'), stored_password):
        logger.error(f"Invalid password for seller: {email}")
        return jsonify({'error': 'Invalid credentials'}), 401

    token = jwt.encode({
        'email': user['email'],
        'exp': datetime.utcnow() + timedelta(hours=24)
    }, SECRET_KEY, algorithm='HS256')

    logger.info(f"Seller signed in: {email}")
    return jsonify({
        'message': 'Sign in successful',
        'authToken': token,  # Changed from access_token to authToken
        'user': {
            'name': user['name'],
            'email': user['email'],
            'phone': user['phone'],
            'college': user['college'],
            'course': user['course'],
            'yearOfStudy': user['yearOfStudy'],
            'description': user.get('description', '')
        }
    }), 200

# Seller OTP Send Route
@app.route('/api/seller/otp/send', methods=['POST', 'OPTIONS'])
def seller_otp():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    data = request.get_json()
    logger.debug(f"Seller OTP request received: {data}")

    required_fields = ['method', 'email']
    if not all(field in data for field in required_fields) or data['method'] != 'email':
        logger.error("Invalid OTP request: Email method required")
        return jsonify({'error': 'Invalid OTP request'}), 400

    email = data['email']
    if users_collection.find_one({'email': email, 'role': 'seller'}):
        logger.error(f"Email already registered as seller: {email}")
        return jsonify({'error': 'Email already registered'}), 409

    otp = ''.join(random.choices(string.digits, k=6))
    try:
        otp_collection.insert_one({
            'email': email,
            'otp': otp,
            'created_at': datetime.utcnow(),
            'expires_at': datetime.utcnow() + timedelta(minutes=10)
        })
        email_sent = send_email(
            email,
            'Study Baazar - Seller OTP Verification',
            f'Your OTP for account verification is: {otp}'
        )
        if not email_sent:
            otp_collection.delete_one({'email': email})
            logger.error(f"Failed to send OTP to {email}")
            return jsonify({'error': 'Failed to send OTP'}), 500

        logger.info(f"OTP sent to {email}")
        return jsonify({'message': f'OTP sent to {email}'}), 200
    except PyMongoError as e:
        logger.error(f"Database error during OTP send: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Unexpected error during OTP send: {str(e)}")
        return jsonify({'error': 'Unexpected error'}), 500
# Seller Register Route
@app.route('/api/seller/signup', methods=['POST', 'OPTIONS'])
def seller_register():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    logger.debug("Seller registration request received")

    # Expect multipart/form-data as per frontend
    required_fields = ['name', 'email', 'phone', 'college', 'course', 'yearOfStudy', 'password', 'otp']
    form_data = request.form
    if not all(field in form_data for field in required_fields):
        logger.error("Missing required fields in seller registration request")
        return jsonify({'error': 'Missing required fields'}), 400

    if 'studentIdImage' not in request.files:
        logger.error("Missing student ID image in seller registration request")
        return jsonify({'error': 'Missing student ID image'}), 400

    email = form_data['email']
    password = form_data['password']
    otp = form_data['otp']
    name = form_data['name']
    phone = form_data['phone']
    college = form_data['college']
    course = form_data['course']
    yearOfStudy = form_data['yearOfStudy']
    description = form_data.get('description', '')

    # Verify OTP
    otp_record = otp_collection.find_one({
        'email': email,
        'otp': otp,
        'expires_at': {'$gt': datetime.utcnow()}
    })
    if not otp_record:
        logger.error(f"Invalid or expired OTP for seller: {email}")
        return jsonify({'error': 'Invalid or expired OTP'}), 400

    # Check if email is already registered
    if users_collection.find_one({'email': email, 'role': 'seller'}):
        logger.error(f"Email already registered as seller: {email}")
        return jsonify({'error': 'Email already registered'}), 409

    # Handle student ID image upload
    file = request.files['studentIdImage']
    filename = secure_filename(file.filename)
    allowed_extensions = {'png', 'jpg', 'jpeg'}
    if not '.' in filename or filename.rsplit('.', 1)[1].lower() not in allowed_extensions:
        logger.error(f"Invalid file type for student ID: {filename}")
        return jsonify({'error': 'Invalid image file type'}), 400

    try:
        # Upload to Cloudinary
        upload_result = upload(file, folder='student_ids', resource_type='image')
        student_id_url = upload_result['secure_url']

        # Hash password
        hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

        # Insert seller data
        user_data = {
            'name': name,
            'email': email,
            'phone': phone,
            'college': college,
            'course': course,
            'yearOfStudy': yearOfStudy,
            'description': description,
            'password': hashed_password,
            'role': 'seller',
            'is_verified': True,
            'studentIdImage': student_id_url,
            'created_at': datetime.utcnow()
        }
        users_collection.insert_one(user_data)

        # Clean up OTP
        otp_collection.delete_one({'email': email})

        # Generate JWT token matching user signin
        token = jwt.encode({
            'email': email,
            'exp': datetime.utcnow() + timedelta(hours=24)
        }, SECRET_KEY, algorithm='HS256')

        logger.info(f"Seller account created: {email}")
        return jsonify({
            'message': 'Seller account created successfully',
            'access_token': token,
            'user': {
                'name': name,
                'email': email,
                'phone': phone,
                'college': college,
                'course': course,
                'yearOfStudy': yearOfStudy,
                'description': description
            }
        }), 201
    except PyMongoError as e:
        logger.error(f"Database error during seller registration: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Unexpected error during seller registration: {str(e)}")
        return jsonify({'error': 'Unexpected error'}), 500
















#---------------------------------------------------


@app.route('/api/seller/stats', methods=['GET'])
def get_seller_stats():
    logger.debug("Received get_seller_stats request: method=GET")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for seller stats")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        user = users_collection.find_one({'email': email, 'role': 'seller'})
        if not user:
            logger.error(f"Seller not found: {email}")
            return jsonify({'error': 'Seller not found'}), 404

        # Calculate stats
        total_products = products_collection.count_documents({'seller_email': email})
        total_orders = orders_collection.count_documents({'seller_email': email})
        total_earnings = sum(order.get('amount', 0) for order in orders_collection.find({'seller_email': email}))
        # Calculate average rating (assuming products have a rating field)
        pipeline = [
            {'$match': {'seller_email': email, 'rating': {'$exists': True}}},
            {'$group': {'_id': None, 'avg_rating': {'$avg': '$rating'}}}
        ]
        avg_rating_result = list(products_collection.aggregate(pipeline))
        avg_rating = round(avg_rating_result[0]['avg_rating'], 1) if avg_rating_result and avg_rating_result[0]['avg_rating'] else 0.0

        # Calculate weekly changes (example logic, adjust as needed)
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        new_products = products_collection.count_documents({
            'seller_email': email,
            'created_at': {'$gte': week_ago}
        })
        new_orders = orders_collection.count_documents({
            'seller_email': email,
            'created_at': {'$gte': week_ago}
        })
        month_ago = datetime.now(timezone.utc) - timedelta(days=30)
        earnings_this_month = sum(order.get('amount', 0) for order in orders_collection.find({
            'seller_email': email,
            'created_at': {'$gte': month_ago}
        }))

        logger.debug(f"Retrieved stats for seller: {email}")
        return jsonify([
            {
                'title': 'Total Products',
                'value': str(total_products),
                'change': f'+{new_products} this week',
                'icon': 'Package',
                'color': 'text-primary'
            },
            {
                'title': 'Total Earnings',
                'value': f'₹{total_earnings:,}',
                'change': f'+₹{earnings_this_month:,} this month',
                'icon': 'DollarSign',
                'color': 'text-success'
            },
            {
                'title': 'Orders Received',
                'value': str(total_orders),
                'change': f'+{new_orders} this week',
                'icon': 'ShoppingBag',
                'color': 'text-secondary'
            },
            {
                'title': 'Average Rating',
                'value': str(avg_rating),
                'change': '+0.2 this month',  # Placeholder, implement actual logic if needed
                'icon': 'Star',
                'color': 'text-accent'
            }
        ]), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving seller stats: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Get Recent Products
@app.route('/api/seller/products/recent', methods=['GET'])
def get_seller_recent_products():
    logger.debug("Received get_seller_recent_products request: method=GET")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for recent products")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        user = users_collection.find_one({'email': email, 'role': 'seller'})
        if not user:
            logger.error(f"Seller not found: {email}")
            return jsonify({'error': 'Seller not found'}), 404

        products = list(products_collection.find(
            {'seller_email': email},
            {
                '_id': 0,
                'id': '$product_id',
                'title': 1,
                'price': 1,
                'original_price': 1,
                'status': 1,
                'views': 1,
                'inquiries': 1,
                'sold': 1,
                'condition': 1
            }
        ).sort('created_at', -1).limit(3))

        logger.debug(f"Retrieved {len(products)} recent products for seller: {email}")
        return jsonify(products), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving recent products: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Get Recent Orders
@app.route('/api/seller/orders/recent', methods=['GET'])
def get_seller_recent_orders():
    logger.debug("Received get_seller_recent_orders request: method=GET")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for recent orders")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        user = users_collection.find_one({'email': email, 'role': 'seller'})
        if not user:
            logger.error(f"Seller not found: {email}")
            return jsonify({'error': 'Seller not found'}), 404

        orders = list(orders_collection.find(
            {'seller_email': email},
            {
                '_id': 0,
                'id': 1,
                'buyer': 1,
                'item': 1,
                'amount': 1,
                'status': 1,
                'date': {'$dateToString': {'format': '%Y-%m-%d', 'date': '$created_at'}}
            }
        ).sort('created_at', -1).limit(3))

        logger.debug(f"Retrieved {len(orders)} recent orders for seller: {email}")
        return jsonify(orders), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error retrieving recent orders: {str(e)}")
        return jsonify({'error': 'Database error'}), 500

# Add New Product
@app.route('/api/seller/products', methods=['POST'])
def add_seller_product():
    logger.debug("Received add_seller_product request: method=POST")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for adding product")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        user = users_collection.find_one({'email': email, 'role': 'seller'})
        if not user:
            logger.error(f"Seller not found: {email}")
            return jsonify({'error': 'Seller not found'}), 404

        required_fields = ['title', 'price', 'original_price', 'condition', 'category']
        form_data = request.form
        if not all(field in form_data for field in required_fields) or 'image' not in request.files:
            logger.error("Missing required fields or image in add product request")
            return jsonify({'error': 'Missing required fields or image'}), 400

        title = form_data['title']
        price = float(form_data['price'])
        original_price = float(form_data['original_price'])
        condition = form_data['condition']
        category = form_data['category']
        description = form_data.get('description', '')

        # Validate file
        file = request.files['image']
        filename = secure_filename(file.filename)
        allowed_extensions = {'png', 'jpg', 'jpeg'}
        if not '.' in filename or filename.rsplit('.', 1)[1].lower() not in allowed_extensions:
            logger.error(f"Invalid file type for product image: {filename}")
            return jsonify({'error': 'Invalid image file type'}), 400

        # Upload image to Cloudinary
        upload_result = upload(file, folder='study_baazar/products', resource_type='image')
        image_url = upload_result.get('secure_url')
        if not image_url:
            logger.error("Failed to upload image to Cloudinary")
            return jsonify({'error': 'Failed to upload image'}), 500

        # Generate unique product_id
        product_id = random.randint(1000, 999999)
        while products_collection.find_one({'product_id': product_id}):
            product_id = random.randint(1000, 999999)

        product_data = {
            'product_id': product_id,
            'title': title,
            'price': price,
            'original_price': original_price,
            'condition': condition,
            'category': category,
            'description': description,
            'image': image_url,
            'seller_email': email,
            'seller': user['name'],
            'college': user['college'],
            'status': 'Active',
            'views': 0,
            'inquiries': 0,
            'sold': False,
            'created_at': datetime.now(timezone.utc)
        }

        products_collection.insert_one(product_data)
        logger.info(f"Product added by seller: {email}, product_id: {product_id}")
        return jsonify({
            'message': 'Product added successfully',
            'product': {
                'id': product_id,
                'title': title,
                'price': price,
                'originalPrice': original_price,
                'condition': condition,
                'status': 'Active',
                'views': 0,
                'inquiries': 0,
                'sold': False
            }
        }), 201
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error adding product: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Unexpected error adding product: {str(e)}")
        return jsonify({'error': 'Unexpected error'}), 500

# Edit Product
@app.route('/api/seller/products/<int:product_id>', methods=['PUT'])
def edit_seller_product(product_id):
    logger.debug(f"Received edit_seller_product request: product_id={product_id}, method=PUT")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for editing product")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        user = users_collection.find_one({'email': email, 'role': 'seller'})
        if not user:
            logger.error(f"Seller not found: {email}")
            return jsonify({'error': 'Seller not found'}), 404

        product = products_collection.find_one({'product_id': product_id, 'seller_email': email})
        if not product:
            logger.error(f"Product not found or not owned by seller: {product_id}, {email}")
            return jsonify({'error': 'Product not found or unauthorized'}), 404

        form_data = request.form
        update_data = {}
        allowed_fields = ['title', 'price', 'original_price', 'condition', 'category', 'description', 'status']
        for field in allowed_fields:
            if field in form_data:
                if field in ['price', 'original_price']:
                    update_data[field] = float(form_data[field])
                else:
                    update_data[field] = form_data[field]

        if 'image' in request.files:
            file = request.files['image']
            filename = secure_filename(file.filename)
            allowed_extensions = {'png', 'jpg', 'jpeg'}
            if '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_extensions:
                upload_result = upload(file, folder='study_baazar/products', resource_type='image')
                update_data['image'] = upload_result.get('secure_url')
                if not update_data['image']:
                    logger.error("Failed to upload new image to Cloudinary")
                    return jsonify({'error': 'Failed to upload image'}), 500

        if not update_data:
            logger.error("No valid fields provided for product update")
            return jsonify({'error': 'No valid fields provided'}), 400

        result = products_collection.update_one(
            {'product_id': product_id, 'seller_email': email},
            {'$set': update_data}
        )
        if result.matched_count == 0:
            logger.error(f"Failed to update product: {product_id}")
            return jsonify({'error': 'Failed to update product'}), 404

        logger.info(f"Product updated by seller: {email}, product_id: {product_id}")
        return jsonify({'message': 'Product updated successfully'}), 200
    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error updating product: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Unexpected error updating product: {str(e)}")
        return jsonify({'error': 'Unexpected error'}), 500

# Delete Product
@app.route('/api/seller/products/<int:product_id>', methods=['DELETE'])
def delete_seller_product(product_id):
    logger.debug(f"Received delete_seller_product request: product_id={product_id}, method=DELETE")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for deleting product")
        return



@app.route('/api/seller/orders', methods=['GET', 'OPTIONS'])
def get_seller_orders():
    logger.debug(f"Received get_seller_orders request: method={request.method}")
    if request.method == 'OPTIONS':
        response = jsonify({'message': 'CORS preflight'})
        response.headers.add('Access-Control-Allow-Origin', '*')
        response.headers.add('Access-Control-Allow-Methods', 'GET')
        response.headers.add('Access-Control-Allow-Headers', 'Authorization, Content-Type')
        return response, 200

    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for fetching seller orders")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        email = payload['email']
        user = users_collection.find_one({'email': email, 'role': 'seller'})
        if not user:
            logger.error(f"Seller not found: {email}")
            return jsonify({'error': 'Seller not found'}), 404

        # Fetch all orders where seller_email matches the user's email
        orders = list(orders_collection.find({'seller_email': email}))
        formatted_orders = [{
            'id': str(order['_id']),
            'item': order.get('item', 'Unknown Item'),
            'amount': float(order.get('amount', 0)),
            'status': order.get('status', 'Pending'),
            'date': order.get('created_at', datetime.now(timezone.utc).isoformat()),
            'buyer': order.get('buyer', 'Unknown Buyer')
        } for order in orders]
        logger.info(f"Fetched {len(formatted_orders)} orders for seller: {email}")
        return jsonify(formatted_orders), 200

    except jwt.ExpiredSignatureError:
        logger.error("Token expired")
        return jsonify({'error': 'Token expired'}), 401
    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        return jsonify({'error': 'An unexpected error occurred'}), 500





@app.route('/api/seller/products', methods=['GET', 'POST', 'OPTIONS'])
def products():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    if request.method == 'GET':
        try:
            products = list(products_collection.find({}, {'_id': 0}))
            logger.debug(f"Retrieved {len(products)} products")
            return jsonify(products), 200
        except PyMongoError as e:
            logger.error(f"Database error retrieving products: {str(e)}")
            return jsonify({'error': 'Database error'}), 500

    if request.method == 'POST':
        logger.debug("Add product request received")
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            logger.error("No token provided for adding product")
            return jsonify({'error': 'No token provided'}), 401

        try:
            token = auth_header.split(' ')[1]
            payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
            email = payload['email'].lower()

            user = users_collection.find_one({'email': email})
            if not user:
                logger.error(f"User not found: {email}")
                return jsonify({'error': 'User not found'}), 404
            if not user.get('is_verified', False):
                logger.error(f"User not verified: {email}")
                return jsonify({'error': 'User not verified'}), 403

            if not request.form or not request.files:
                logger.error("Missing form data or file")
                return jsonify({'error': 'Missing form data or file'}), 400

            required_fields = ['title', 'price', 'originalPrice', 'condition', 'category']
            if not all(field in request.form for field in required_fields):
                logger.error("Missing required fields in product request")
                return jsonify({'error': 'Missing required fields'}), 400

            image_file = request.files.get('image')
            if not image_file:
                logger.error("No image file provided")
                return jsonify({'error': 'No image file provided'}), 400

            try:
                title = request.form['title']
                price = float(request.form['price'])
                original_price = float(request.form['originalPrice'])
                condition = request.form['condition']
                category = request.form['category']
                delivery_campuses = request.form.get('deliveryCampuses', '[]')
                delivery_campuses = json.loads(delivery_campuses) if delivery_campuses else []

                # Input validation
                if price < 0 or original_price < 0:
                    logger.error("Invalid price values")
                    return jsonify({'error': 'Price and original price must be non-negative'}), 400
                if condition not in ['Like New', 'Very Good', 'Good', 'Acceptable']:
                    logger.error(f"Invalid condition: {condition}")
                    return jsonify({'error': 'Invalid condition'}), 400
                if category not in ['textbooks', 'stationery', 'electronics', 'lab-equipment']:
                    logger.error(f"Invalid category: {category}")
                    return jsonify({'error': 'Invalid category'}), 400

                # Upload image to Cloudinary
                upload_result = upload(image_file, resource_type='image')
                image_url = upload_result.get('secure_url')

                # Generate unique product_id
                while True:
                    product_id = random.randint(1, 999999)
                    if not products_collection.find_one({'product_id': product_id}):
                        break

                product_data = {
                    'product_id': product_id,
                    'title': title,
                    'price': price,
                    'original_price': original_price,
                    'condition': condition,
                    'category': category,
                    'image': image_url,
                    'seller': user['name'],
                    'college': user['college'],
                    'seller_email': email,  # ✅ Now added
                    'delivery_campuses': delivery_campuses,
                    'created_at': datetime.utcnow()
                }

                products_collection.insert_one(product_data)
                logger.info(f"Product added by {email}: {title}")

                return jsonify({
                    'message': 'Product added successfully',
                    'product': {
                        'id': product_id,
                        'title': title,
                        'price': price,
                        'originalPrice': original_price,
                        'condition': condition,
                        'category': category,
                        'image': image_url,
                        'seller': user['name'],
                        'college': user['college'],
                        'delivery_campuses': delivery_campuses
                    }
                }), 201

            except (ValueError, TypeError) as e:
                logger.error(f"Invalid input data: {str(e)}")
                return jsonify({'error': 'Invalid input data'}), 400
            except Exception as e:
                logger.error(f"Error uploading image or saving product: {str(e)}")
                return jsonify({'error': 'Failed to add product'}), 500

        except jwt.ExpiredSignatureError:
            logger.error("Token expired")
            return jsonify({'error': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            logger.error("Invalid token")
            return jsonify({'error': 'Invalid token'}), 401
        except PyMongoError as e:
            logger.error(f"Database error adding product: {str(e)}")
            return jsonify({'error': 'Database error'}), 500





@app.route('/api/auth/refresh', methods=['POST', 'OPTIONS'])
def refresh_token():
    if request.method == 'OPTIONS':
        return jsonify({}), 200

    logger.debug("Refresh token request received")
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        logger.error("No token provided for refresh")
        return jsonify({'error': 'No token provided'}), 401

    try:
        token = auth_header.split(' ')[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'], options={'verify_exp': False})
        email = payload['email']
        user = users_collection.find_one({'email': email})
        if not user:
            logger.error(f"User not found: {email}")
            return jsonify({'error': 'User not found'}), 404
        if not user.get('is_verified', False):
            logger.error(f"User not verified: {email}")
            return jsonify({'error': 'User not verified'}), 403

        new_token = jwt.encode({
            'email': email,
            'exp': datetime.utcnow() + timedelta(hours=24)
        }, SECRET_KEY, algorithm='HS256')

        logger.info(f"Token refreshed for user: {email}")
        return jsonify({
            'message': 'Token refreshed successfully',
            'access_token': new_token
        }), 200

    except jwt.InvalidTokenError:
        logger.error("Invalid token")
        return jsonify({'error': 'Invalid token'}), 401
    except PyMongoError as e:
        logger.error(f"Database error refreshing token: {str(e)}")
        return jsonify({'error': 'Database error'}), 500











# Enhanced logging setup
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s %(levelname)s:%(name)s: %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('studybaazar.log')
    ]
)
logger = logging.getLogger('StudyBaazarApp')

@app.route('/api/orderpage', methods=['POST', 'OPTIONS'])
def place_order():
    if request.method == 'OPTIONS':
        logger.debug(f"Received OPTIONS request to /api/orderpage from {request.remote_addr}")
        logger.debug(f"Request headers: {request.headers}")
        response = jsonify({})
        logger.debug(f"Response headers: {response.headers}")
        return response, 200
    try:
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            logger.error("No token provided for place_order")
            return jsonify({'error': 'No token provided'}), 401
        try:
            token = auth_header.split(' ')[1]
            payload = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
            email = payload['email']
            data = request.get_json()
            buyer = data.get('buyer')
            item = data.get('item')
            shipping = data.get('shipping')
            grand_total = data.get('grandTotal')
            if not all([buyer, item, shipping, grand_total]):
                logger.error("Missing required fields in order request")
                return jsonify({'error': 'Missing required fields'}), 400
            seller_email = item.get('sellerEmail')
            if not seller_email:
                logger.error(f"No seller email provided for item: {item.get('title', 'unknown')}")
                return jsonify({'error': f"No seller email for item: {item.get('title', 'unknown')}"}), 400
            # ... rest of the order processing logic ...
            logger.info(f"Order placed successfully for user: {email}")
            return jsonify({'message': 'Order placed successfully'}), 200
        except jwt.ExpiredSignatureError:
            logger.error("Token expired")
            return jsonify({'error': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            logger.error("Invalid token")
            return jsonify({'error': 'Invalid token'}), 401
    except Exception as e:
        logger.error(f"Error processing order: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500

@app.route('/api/orderpage', methods=['GET', 'OPTIONS'])
def get_orderpage():
    logger.debug(f"Received {request.method} request to /api/orderpage from {request.remote_addr}")
    logger.debug(f"Request headers: {dict(request.headers)}")
    if request.method == 'OPTIONS':
        response = jsonify({})
        response.headers.add('Access-Control-Allow-Origin', request.headers.get('Origin', '*'))
        response.headers.add('Access-Control-Allow-Methods', 'POST, GET, OPTIONS')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        response.headers.add('Access-Control-Allow-Credentials', 'true')
        logger.debug("Sent CORS preflight response")
        return response, 200

    try:
        auth_result = authenticate_token()
        if isinstance(auth_result, tuple):
            logger.error(f"Authentication failed: {auth_result[0]['error']}")
            return jsonify({'error': auth_result[0]['error']}), auth_result[1]

        orders = list(orders_collection.find({'buyerEmail': auth_result['email']}))
        for order in orders:
            order['_id'] = str(order['_id'])
        logger.info(f"Retrieved orders for {auth_result['email']}")
        return jsonify(orders), 200
    except PyMongoError as e:
        logger.error(f"Database error during order retrieval: {str(e)}")
        return jsonify({'error': 'Database error'}), 500
    except Exception as e:
        logger.error(f"Unexpected error in get_orderpage: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500








if __name__ == '__main__':
    import os
    port = int(os.environ.get("PORT", 10000))  # ✅ pick PORT from env if available
    app.run(host='0.0.0.0', port=port, debug=False)








