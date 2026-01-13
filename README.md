# Study Baazar Backend

The backend server for Study Baazar, an e-commerce platform designed for students to buy and sell items within their campus.

## Table of Contents
- [Description](#description)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Environment Variables](#environment-variables)
- [Running the Application](#running-the-application)
- [API Documentation](#api-documentation)

## Description

Study Baazar is a platform that connects students from the same or different colleges to facilitate the buying and selling of used textbooks, stationery, lab equipment, and electronics. This backend API handles user authentication, product management, order processing, and communication.

## Features

- **User Authentication**: Sign up, Sign in, OTP verification (using Brevo), Password management (Bcrypt).
- **Product Management**: Sellers can list products with images (Cloudinary), details, and categories.
- **Shopping**: Browsing products, search/filter, Cart management, Wishlist management.
- **Ordering**: Placing orders, viewing order history.
- **Seller Dashboard**: Seller statistics, product management, incoming orders.
- **User Profile**: Profile management, avatar upload.

## Tech Stack

- **Framework**: Flask (Python)
- **Database**: MongoDB (using PyMongo)
- **Authentication**: JWT (JSON Web Tokens)
- **Image Storage**: Cloudinary
- **Email Service**: Brevo (formerly Sendinblue)
- **Hosting**: Render / Vercel (compatible)

## Prerequisites

- Python 3.8+
- MongoDB instance (Atlas or local)
- Cloudinary account
- Brevo account (for email services)

## Installation

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd study_baazar_backend
   ```

2. Create a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Environment Variables

Create a `.env` file in the root directory and add the following variables:

```env
# Application
SECRET_KEY=your_secret_key_here
PORT=10000

# MongoDB
MONGO_URI=mongodb+srv://<username>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority

# Cloudinary (Image Uploads)
CLOUDINARY_CLOUD_NAME=your_cloud_name
CLOUDINARY_API_KEY=your_api_key
CLOUDINARY_API_SECRET=your_api_secret

# Brevo (Email Service)
BREVO_API_KEY=your_brevo_api_key
```

## Running the Application

Start the server:

```bash
python app.py
```

The server will start on `http://0.0.0.0:10000` by default.

## API Documentation

### Authentication
- `POST /api/auth/signup`: Register a new user.
- `POST /api/auth/signin`: Login for users.
- `POST /api/auth/verify-otp`: Verify account with OTP.
- `POST /api/auth/resend-otp`: Resend verification OTP.
- `POST /api/auth/refresh`: Refresh access token.

### Products
- `GET /api/products`: Get all products.
- `GET /api/products/recent`: Get recent products.
- `GET /api/categories`: Get product categories with counts.

### Shopping Cart & Wishlist
- `GET /api/cart`: Get user's cart.
- `POST /api/cart`: Add item to cart.
- `DELETE /api/cart/<product_id>`: Remove item from cart.
- `GET /api/wishlist`: Get user's wishlist.
- `POST /api/wishlist/<product_id>`: Add item to wishlist.
- `DELETE /api/wishlist/<product_id>`: Remove item from wishlist.

### Orders
- `GET /api/orders`: Get user's order history.
- `GET /api/orders/recent`: Get recent orders.
- `POST /api/orderpage`: Place an order.

### User
- `GET /api/user/profile`: Get user profile.
- `PUT /api/user/profile`: Update user profile.
- `POST /api/user/avatar`: Upload user avatar.
- `GET /api/user/stats`: Get user statistics.
- `GET /api/user/activity`: Get user activity.
- `POST /api/user/change-password`: Change password.

### Seller
- `POST /api/seller/auth/signin`: Seller login.
- `POST /api/seller/signup`: Seller registration.
- `POST /api/seller/otp/send`: Send OTP for seller registration.
- `GET /api/seller/stats`: Get seller statistics.
- `GET /api/seller/products`: Get seller's products.
- `POST /api/seller/products`: Add a new product.
- `PUT /api/seller/products/<id>`: Edit a product.
- `DELETE /api/seller/products/<id>`: Delete a product.
- `GET /api/seller/orders`: Get orders for the seller.

### Health Check
- `GET /api/health`: Check server and database status.
