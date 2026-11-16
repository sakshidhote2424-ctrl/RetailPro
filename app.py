from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)
from werkzeug.security import check_password_hash, generate_password_hash
from functools import wraps
from database import get_db_connection
from decimal import Decimal, InvalidOperation
import os

app = Flask(__name__)

print("TEMPLATE FOLDER:", app.template_folder)
print("TEMPLATE FILE EXISTS:", os.path.exists("templates/customer_orders.html"))

app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    "retail-project-secret-key-change-later"
)


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return function(*args, **kwargs)
    return wrapper

@app.route("/customer/register", methods=["GET", "POST"])

def customer_register():

    if request.method == "POST":

        customer_name = request.form.get("customer_name", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()
        address = request.form.get("address", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if password != confirm_password:
            flash("Passwords do not match.")
            return redirect(url_for("customer_register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("customer_register"))

        connection = None
        cursor = None

        try:
            connection = get_db_connection()
            cursor = connection.cursor()

            cursor.execute(
                "SELECT customer_id FROM customers WHERE email = %s",
                (email,)
            )

            if cursor.fetchone():
                flash("This email is already registered.")
                return redirect(url_for("customer_register"))

            cursor.execute(
                """
                INSERT INTO customers
                (customer_name, phone, email, address)
                VALUES (%s, %s, %s, %s)
                """,
                (customer_name, phone, email, address)
            )

            customer_id = cursor.lastrowid

            password_hash = generate_password_hash(password)

            cursor.execute(
                """
                INSERT INTO customer_accounts
                (customer_id, password_hash)
                VALUES (%s, %s)
                """,
                (customer_id, password_hash)
            )

            connection.commit()

            flash("Registration successful! Please log in.")
            return redirect(url_for("customer_login"))

        except Exception as error:
            if connection:
                connection.rollback()

            print("CUSTOMER REGISTRATION ERROR:", error)
            flash("Registration failed. Please try again.")

        finally:
            if cursor:
                cursor.close()
            if connection and connection.is_connected():
                connection.close()

    return render_template("customer_register.html")

@app.route("/customer/login", methods=["GET", "POST"])
def customer_login():

    if request.method == "POST":

        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        connection = None
        cursor = None

        try:
            connection = get_db_connection()
            cursor = connection.cursor(dictionary=True)

            cursor.execute(
                """
                SELECT c.customer_id, c.customer_name, ca.password_hash
                FROM customers c
                JOIN customer_accounts ca
                ON c.customer_id = ca.customer_id
                WHERE c.email = %s
                """,
                (email,)
            )

            customer = cursor.fetchone()

            if customer and check_password_hash(
                customer["password_hash"], password
            ):
                session["customer_id"] = customer["customer_id"]
                session["customer_name"] = customer["customer_name"]

                flash("Login successful!")
                return redirect(url_for("customer_dashboard"))

            flash("Invalid email or password.")

        except Exception as error:
            print("CUSTOMER LOGIN ERROR:", error)
            flash("Login failed. Please try again.")

        finally:
            if cursor:
                cursor.close()
            if connection and connection.is_connected():
                connection.close()

    return render_template("customer_login.html")

@app.route("/customer/dashboard")
def customer_dashboard():

    if "customer_id" not in session:
        flash("Please log in to continue.")
        return redirect(url_for("customer_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT product_id, product_name, price,
                   stock_quantity, description
            FROM products
            WHERE stock_quantity > 0
            ORDER BY product_name
        """)

        products = cursor.fetchall()

        return render_template(
            "customer_dashboard.html",
            products=products,
            customer_name=session.get("customer_name")
        )

    except Exception as error:
        print("CUSTOMER DASHBOARD ERROR:", error)
        flash("Unable to load products. Please try again.")
        return redirect(url_for("customer_login"))

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/customer/add-to-cart/<int:product_id>", methods=["POST"])
def customer_add_to_cart(product_id):

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    connection = None
    cursor = None

    try:
        quantity = int(request.form.get("quantity", 1))

        if quantity < 1:
            flash("Please enter a valid quantity.")
            return redirect(url_for("customer_dashboard"))

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            "SELECT stock_quantity FROM products WHERE product_id = %s",
            (product_id,)
        )

        product = cursor.fetchone()

        if not product or product["stock_quantity"] < quantity:
            flash("Product unavailable or insufficient stock.")
            return redirect(url_for("customer_dashboard"))

        cart = session.get("customer_cart", {})
        key = str(product_id)

        new_quantity = cart.get(key, 0) + quantity

        if new_quantity > product["stock_quantity"]:
            flash("Requested quantity exceeds available stock.")
        else:
            cart[key] = new_quantity
            session["customer_cart"] = cart
            flash("Product added to cart successfully!")

    except (ValueError, TypeError):
        flash("Please enter a valid quantity.")

    except Exception as error:
        print("ADD TO CART ERROR:", error)
        flash("Unable to add product to cart.")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("customer_dashboard"))

@app.route("/customer/cart")
def customer_cart():

    if "customer_id" not in session:
        flash("Please log in to continue.")
        return redirect(url_for("customer_login"))

    cart = session.get("customer_cart", {})
    cart_items = []
    total = Decimal("0.00")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        for product_id, quantity in cart.items():

            cursor.execute(
                """
                SELECT product_id, product_name, price,
                       stock_quantity
                FROM products
                WHERE product_id = %s
                """,
                (int(product_id),)
            )

            product = cursor.fetchone()

            if product:
                price = Decimal(str(product["price"]))
                subtotal = price * quantity

                cart_items.append({
                    "product_name": product["product_name"],
                    "price": price,
                    "quantity": quantity,
                    "subtotal": subtotal
                })

                total += subtotal

        return render_template(
            "customer_cart.html",
            cart_items=cart_items,
            total=total
        )

    except Exception as error:
        print("CUSTOMER CART ERROR:", error)
        flash("Unable to load your shopping cart.")
        return redirect(url_for("customer_dashboard"))

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/customer/place-order", methods=["POST"])
def customer_place_order():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    cart = session.get("customer_cart", {})

    if not cart:
        flash("Your shopping cart is empty.")
        return redirect(url_for("customer_cart"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        total = Decimal("0.00")
        order_items = []

        for product_id, quantity in cart.items():

            quantity = int(quantity)

            if quantity < 1:
                raise ValueError("Invalid product quantity.")

            cursor.execute(
                """
                SELECT product_id, product_name, price,
                       stock_quantity
                FROM products
                WHERE product_id = %s
                FOR UPDATE
                """,
                (int(product_id),)
            )

            product = cursor.fetchone()

            if not product:
                raise ValueError("A product is no longer available.")

            if product["stock_quantity"] < quantity:
                raise ValueError(
                    f"Insufficient stock for {product['product_name']}."
                )

            price = Decimal(str(product["price"]))
            subtotal = price * quantity
            total += subtotal

            order_items.append({
                "product_id": product["product_id"],
                "product_name": product["product_name"],
                "quantity": quantity,
                "price": price,
                "subtotal": subtotal
            })

        cursor.execute(
            """
            INSERT INTO customer_orders
            (customer_id, total_amount, order_status)
            VALUES (%s, %s, %s)
            """,
            (session["customer_id"], total, "Pending")
        )

        order_id = cursor.lastrowid

        for item in order_items:

            cursor.execute(
                """
                INSERT INTO customer_order_items
                (order_id, product_id, product_name,
                 quantity, unit_price, subtotal)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    order_id,
                    item["product_id"],
                    item["product_name"],
                    item["quantity"],
                    item["price"],
                    item["subtotal"]
                )
            )

            cursor.execute(
                """
                UPDATE products
                SET stock_quantity = stock_quantity - %s
                WHERE product_id = %s
                """,
                (item["quantity"], item["product_id"])
            )

        connection.commit()

        session.pop("customer_cart", None)

        flash(f"Order placed successfully! Order ID: {order_id}")
        return redirect(url_for("customer_dashboard"))

    except Exception as error:
        if connection:
            connection.rollback()

        print("CUSTOMER ORDER ERROR:", error)
        flash(str(error) if isinstance(error, ValueError)
              else "Unable to place your order. Please try again.")

        return redirect(url_for("customer_cart"))

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/customer/orders")
def customer_orders():

    if "customer_id" not in session:
        flash("Please log in to continue.")
        return redirect(url_for("customer_login"))

    connection = None
    cursor = None
    orders = []

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT order_id, total_amount,
                   order_status, order_date
            FROM customer_orders
            WHERE customer_id = %s
            ORDER BY order_date DESC
            """,
            (session["customer_id"],)
        )

        orders = cursor.fetchall()
        for order in orders:
            cursor.execute(
                """
                SELECT product_name, quantity, unit_price, subtotal
                FROM customer_order_items
                WHERE order_id = %s
                """,
                (order["order_id"],)
            )

            order["items"] = cursor.fetchall()
        print("LOGGED IN CUSTOMER ID:", session["customer_id"])
        print("FETCHED ORDERS:", orders)

        for order in orders:

            cursor.execute(
                """
                SELECT product_name, quantity, subtotal
                FROM customer_order_items
                WHERE order_id = %s
                """,
                (order["order_id"],)
            )

            order["items"] = cursor.fetchall()

        return render_template(
            "customer_orders.html",
            orders=orders
        )

    except Exception as error:
          print("CUSTOMER ORDERS ERROR:", error)
          flash(f"Order Error: {error}")
          return redirect(url_for("customer_dashboard"))

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/customer/cancel-order/<int:order_id>", methods=["POST"])
def customer_cancel_order(order_id):

    if "customer_id" not in session:
        flash("Please log in to continue.")
        return redirect(url_for("customer_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT order_status
            FROM customer_orders
            WHERE order_id = %s AND customer_id = %s
            FOR UPDATE
        """, (order_id, session["customer_id"]))

        order = cursor.fetchone()

        if not order:
            connection.rollback()
            flash("Order not found.")
            return redirect(url_for("customer_orders"))

        if order["order_status"] != "Pending":
            connection.rollback()
            flash("Only pending orders can be cancelled.")
            return redirect(url_for("customer_orders"))

        cursor.execute("""
            SELECT product_id, quantity
            FROM customer_order_items
            WHERE order_id = %s
        """, (order_id,))

        items = cursor.fetchall()

        for item in items:
            cursor.execute("""
                UPDATE products
                SET stock_quantity = stock_quantity + %s
                WHERE product_id = %s
            """, (item["quantity"], item["product_id"]))

        cursor.execute("""
            UPDATE customer_orders
            SET order_status = 'Cancelled'
            WHERE order_id = %s
        """, (order_id,))

        connection.commit()

        flash("Your order has been cancelled successfully!")

    except Exception as error:
        if connection:
            connection.rollback()

        print("CUSTOMER ORDER CANCELLATION ERROR:", error)
        flash("Unable to cancel your order. Please try again.")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("customer_orders"))

@app.route("/customer/logout")
def customer_logout():

    session.pop("customer_id", None)
    session.pop("customer_name", None)

    flash("You have been logged out successfully.")
    return redirect(url_for("customer_login"))            

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        connection = None
        cursor = None

        try:
            connection = get_db_connection()
            cursor = connection.cursor(dictionary=True)

            cursor.execute(
                "SELECT * FROM users WHERE username = %s",
                (username,)
            )

            user = cursor.fetchone()

            if user and check_password_hash(
                user["password_hash"], password
            ):
                session["user_id"] = user["user_id"]
                session["username"] = user["username"]
                session["full_name"] = user["full_name"]

                return redirect(url_for("dashboard"))

            flash("Invalid username or password.")

        except Exception as error:
            print("LOGIN ERROR:", error)
            flash("Unable to log in. Please check the database.")

        finally:
            if cursor:
                cursor.close()
            if connection and connection.is_connected():
                connection.close()

    return render_template("login.html")


@app.route("/")
def welcome():
    return render_template("welcome.html")

@app.route("/admin/dashboard")
@login_required
def dashboard():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("SELECT COUNT(*) AS total FROM products")
        products = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM customers")
        customers = cursor.fetchone()["total"]

        cursor.execute("SELECT COUNT(*) AS total FROM sales")
        sales = cursor.fetchone()["total"]

        cursor.execute("""SELECT DATE_FORMAT(MIN(sale_date), '%b %Y') AS month_label, SUM(grand_total) AS total
        FROM sales
        WHERE sale_date >= DATE_SUB(CURDATE(), INTERVAL 5 MONTH)
        GROUP BY YEAR(sale_date), MONTH(sale_date)
        ORDER BY YEAR(sale_date), MONTH(sale_date)
        """)

        monthly_sales = cursor.fetchall()

        monthly_labels = [row["month_label"] for row in monthly_sales]

        monthly_totals = [float(row["total"]) for row in monthly_sales]
        # Category-wise Sales Data
        cursor.execute("""
           SELECT
             COALESCE(c.category_name, 'Uncategorized') AS category_name,
             SUM(si.total_price) AS total
           FROM sale_items si
           JOIN products p
              ON si.product_id = p.product_id
           LEFT JOIN categories c
        ON p.category_id = c.category_id
           GROUP BY c.category_id, c.category_name
           ORDER BY total DESC
        """)

        category_sales = cursor.fetchall()

        category_labels = [row["category_name"] for row in category_sales]

        category_totals = [float(row["total"]) for row in category_sales]
        # Best-Selling Products Data

        cursor.execute("""
          SELECT
           p.product_name,
            SUM(si.quantity) AS total_quantity
            FROM sale_items si
           JOIN products p
           ON si.product_id = p.product_id
    GROUP BY p.product_id, p.product_name
    ORDER BY total_quantity DESC
    LIMIT 5
""")

        best_sellers = cursor.fetchall()

        best_seller_labels = [
    row["product_name"] for row in best_sellers
]

        best_seller_totals = [
    int(row["total_quantity"]) for row in best_sellers
]
        # Stock Analysis Data

        cursor.execute("""
    SELECT
        CASE
            WHEN stock_quantity = 0 THEN 'Out of Stock'
            WHEN stock_quantity <= 10 THEN 'Low Stock'
            ELSE 'Available Stock'
        END AS stock_status,
        COUNT(*) AS total_products
    FROM products
    GROUP BY stock_status
""")

        stock_analysis = cursor.fetchall()

        stock_labels = [
    row["stock_status"] for row in stock_analysis
]

        stock_totals = [
    int(row["total_products"]) for row in stock_analysis
]
        return render_template(
            "dashboard.html",
            products=products,
            customers=customers,
            sales=sales,
            monthly_labels=monthly_labels,
            monthly_totals=monthly_totals,
            category_labels=category_labels,
            category_totals=category_totals,
            best_seller_labels=best_seller_labels,
            best_seller_totals=best_seller_totals,
            stock_labels=stock_labels,
            stock_totals=stock_totals

        )

    except Exception as error:
        print("DASHBOARD ERROR:", error)
        return f"Dashboard error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/admin/customer-orders")
@login_required
def admin_customer_orders():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                co.order_id,
                c.customer_name,
                co.order_date,
                co.total_amount,
                co.order_status
            FROM customer_orders co
            JOIN customers c
                ON co.customer_id = c.customer_id
            ORDER BY co.order_date DESC
        """)

        orders = cursor.fetchall()

        for order in orders:
            cursor.execute(
                """
                SELECT product_name, quantity, unit_price, subtotal
                FROM customer_order_items
                WHERE order_id = %s
                """,
                (order["order_id"],)
            )

            order["items"] = cursor.fetchall()

        return render_template(
            "admin_customer_orders.html",
            orders=orders
        )

    except Exception as error:
        print("ADMIN CUSTOMER ORDERS ERROR:", error)
        return f"Customer orders error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/admin/customer-order/<int:order_id>")
@login_required
def admin_order_details(order_id):

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                co.order_id,
                co.order_date,
                co.total_amount,
                co.order_status,
                c.customer_name,
                c.phone,
                c.email,
                c.address
            FROM customer_orders co
            JOIN customers c
                ON co.customer_id = c.customer_id
            WHERE co.order_id = %s
        """, (order_id,))

        order = cursor.fetchone()

        if not order:
            return "Order not found.", 404

        cursor.execute("""
            SELECT product_name, quantity,
                   unit_price, subtotal
            FROM customer_order_items
            WHERE order_id = %s
        """, (order_id,))

        items = cursor.fetchall()

        return render_template(
            "admin_order_details.html",
            order=order,
            items=items
        )

    except Exception as error:
        print("ADMIN ORDER DETAILS ERROR:", error)
        return f"Order details error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/admin/update-order-status", methods=["POST"])
@login_required
def update_order_status():

    order_id = request.form.get("order_id")
    new_status = request.form.get("order_status")

    allowed_statuses = [
        "Pending",
        "Processing",
        "Shipped",
        "Delivered",
        "Cancelled"
    ]

    if new_status not in allowed_statuses:
        flash("Invalid order status.")
        return redirect(url_for("admin_customer_orders"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            UPDATE customer_orders
            SET order_status = %s
            WHERE order_id = %s
            """,
            (new_status, order_id)
        )

        connection.commit()

        flash("Order status updated successfully!")

    except Exception as error:
        if connection:
            connection.rollback()

        print("ORDER STATUS UPDATE ERROR:", error)
        flash("Unable to update order status.")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("admin_customer_orders"))

@app.route("/categories", methods=["GET", "POST"])
@login_required
def categories():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":

            category_name = request.form.get(
                "category_name", ""
            ).strip()

            description = request.form.get(
                "description", ""
            ).strip()

            if not category_name:
                flash("Category name is required.")
            else:
                cursor.execute(
                    """
                    INSERT INTO categories
                    (category_name, description)
                    VALUES (%s, %s)
                    """,
                    (category_name, description)
                )

                connection.commit()
                flash("Category added successfully!")

                return redirect(url_for("categories"))

        cursor.execute(
            "SELECT * FROM categories ORDER BY category_id DESC"
        )

        all_categories = cursor.fetchall()

        return render_template(
            "categories.html",
            categories=all_categories
        )

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("CATEGORY ERROR:", error)
        return f"Category page error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/edit-category/<int:category_id>", methods=["GET", "POST"])
@login_required
def edit_category(category_id):
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":
            category_name = request.form.get("category_name", "").strip()
            description = request.form.get("description", "").strip()

            if not category_name:
                flash("Category name is required.")
            else:
                cursor.execute(
                    """
                    UPDATE categories
                    SET category_name=%s, description=%s
                    WHERE category_id=%s
                    """,
                    (category_name, description, category_id)
                )
                connection.commit()
                flash("Category updated successfully!")
                return redirect(url_for("categories"))

        cursor.execute(
            "SELECT * FROM categories WHERE category_id=%s",
            (category_id,)
        )
        category = cursor.fetchone()

        if not category:
            return "Category not found.", 404

        return render_template("edit_category.html", category=category)

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()
        print("EDIT CATEGORY ERROR:", error)
        return f"Edit category error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/delete-category/<int:category_id>", methods=["POST"])
@login_required
def delete_category(category_id):
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        # Check whether products use this category
        cursor.execute(
            "SELECT COUNT(*) FROM products WHERE category_id=%s",
            (category_id,)
        )

        product_count = cursor.fetchone()[0]

        if product_count > 0:
            flash("This category has products. Delete or reassign those products first.")
            return redirect(url_for("categories"))

        cursor.execute(
            "DELETE FROM categories WHERE category_id=%s",
            (category_id,)
        )

        connection.commit()
        flash("Category deleted successfully!")
        return redirect(url_for("categories"))

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("DELETE CATEGORY ERROR:", error)
        return f"Delete category error: {error}", 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()
            
@app.route("/products", methods=["GET", "POST"])
@login_required
def products():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":

            product_name = request.form.get(
                "product_name", ""
            ).strip()

            category_id = request.form.get("category_id", "")
            price = request.form.get("price", "")
            stock_quantity = request.form.get("stock_quantity", "0")
            description = request.form.get("description", "").strip()

            if not product_name or not category_id or not price:
                flash("Please fill in all required fields.")
            else:
                try:
                    price = float(price)
                    stock_quantity = int(stock_quantity)
                    category_id = int(category_id)

                    if price < 0 or stock_quantity < 0:
                        flash("Price and stock cannot be negative.")
                    else:
                        cursor.execute(
                            """
                            INSERT INTO products
                            (product_name, category_id, price,
                             stock_quantity, description)
                            VALUES (%s, %s, %s, %s, %s)
                            """,
                            (
                                product_name,
                                category_id,
                                price,
                                stock_quantity,
                                description
                            )
                        )

                        connection.commit()
                        flash("Product added successfully!")
                        return redirect(url_for("products"))

                except ValueError:
                    flash("Enter a valid price and stock quantity.")

        cursor.execute(
            "SELECT * FROM categories ORDER BY category_name"
        )
        all_categories = cursor.fetchall()

        cursor.execute(
            """
            SELECT products.*, categories.category_name
            FROM products
            LEFT JOIN categories
            ON products.category_id = categories.category_id
            ORDER BY products.product_id DESC
            """
        )
        all_products = cursor.fetchall()

        return render_template(
            "products.html",
            categories=all_categories,
            products=all_products
        )

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("PRODUCT ERROR:", error)
        return f"Product page error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()
@app.route("/customers", methods=["GET", "POST"])
@login_required
def customers():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":

            customer_name = request.form.get(
                "customer_name", ""
            ).strip()

            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip()
            address = request.form.get("address", "").strip()

            if not customer_name:
                flash("Customer name is required.")

            else:
                cursor.execute(
                    """
                    INSERT INTO customers
                    (customer_name, phone, email, address)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (customer_name, phone, email, address)
                )

                connection.commit()
                flash("Customer added successfully!")

                return redirect(url_for("customers"))

        cursor.execute(
            "SELECT * FROM customers ORDER BY customer_id DESC"
        )

        all_customers = cursor.fetchall()

        return render_template(
            "customers.html",
            customers=all_customers
        )

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("CUSTOMER ERROR:", error)
        return f"Customer page error: {error}", 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

@app.route("/sales", methods=["GET", "POST"])
@login_required
def sales():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":

            customer_id = request.form.get("customer_id", "").strip()
            product_ids = request.form.getlist("product_id")
            quantities = request.form.getlist("quantity")

            if not product_ids or len(product_ids) != len(quantities):
                flash("Please add at least one product.")
                connection.rollback()
                return redirect(url_for("sales"))

            try:
                customer_id = int(customer_id) if customer_id else None

                # Combine repeated products into one quantity.
                cart = {}

                for product_id, quantity in zip(product_ids, quantities):
                    product_id = int(product_id)
                    quantity = int(quantity)

                    if quantity <= 0:
                        raise ValueError("Quantity must be greater than zero.")

                    cart[product_id] = cart.get(product_id, 0) + quantity

            except ValueError:
                flash("Please enter valid product quantities.")
                connection.rollback()
                return redirect(url_for("sales"))

            if customer_id is not None:
                cursor.execute(
                    "SELECT customer_id FROM customers WHERE customer_id = %s",
                    (customer_id,)
                )
                if not cursor.fetchone():
                    flash("Selected customer was not found.")
                    connection.rollback()
                    return redirect(url_for("sales"))

            subtotal = Decimal("0.00")
            sale_products = []

            # Lock product rows while checking stock.
            for product_id, quantity in cart.items():

                cursor.execute(
                    """
                    SELECT product_id, product_name, price, stock_quantity
                    FROM products
                    WHERE product_id = %s
                    FOR UPDATE
                    """,
                    (product_id,)
                )

                product = cursor.fetchone()

                if not product:
                    raise ValueError("A selected product was not found.")

                if product["stock_quantity"] < quantity:
                    raise ValueError(
                        f"Not enough stock for {product['product_name']}. "
                        f"Available: {product['stock_quantity']}."
                    )

                unit_price = Decimal(str(product["price"]))
                total_price = unit_price * quantity
                subtotal += total_price

                sale_products.append({
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "total_price": total_price
                })

            tax = Decimal("0.00")
            discount = Decimal("0.00")
            grand_total = subtotal + tax - discount

            cursor.execute(
                """
                INSERT INTO sales
                (customer_id, user_id, subtotal, tax, discount, grand_total)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    customer_id,
                    session["user_id"],
                    subtotal,
                    tax,
                    discount,
                    grand_total
                )
            )

            sale_id = cursor.lastrowid

            for item in sale_products:

                cursor.execute(
                    """
                    INSERT INTO sale_items
                    (sale_id, product_id, quantity, unit_price, total_price)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        sale_id,
                        item["product_id"],
                        item["quantity"],
                        item["unit_price"],
                        item["total_price"]
                    )
                )

                cursor.execute(
                    """
                    UPDATE products
                    SET stock_quantity = stock_quantity - %s
                    WHERE product_id = %s
                    """,
                    (item["quantity"], item["product_id"])
                )

            connection.commit()
            flash(f"Bill #{sale_id} created successfully!")
            return redirect(url_for("sales"))

        cursor.execute(
            "SELECT customer_id, customer_name FROM customers ORDER BY customer_name"
        )
        all_customers = cursor.fetchall()

        cursor.execute(
            """
            SELECT product_id, product_name, price, stock_quantity
            FROM products
            WHERE stock_quantity > 0
            ORDER BY product_name
            """
        )
        all_products = cursor.fetchall()

        cursor.execute(
            """
            SELECT sales.sale_id, sales.sale_date,
                   sales.grand_total, customers.customer_name
            FROM sales
            LEFT JOIN customers
            ON sales.customer_id = customers.customer_id
            ORDER BY sales.sale_id DESC
            """
        )
        all_sales = cursor.fetchall()

        return render_template(
            "sales.html",
            customers=all_customers,
            products=all_products,
            sales=all_sales
        )

    except (ValueError, InvalidOperation) as error:
        if connection and connection.is_connected():
            connection.rollback()

        flash(str(error))
        return redirect(url_for("sales"))

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("SALES ERROR:", error)
        return f"Sales page error: {error}", 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()
@app.route("/invoice/<int:sale_id>")
@login_required
def invoice(sale_id):
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT sales.*,
                   customers.customer_name
            FROM sales
            LEFT JOIN customers
            ON sales.customer_id = customers.customer_id
            WHERE sales.sale_id = %s
            """,
            (sale_id,)
        )

        sale = cursor.fetchone()

        if not sale:
            return "Invoice not found.", 404

        cursor.execute(
            """
            SELECT sale_items.*,
                   products.product_name
            FROM sale_items
            JOIN products
            ON sale_items.product_id = products.product_id
            WHERE sale_items.sale_id = %s
            """,
            (sale_id,)
        )

        items = cursor.fetchall()

        return render_template(
            "invoice.html",
            sale=sale,
            items=items
        )

    except Exception as error:
        print("INVOICE ERROR:", error)
        return f"Invoice error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()
            
@app.route("/reports")
@login_required
def reports():

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Total revenue
        cursor.execute(
            "SELECT COALESCE(SUM(grand_total), 0) AS total_revenue FROM sales"
        )
        total_revenue = cursor.fetchone()["total_revenue"]

        # Total bills
        cursor.execute(
            "SELECT COUNT(*) AS total_bills FROM sales"
        )
        total_bills = cursor.fetchone()["total_bills"]

        # Total products
        cursor.execute(
            "SELECT COUNT(*) AS total_products FROM products"
        )
        total_products = cursor.fetchone()["total_products"]

        # Total customers
        cursor.execute(
            "SELECT COUNT(*) AS total_customers FROM customers"
        )
        total_customers = cursor.fetchone()["total_customers"]

        # Best-selling products
        cursor.execute(
            """
            SELECT products.product_name,
                   SUM(sale_items.quantity) AS quantity_sold,
                   SUM(sale_items.total_price) AS revenue
            FROM sale_items
            JOIN products
                ON sale_items.product_id = products.product_id
            GROUP BY products.product_id, products.product_name
            ORDER BY quantity_sold DESC
            LIMIT 5
            """
        )
        best_selling = cursor.fetchall()

        # Products with low stock (10 or fewer)
        cursor.execute(
            """
            SELECT product_name, stock_quantity
            FROM products
            WHERE stock_quantity <= 10
            ORDER BY stock_quantity ASC
            """
        )
        low_stock = cursor.fetchall()

        # Recent bills
        cursor.execute(
            """
            SELECT sales.sale_id, sales.sale_date,
                   sales.grand_total, customers.customer_name
            FROM sales
            LEFT JOIN customers
                ON sales.customer_id = customers.customer_id
            ORDER BY sales.sale_id DESC
            LIMIT 10
            """
        )
        recent_sales = cursor.fetchall()

        return render_template(
            "reports.html",
            total_revenue=total_revenue,
            total_bills=total_bills,
            total_products=total_products,
            total_customers=total_customers,
            best_selling=best_selling,
            low_stock=low_stock,
            recent_sales=recent_sales
        )

    except Exception as error:
        print("REPORTS ERROR:", error)
        return f"Reports page error: {error}", 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()
@app.route("/edit-product/<int:product_id>", methods=["GET", "POST"])
@login_required
def edit_product(product_id):

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":

            product_name = request.form.get("product_name", "").strip()
            category_id = request.form.get("category_id", "")
            price = request.form.get("price", "")
            stock_quantity = request.form.get("stock_quantity", "")
            description = request.form.get("description", "").strip()

            try:
                category_id = int(category_id)
                price = float(price)
                stock_quantity = int(stock_quantity)

                if not product_name or price < 0 or stock_quantity < 0:
                    raise ValueError("Enter valid product details.")

                cursor.execute(
                    """
                    UPDATE products
                    SET product_name = %s,
                        category_id = %s,
                        price = %s,
                        stock_quantity = %s,
                        description = %s
                    WHERE product_id = %s
                    """,
                    (
                        product_name,
                        category_id,
                        price,
                        stock_quantity,
                        description,
                        product_id
                    )
                )

                connection.commit()
                flash("Product updated successfully!")
                return redirect(url_for("products"))

            except ValueError:
                flash("Please enter valid product details.")

        cursor.execute(
            "SELECT * FROM products WHERE product_id = %s",
            (product_id,)
        )
        product = cursor.fetchone()

        if not product:
            return "Product not found.", 404

        cursor.execute(
            "SELECT * FROM categories ORDER BY category_name"
        )
        categories = cursor.fetchall()

        return render_template(
            "edit_product.html",
            product=product,
            categories=categories
        )

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("EDIT PRODUCT ERROR:", error)
        return f"Edit product error: {error}", 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

@app.route("/delete-product/<int:product_id>", methods=["POST"])
@login_required
def delete_product(product_id):

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            "SELECT COUNT(*) FROM sale_items WHERE product_id = %s",
            (product_id,)
        )

        if cursor.fetchone()[0] > 0:
            flash("This product is used in previous sales and cannot be deleted.")
            return redirect(url_for("products"))

        cursor.execute(
            "DELETE FROM products WHERE product_id = %s",
            (product_id,)
        )

        if cursor.rowcount == 0:
            flash("Product not found.")
        else:
            connection.commit()
            flash("Product deleted successfully!")

        return redirect(url_for("products"))

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("DELETE PRODUCT ERROR:", error)
        return f"Delete product error: {error}", 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

@app.route("/edit-customer/<int:customer_id>", methods=["GET", "POST"])
@login_required
def edit_customer(customer_id):

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":

            name = request.form.get("customer_name", "").strip()
            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip()
            address = request.form.get("address", "").strip()

            if not name:
                flash("Customer name is required.")
            else:
                cursor.execute(
                    """
                    UPDATE customers
                    SET customer_name=%s, phone=%s,
                        email=%s, address=%s
                    WHERE customer_id=%s
                    """,
                    (name, phone, email, address, customer_id)
                )

                connection.commit()
                flash("Customer updated successfully!")
                return redirect(url_for("customers"))

        cursor.execute(
            "SELECT * FROM customers WHERE customer_id=%s",
            (customer_id,)
        )
        customer = cursor.fetchone()

        if not customer:
            return "Customer not found.", 404

        return render_template(
            "edit_customer.html",
            customer=customer
        )

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("EDIT CUSTOMER ERROR:", error)
        return f"Edit customer error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/delete-customer/<int:customer_id>", methods=["POST"])
@login_required
def delete_customer(customer_id):

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            "SELECT COUNT(*) FROM sales WHERE customer_id=%s",
            (customer_id,)
        )

        if cursor.fetchone()[0] > 0:
            flash("This customer has previous sales and cannot be deleted.")
            return redirect(url_for("customers"))

        cursor.execute(
            "DELETE FROM customers WHERE customer_id=%s",
            (customer_id,)
        )

        connection.commit()
        flash("Customer deleted successfully!")

        return redirect(url_for("customers"))

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        print("DELETE CUSTOMER ERROR:", error)
        return f"Delete customer error: {error}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
