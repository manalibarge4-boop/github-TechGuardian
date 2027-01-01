
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory
import os
from dotenv import load_dotenv
from pymongo import MongoClient 
from bson.objectid import ObjectId

from werkzeug.security import generate_password_hash, check_password_hash #generate_password_hash() – converts a password into a secure hash before storing it in MongoDB.
                                                                          #check_password_hash() – verifies a password during login without storing the original password.
from werkzeug.utils import secure_filename
from uuid import uuid4
from datetime import datetime
from flask_mail import Mail, Message
from apscheduler.schedulers.background import BackgroundScheduler
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadTimeSignature

# Load environment variables
load_dotenv()

# Create Flask application
app = Flask(__name__)
# Document Upload Configuration
app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "uploads", "documents"
)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB

# Create upload folder if it does not exist
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
app.secret_key = os.getenv("SECRET_KEY", "warrantywise-development-key") #Flask uses a secret key to securely sign session data and flash messages.

# Gmail SMTP Configuration
app.config["MAIL_SERVER"] = "smtp.gmail.com"
app.config["MAIL_PORT"] = 587
app.config["MAIL_USE_TLS"] = True
app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")
app.config["MAIL_DEFAULT_SENDER"] = os.getenv("MAIL_USERNAME")

mail = Mail(app)

# Reusable Email Sending Function
def send_email(subject, recipient, body):

    message = Message(
        subject=subject,
        recipients=[recipient]
    )

    message.body = body

    try:
        mail.send(message)
        return True

    except Exception:
        app.logger.exception("Email could not be sent.")
        return False
# Password Reset Token Generator
serializer = URLSafeTimedSerializer(app.secret_key)

# MongoDB connection
MONGO_URI = os.getenv("MONGO_URI")

client = MongoClient(MONGO_URI)
db = client["warrantywise"]
users_collection = db["users"] #users_collection is the Python variable we'll use to insert and retrieve user records.
equipment_collection = db["equipment"] #Stores equipment records added by users.
warranties_collection = db["warranties"]  # Stores warranty records.
service_history_collection = db["service_history"]
notifications_collection = db["notifications"]
documents_collection = db["documents"]
reminders_collection = db["reminders"]

# Automatic Warranty Expiry Email Checker
def check_warranty_email_notifications():

    today = datetime.now().date()

    warranty_list = warranties_collection.find()

    for warranty in warranty_list:

        expiry_date = warranty["expiry_date"].date()
        days_remaining = (expiry_date - today).days

        # Identify the appropriate reminder period
        if 8 <= days_remaining <= 30:
            notification_key = "30_days"
        elif 2 <= days_remaining <= 7:
            notification_key = "7_days"
        elif 0 <= days_remaining <= 1:
            notification_key = "1_day"
        else:
            continue

        # Check whether this email was already sent
        email_status = warranty.get("email_notifications", {})

        if email_status.get(notification_key, False):
            continue

        # Find the warranty owner's email address
        if not ObjectId.is_valid(warranty["user_id"]):
            continue

        user = users_collection.find_one({
            "_id": ObjectId(warranty["user_id"])
        })

        if not user or not user.get("email"):
            continue

        equipment_name = warranty.get(
            "equipment_name", "Your Equipment"
        )

        subject = f"Warranty Expiring in {days_remaining} Days!"

        body = f"""
Hello {user.get("full_name", "User")},

This is a reminder from WarrantyWise.

Your warranty for {equipment_name} is expiring in
{days_remaining} days.

Expiry Date: {expiry_date.strftime("%d %B %Y")}
Warranty Provider: {warranty.get("provider", "Not specified")}

Please take the necessary action before your warranty expires.

Stay Protected. Stay Organized.

Regards,
WarrantyWise Team
"""

        # Send email and update status only after success
        email_sent = send_email(
            subject,
            user["email"],
            body
        )

        if email_sent:

            warranties_collection.update_one(
                {"_id": warranty["_id"]},
                {
                    "$set": {
                        f"email_notifications.{notification_key}": True
                    }
                }
            )

            app.logger.info(
                f"{notification_key} warranty email sent to {user['email']}"
            )



# Shared data for Sidebar and Top Bar
@app.context_processor
def inject_shared_layout_data():

    if "user_id" not in session:
        return {}

    # Fetch logged-in user's details
    user = users_collection.find_one({
        "_id": ObjectId(session["user_id"])
    })

    if not user:
        return {}

    # Get user's name and initials
    user_name = user.get("full_name", "Account Holder")

    user_initials = "".join(
        word[0].upper()
        for word in user_name.split()[:2]
    )

    # Fetch saved notifications
    notification_list = []

    saved_notifications = notifications_collection.find({
        "user_id": session["user_id"],
        "deleted": {"$ne": True}
    }).sort("created_at", -1)

    for notification in saved_notifications:

        notification_list.append({
            "id": str(notification["_id"]),
            "type": notification["type"],
            "equipment_name": notification["equipment_name"],
            "days_remaining": notification["days_remaining"],
            "read": notification.get("read", False),
            "url": url_for(
                "edit_warranty",
                warranty_id=notification["warranty_id"]
            ),
            "mark_read_url": url_for(
                "mark_notification_read",
                notification_id=str(notification["_id"])
            ),
            "delete_url": url_for(
                "delete_notification",
                notification_id=str(notification["_id"])
            ),
        })

    # Fetch equipment and warranties for global search
    search_equipment = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    search_warranties = list(warranties_collection.find({
        "user_id": session["user_id"]
    }))

    return {
        "user_name": user_name,
        "user_initials": user_initials,
        "notification_list": notification_list,
        "search_equipment": search_equipment,
        "search_warranties": search_warranties
    }



@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "POST":

        email = request.form.get("email")
        password = request.form.get("password")
        user = users_collection.find_one({"email": email}) #searches the MongoDB users collection for a user with the entered email and stores the matching record in user (or None if not found).
        if not user:
            flash("Email is not registered!")
            return redirect(url_for("home"))
        if not check_password_hash(user["password"], password):
            flash("Incorrect password!")
            return redirect(url_for("home"))
        session["user_id"] = str(user["_id"]) #It stores the logged-in user's MongoDB ID in the Flask session, allowing WarrantyWise to identify the user on future requests.
        return redirect(url_for("dashboard"))
    return render_template("login.html")

# Forgot Password Page
@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():

    if request.method == "POST":

        email = request.form.get("email", "").strip()

        user = users_collection.find_one({"email": email})

        if user:
            token = serializer.dumps(email, salt="password-reset")
            users_collection.update_one(
                {"email": email},
                {"$set": {"reset_token": token}}
            )
            reset_url = url_for(
                "reset_password",
                token=token,
                _external=True
            )

            message = Message(
                subject="Reset Your WarrantyWise Password",
                recipients=[email]
            )

            message.body = f"""
Hello,

We received a request to reset your WarrantyWise password.

Click the link below to reset your password:

{reset_url}

This link will expire after 10 minutes.

If you did not request this, please ignore this email.

Regards,
WarrantyWise Team
"""
            try:
                mail.send(message)
            except Exception:
                app.logger.exception("Password reset email could not be sent.")
                users_collection.update_one(
                    {"email": email, "reset_token": token},
                    {"$unset": {"reset_token": ""}}
                )
        flash("If your email is registered, you will receive a password reset link.")

        return redirect(url_for("forgot_password"))

    return render_template("forgot_password.html")

# Reset Password Page
@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):

    try:
        email = serializer.loads(
            token,
            salt="password-reset",
            max_age=600
        )

    except SignatureExpired:
        flash("Your password reset link has expired. Please request a new one.")
        return redirect(url_for("forgot_password"))

    except BadTimeSignature:
        flash("Invalid password reset link. Please request a new one.")
        return redirect(url_for("forgot_password"))

    user = users_collection.find_one({
        "email": email,
        "reset_token": token
    })

    if not user:
        flash("This password reset link has already been used or is invalid.")
        return redirect(url_for("forgot_password"))
    
    if request.method == "POST":

        password = request.form.get("password")
        confirm_password = request.form.get("confirm_password")

        if password != confirm_password:
            flash("Passwords do not match!")
            return render_template("reset_password.html", token=token)

        if not password or len(password) < 8:
            flash("Password must be at least 8 characters long!")
            return render_template("reset_password.html", token=token)
        
        hashed_password = generate_password_hash(password)

        users_collection.update_one(
            {"email": email},
            {
                "$set": {"password": hashed_password},
                "$unset": {"reset_token": ""}
            }
        )

        flash("Your password has been reset successfully! Please log in.", "success")
        return redirect(url_for("home"))

    return render_template("reset_password.html", token=token)


# Dashboard Page
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        flash("Please log in to access the dashboard!")
        return redirect(url_for("home"))

     # Fetch logged-in user's details
    user = users_collection.find_one({
        "_id": ObjectId(session["user_id"])
    })

    if not user:
        session.clear()
        flash("Please log in again!")
        return redirect(url_for("home"))

    # Get user's name and initials
    user_name = user.get("full_name", "User")

    name_parts = user_name.strip().split()

    user_initials = "".join(
        part[0].upper() for part in name_parts[:2]
    ) if name_parts else "U"


    # Get today's date
    today = datetime.now().date()

    # Fetch equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    # Fetch warranties belonging to the logged-in user
    warranty_list = list(warranties_collection.find({
        "user_id": session["user_id"]
    }))

    # Calculate total equipment
    total_equipment = len(equipment_list)

    # Calculate warranty statistics
    active_warranties = 0
    expiring_soon = 0
    expired_warranties = 0

    for warranty in warranty_list:

        expiry_date = warranty["expiry_date"].date()

        if expiry_date < today:
            expired_warranties += 1

        elif (expiry_date - today).days <= 30:
            expiring_soon += 1
            active_warranties += 1

        else:
            active_warranties += 1

    # Calculate warranty health percentage
    total_warranties = len(warranty_list)

    if total_warranties > 0:
        warranty_health = round(
            (active_warranties / total_warranties) * 100
        )
    else:
        warranty_health = 0

    # Calculate Warranty Status Analytics

    chart_active = active_warranties - expiring_soon

    if total_warranties > 0:
        chart_active_percentage = (
            chart_active / total_warranties
        ) * 100

        chart_expiring_percentage = (
            expiring_soon / total_warranties
        ) * 100

        chart_expired_percentage = (
            expired_warranties / total_warranties
        ) * 100

    else:

        chart_active_percentage = 0
        chart_expiring_percentage = 0
        chart_expired_percentage = 0

    # Sort equipment by latest purchase date
    equipment_list.sort(
        key=lambda item: item.get("purchase_date", datetime.min),
        reverse=True
    )

    # Fetch upcoming warranty expiry records
    upcoming_expiry = []

    for warranty in warranty_list:

        days_remaining = (
            warranty["expiry_date"].date() - today
        ).days

        if 0 <= days_remaining <= 30:

            warranty_data = warranty.copy()
            warranty_data["days_remaining"] = days_remaining

            upcoming_expiry.append(warranty_data)

    # Sort by nearest expiry date
    upcoming_expiry.sort(
        key=lambda item: item["expiry_date"]
    )
    # Prepare and store dashboard notifications
    for warranty in warranty_list:

        days_remaining = (
            warranty["expiry_date"].date() - today
        ).days

        notification_type = None

        if days_remaining < 0:
            notification_type = "expired"

        elif days_remaining <= 30:
            notification_type = "expiring"

        if notification_type:

            notifications_collection.update_one(
                {
                    "user_id": session["user_id"],
                    "warranty_id": str(warranty["_id"]),
                },
                {
                    "$set": {
                        "equipment_name": warranty.get(
                            "equipment_name", "Unnamed Equipment"
                        ),
                        "days_remaining": abs(days_remaining)
                        if notification_type == "expired"
                        else days_remaining,
                        "type": notification_type,
                    },
                    "$setOnInsert": {
                        "read": False,
                        "deleted": False,
                        "created_at": datetime.now()
                    }
                },
                upsert=True
            )

    # Fetch notifications for the logged-in user
    notification_list = []

    saved_notifications = notifications_collection.find({
        "user_id": session["user_id"],
        "deleted": {"$ne": True}
    }).sort("created_at", -1)

    for notification in saved_notifications:

        notification_list.append({
            "id": str(notification["_id"]),
            "type": notification["type"],
            "equipment_name": notification["equipment_name"],
            "days_remaining": notification["days_remaining"],
            "read": notification.get("read", False),
            "url": url_for(
                "edit_warranty",
                warranty_id=notification["warranty_id"]
            ),
            "mark_read_url": url_for(
                "mark_notification_read",
                notification_id=str(notification["_id"])
            ),
            "delete_url": url_for(
                "delete_notification",
                notification_id=str(notification["_id"])
            ),
        })
 
    return render_template(
        "dashboard.html",
        total_equipment=total_equipment,
        active_warranties=active_warranties,
        expiring_soon=expiring_soon,
        expired_warranties=expired_warranties,
        warranty_health=warranty_health,
        chart_active=chart_active,
        chart_expiring=expiring_soon,
        chart_expired=expired_warranties,
        chart_active_percentage=chart_active_percentage,
        chart_expiring_percentage=chart_expiring_percentage,
        chart_expired_percentage=chart_expired_percentage,
        upcoming_expiry=upcoming_expiry,
        notification_list=notification_list,
        equipment_list=equipment_list[:5],
        search_equipment=equipment_list,
        search_warranties=warranty_list,
        user_name=user_name,
        user_initials=user_initials,
    )


# My Equipment Page
@app.route("/equipment")
def equipment():
    if "user_id" not in session:
        flash("Please log in to access My Equipment!")
        return redirect(url_for("home"))

    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    # Count equipment by category
    electronics_count = sum(1 for item in equipment_list if item.get("category") == "Electronics")

    home_appliances_count = sum(1 for item in equipment_list if item.get("category") == "Home Appliances")

    kitchen_appliances_count = sum(1 for item in equipment_list if item.get("category") == "Kitchen Appliances")

    other_count = sum(1 for item in equipment_list if item.get("category") == "Other")

    return render_template(
        "equipment.html",
        equipment_list=equipment_list,
        electronics_count=electronics_count,
        home_appliances_count=home_appliances_count,
        kitchen_appliances_count=kitchen_appliances_count,
        other_count=other_count
    )


# Add Equipment Page
@app.route("/add-equipment", methods=["GET", "POST"])
def add_equipment():

    if "user_id" not in session:
        flash("Please log in to add equipment!")
        return redirect(url_for("home"))

    if request.method == "POST":

        equipment_name = request.form.get("equipment_name")
        category = request.form.get("category")
        brand = request.form.get("brand")
        model_number = request.form.get("model_number")
        serial_number = request.form.get("serial_number")
        purchase_date = request.form.get("purchase_date")
        purchase_price = request.form.get("purchase_price")
        seller = request.form.get("seller")

        # Convert purchase date into a datetime value
        purchase_date = datetime.strptime(purchase_date, "%Y-%m-%d")

        # Convert purchase price into a number
        if purchase_price:
            purchase_price = float(purchase_price)
        else:
            purchase_price = None

        # Store equipment details in MongoDB
        equipment_collection.insert_one({
            "user_id": session["user_id"],
            "equipment_name": equipment_name,
            "category": category,
            "brand": brand,
            "model_number": model_number,
            "serial_number": serial_number,
            "purchase_date": purchase_date,
            "purchase_price": purchase_price,
            "seller": seller
        })

        flash("Equipment added successfully!")
        return redirect(url_for("equipment"))

    return render_template("add_equipment.html")


# Edit Equipment Page
@app.route("/edit-equipment/<equipment_id>", methods=["GET", "POST"])
def edit_equipment(equipment_id):

    if "user_id" not in session:
        flash("Please log in to edit equipment!")
        return redirect(url_for("home"))

    # Find the selected equipment belonging to the logged-in user
    equipment = equipment_collection.find_one({
        "_id": ObjectId(equipment_id),
        "user_id": session["user_id"]
    })

    if not equipment:
        flash("Equipment not found!")
        return redirect(url_for("equipment"))

    if request.method == "POST":

        # Get updated details from the edit form
        equipment_name = request.form.get("equipment_name")
        category = request.form.get("category")
        brand = request.form.get("brand")
        model_number = request.form.get("model_number")
        serial_number = request.form.get("serial_number")
        purchase_date = request.form.get("purchase_date")
        purchase_price = request.form.get("purchase_price")
        seller = request.form.get("seller")

        # Convert purchase date into datetime
        purchase_date = datetime.strptime(purchase_date, "%Y-%m-%d")

        # Convert purchase price into a number
        if purchase_price:
            purchase_price = float(purchase_price)
        else:
            purchase_price = None

        # Update the equipment record in MongoDB
        equipment_collection.update_one(
            {
                "_id": ObjectId(equipment_id),
                "user_id": session["user_id"]
            },
            {
                "$set": {
                    "equipment_name": equipment_name,
                    "category": category,
                    "brand": brand,
                    "model_number": model_number,
                    "serial_number": serial_number,
                    "purchase_date": purchase_date,
                    "purchase_price": purchase_price,
                    "seller": seller
                }
            }
        )

        flash("Equipment updated successfully!", "success")
        return redirect(url_for("equipment"))

    return render_template("edit_equipment.html", equipment=equipment)

# Delete Equipment
@app.route("/delete-equipment/<equipment_id>", methods=["POST"])
def delete_equipment(equipment_id):

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to delete equipment!", "danger")
        return redirect(url_for("home"))

    # Delete only equipment belonging to the logged-in user
    result = equipment_collection.delete_one({
        "_id": ObjectId(equipment_id),
        "user_id": session["user_id"]
    })

    # Check whether any equipment was deleted
    if result.deleted_count == 1:
        flash("Equipment deleted successfully!", "success")
    else:
        flash("Equipment not found!", "danger")

    return redirect(url_for("equipment"))

# Warranties Page
@app.route("/warranties")
def warranties():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to access Warranties!")
        return redirect(url_for("home"))

    # Fetch warranties belonging to the logged-in user
    warranty_list = list(warranties_collection.find({
        "user_id": session["user_id"]
    }))


    # Calculate warranty duration and status
    today = datetime.now().date()

    for warranty in warranty_list:

        start_date = warranty["start_date"].date()
        expiry_date = warranty["expiry_date"].date()

        # Calculate warranty duration
        duration_days = (expiry_date - start_date).days
        warranty["duration"] = f"{duration_days} days"

        # Calculate warranty status
        days_remaining = (expiry_date - today).days

        if today < start_date:
            warranty["status"] = "Upcoming"

        elif days_remaining < 0:
            warranty["status"] = "Expired"

        elif days_remaining <= 30:
            warranty["status"] = "Expiring Soon"

        else:
            warranty["status"] = "Active"

    # Calculate warranty summary counts
    total_warranties = len(warranty_list)

    active_count = sum(
        1 for warranty in warranty_list
        if warranty["status"] == "Active"
    )

    expiring_soon_count = sum(
        1 for warranty in warranty_list
        if warranty["status"] == "Expiring Soon"
    )

    expired_count = sum(
        1 for warranty in warranty_list
        if warranty["status"] == "Expired"
    )

    # Fetch only equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    return render_template(
        "warranties.html",
        warranty_list=warranty_list,
        equipment_list=equipment_list,
        total_warranties=total_warranties,
        active_count=active_count,
        expiring_soon_count=expiring_soon_count,
        expired_count=expired_count
    )



# Add Warranty Page
@app.route("/add-warranty", methods=["GET", "POST"])
def add_warranty():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to add a warranty!")
        return redirect(url_for("home"))

    # Fetch only equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    if request.method == "POST":

        equipment_id = request.form.get("equipment_id")
        provider = request.form.get("provider")
        start_date = request.form.get("start_date")
        expiry_date = request.form.get("expiry_date")

        # Check whether the selected equipment belongs to the user
        if not ObjectId.is_valid(equipment_id):
            flash("Please select valid equipment!")
            return redirect(url_for("add_warranty"))

        equipment = equipment_collection.find_one({
            "_id": ObjectId(equipment_id),
            "user_id": session["user_id"]
        })

        if not equipment:
            flash("Selected equipment not found!")
            return redirect(url_for("add_warranty"))

        # Convert dates into datetime values
        try:
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
            expiry_date = datetime.strptime(expiry_date, "%Y-%m-%d")
        except (ValueError, TypeError):
            flash("Please enter valid warranty dates!")
            return redirect(url_for("add_warranty"))

        # Validate warranty dates
        if expiry_date <= start_date:
            flash("Expiry date must be after the start date!")
            return redirect(url_for("add_warranty"))

        # Save warranty details in MongoDB
        warranties_collection.insert_one({
            "user_id": session["user_id"],
            "equipment_id": str(equipment["_id"]),
            "equipment_name": equipment["equipment_name"],
            "provider": provider,
            "start_date": start_date,
            "expiry_date": expiry_date,

            # Track Gmail notification status
            "email_notifications": {
                "30_days": False,
                "7_days": False,
                "1_day": False
            }
        })

        flash("Warranty added successfully!", "success")
        return redirect(url_for("warranties"))

    return render_template(
        "add_warranty.html",
        equipment_list=equipment_list
    )


# Edit Warranty Page
@app.route("/edit-warranty/<warranty_id>", methods=["GET", "POST"])
def edit_warranty(warranty_id):

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to edit warranties!")
        return redirect(url_for("home"))

    # Validate warranty ID
    if not ObjectId.is_valid(warranty_id):
        flash("Invalid warranty!")
        return redirect(url_for("warranties"))

    # Find warranty belonging to the logged-in user
    warranty = warranties_collection.find_one({
        "_id": ObjectId(warranty_id),
        "user_id": session["user_id"]
    })

    if not warranty:
        flash("Warranty not found!")
        return redirect(url_for("warranties"))

    # Fetch only the user's registered equipment
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    if request.method == "POST":

        equipment_id = request.form.get("equipment_id")
        provider = request.form.get("provider")
        start_date = request.form.get("start_date")
        expiry_date = request.form.get("expiry_date")

        # Validate selected equipment
        if not ObjectId.is_valid(equipment_id):
            flash("Please select valid equipment!")
            return redirect(url_for("edit_warranty", warranty_id=warranty_id))

        equipment = equipment_collection.find_one({
            "_id": ObjectId(equipment_id),
            "user_id": session["user_id"]
        })

        if not equipment:
            flash("Selected equipment not found!")
            return redirect(url_for("edit_warranty", warranty_id=warranty_id))

        # Convert dates into datetime values
        try:
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
            expiry_date = datetime.strptime(expiry_date, "%Y-%m-%d")
        except (ValueError, TypeError):
            flash("Please enter valid warranty dates!")
            return redirect(url_for("edit_warranty", warranty_id=warranty_id))

        # Validate warranty dates
        if expiry_date <= start_date:
            flash("Expiry date must be after the start date!")
            return redirect(url_for("edit_warranty", warranty_id=warranty_id))

        # Update warranty in MongoDB
        warranties_collection.update_one(
            {
                "_id": ObjectId(warranty_id),
                "user_id": session["user_id"]
            },
            {
                "$set": {
                    "equipment_id": str(equipment["_id"]),
                    "equipment_name": equipment["equipment_name"],
                    "provider": provider,
                    "start_date": start_date,
                    "expiry_date": expiry_date
                }
            }
        )

        flash("Warranty updated successfully!", "success")
        return redirect(url_for("warranties"))

    return render_template(
        "edit_warranty.html",
        warranty=warranty,
        equipment_list=equipment_list
    )


# Delete Warranty
@app.route("/delete-warranty/<warranty_id>", methods=["POST"])
def delete_warranty(warranty_id):

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to delete warranties!")
        return redirect(url_for("home"))

    # Validate warranty ID
    if not ObjectId.is_valid(warranty_id):
        flash("Invalid warranty!")
        return redirect(url_for("warranties"))

    # Delete only the warranty belonging to the logged-in user
    result = warranties_collection.delete_one({
        "_id": ObjectId(warranty_id),
        "user_id": session["user_id"]
    })

    if result.deleted_count == 1:
        flash("Warranty deleted successfully!", "success")
    else:
        flash("Warranty not found!")

    return redirect(url_for("warranties"))


# Service History Page
@app.route("/service-history")
def service_history():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to access Service History!")
        return redirect(url_for("home"))

    # Fetch service records belonging to the logged-in user
    service_list = list(service_history_collection.find({
        "user_id": session["user_id"]
    }))

    # Fetch equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    # Calculate service summary counts
    total_services = len(service_list)

    current_year = datetime.now().year

    this_year_count = sum(
        1 for service in service_list
        if service["service_date"].year == current_year
    )

    in_progress_count = sum(
        1 for service in service_list
        if service["status"] == "In Progress"
    )

    completed_count = sum(
        1 for service in service_list
        if service["status"] == "Completed"
    )

    return render_template(
        "service_history.html",
        service_list=service_list,
        equipment_list=equipment_list,
        total_services=total_services,
        this_year_count=this_year_count,
        in_progress_count=in_progress_count,
        completed_count=completed_count
    )


# Add Service Record Page
@app.route("/add-service", methods=["GET", "POST"])
def add_service():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to add a service record!")
        return redirect(url_for("home"))

    # Fetch only equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    if request.method == "POST":

        equipment_id = request.form.get("equipment_id")
        service_type = request.form.get("service_type", "").strip()
        service_date = request.form.get("service_date")
        service_center = request.form.get("service_center", "").strip()
        cost = request.form.get("cost")
        status = request.form.get("status")
        description = request.form.get("description", "").strip()
        next_service_date = request.form.get("next_service_date")

        # Validate selected equipment
        if not ObjectId.is_valid(equipment_id):
            flash("Please select valid equipment!")
            return redirect(url_for("add_service"))

        equipment = equipment_collection.find_one({
            "_id": ObjectId(equipment_id),
            "user_id": session["user_id"]
        })

        if not equipment:
            flash("Selected equipment not found!")
            return redirect(url_for("add_service"))

        # Validate required fields
        if not service_type or not service_date or not service_center or not cost:
            flash("Please fill in all required fields!")
            return redirect(url_for("add_service"))

        # Validate service type and status
        if status not in ["In Progress", "Completed"]:
            flash("Please select a valid service status!")
            return redirect(url_for("add_service"))

        # Convert dates and cost
        try:
            service_date = datetime.strptime(service_date, "%Y-%m-%d")

            if next_service_date:
                next_service_date = datetime.strptime(
                    next_service_date, "%Y-%m-%d"
                )
            else:
                next_service_date = None

            cost = float(cost)

            if cost < 0:
                raise ValueError

        except (ValueError, TypeError):
            flash("Please enter valid dates and service cost!")
            return redirect(url_for("add_service"))

        # Save service record in MongoDB
        service_history_collection.insert_one({
            "user_id": session["user_id"],
            "equipment_id": str(equipment["_id"]),
            "equipment_name": equipment["equipment_name"],
            "service_type": service_type,
            "service_date": service_date,
            "service_center": service_center,
            "cost": cost,
            "status": status,
            "description": description,
            "next_service_date": next_service_date
        })

        flash("Service record added successfully!", "success")
        return redirect(url_for("service_history"))

    return render_template(
        "add_service.html",
        equipment_list=equipment_list
    )


# Edit Service Record Page
@app.route("/edit-service/<service_id>", methods=["GET", "POST"])
def edit_service(service_id):

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to edit service records!")
        return redirect(url_for("home"))

    # Validate service ID
    if not ObjectId.is_valid(service_id):
        flash("Invalid service record!")
        return redirect(url_for("service_history"))

    # Find service record belonging to the logged-in user
    service = service_history_collection.find_one({
        "_id": ObjectId(service_id),
        "user_id": session["user_id"]
    })

    if not service:
        flash("Service record not found!")
        return redirect(url_for("service_history"))

    # Fetch only the user's registered equipment
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    if request.method == "POST":

        equipment_id = request.form.get("equipment_id")
        service_type = request.form.get("service_type", "").strip()
        service_date = request.form.get("service_date")
        service_center = request.form.get("service_center", "").strip()
        cost = request.form.get("cost")
        status = request.form.get("status")
        description = request.form.get("description", "").strip()
        next_service_date = request.form.get("next_service_date")

        # Validate selected equipment
        if not ObjectId.is_valid(equipment_id):
            flash("Please select valid equipment!")
            return redirect(url_for("edit_service", service_id=service_id))

        equipment = equipment_collection.find_one({
            "_id": ObjectId(equipment_id),
            "user_id": session["user_id"]
        })

        if not equipment:
            flash("Selected equipment not found!")
            return redirect(url_for("edit_service", service_id=service_id))

        # Validate required fields
        if not service_type or not service_date or not service_center or not cost:
            flash("Please fill in all required fields!")
            return redirect(url_for("edit_service", service_id=service_id))

        # Validate service status
        if status not in ["In Progress", "Completed"]:
            flash("Please select a valid service status!")
            return redirect(url_for("edit_service", service_id=service_id))

        # Convert dates and cost
        try:
            service_date = datetime.strptime(service_date, "%Y-%m-%d")

            if next_service_date:
                next_service_date = datetime.strptime(
                    next_service_date, "%Y-%m-%d"
                )
            else:
                next_service_date = None

            cost = float(cost)

            if cost < 0:
                raise ValueError

        except (ValueError, TypeError):
            flash("Please enter valid dates and service cost!")
            return redirect(url_for("edit_service", service_id=service_id))

        # Update service record in MongoDB
        service_history_collection.update_one(
            {
                "_id": ObjectId(service_id),
                "user_id": session["user_id"]
            },
            {
                "$set": {
                    "equipment_id": str(equipment["_id"]),
                    "equipment_name": equipment["equipment_name"],
                    "service_type": service_type,
                    "service_date": service_date,
                    "service_center": service_center,
                    "cost": cost,
                    "status": status,
                    "description": description,
                    "next_service_date": next_service_date
                }
            }
        )

        flash("Service record updated successfully!", "success")
        return redirect(url_for("service_history"))

    return render_template(
        "edit_service.html",
        service=service,
        equipment_list=equipment_list
    )


# Delete Service Record
@app.route("/delete-service/<service_id>", methods=["POST"])
def delete_service(service_id):

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to delete service records!")
        return redirect(url_for("home"))

    # Validate service ID
    if not ObjectId.is_valid(service_id):
        flash("Invalid service record!")
        return redirect(url_for("service_history"))

    # Delete service record belonging to the logged-in user
    result = service_history_collection.delete_one({
        "_id": ObjectId(service_id),
        "user_id": session["user_id"]
    })

    if result.deleted_count == 1:
        flash("Service record deleted successfully!", "success")
    else:
        flash("Service record not found!")

    return redirect(url_for("service_history"))


# View Service Details Page
@app.route("/service-details/<service_id>")
def service_details(service_id):

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to view service details!")
        return redirect(url_for("home"))

    # Validate service ID
    if not ObjectId.is_valid(service_id):
        flash("Invalid service record!")
        return redirect(url_for("service_history"))

    # Find service record belonging to the logged-in user
    service = service_history_collection.find_one({
        "_id": ObjectId(service_id),
        "user_id": session["user_id"]
    })

    if not service:
        flash("Service record not found!")
        return redirect(url_for("service_history"))

    return render_template(
        "service_details.html",
        service=service
    )

# Documents Page
@app.route("/documents")
def documents():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to access Documents!")
        return redirect(url_for("home"))

    # Fetch documents belonging to the logged-in user
    document_list = list(documents_collection.find({
        "user_id": session["user_id"]
    }).sort("uploaded_at", -1))

    # Fetch equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    # Calculate document summary counts
    total_documents = len(document_list)

    warranty_documents = sum(
        1 for document in document_list
        if document.get("category") == "Warranty Certificate"
    )

    invoice_documents = sum(
        1 for document in document_list
        if document.get("category") == "Purchase Invoice"
    )

    other_documents = total_documents - warranty_documents - invoice_documents

    return render_template(
        "documents.html",
        document_list=document_list,
        equipment_list=equipment_list,
        total_documents=total_documents,
        warranty_documents=warranty_documents,
        invoice_documents=invoice_documents,
        other_documents=other_documents
    )

# Allowed Document File Types
ALLOWED_DOCUMENT_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}


def allowed_document_file(filename):

    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_DOCUMENT_EXTENSIONS
    )

# Add Document Page
@app.route("/add-document", methods=["GET", "POST"])
def add_document():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to upload documents!")
        return redirect(url_for("home"))

    # Fetch equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    if request.method == "POST":

        category = request.form.get("category", "").strip()
        equipment_id = request.form.get("equipment_id", "").strip()
        description = request.form.get("description", "").strip()

        uploaded_file = request.files.get("document_file")

        allowed_categories = {
            "Warranty Certificate",
            "Purchase Invoice",
            "Service Receipt",
            "User Manual",
            "Other"
        }

        # Validate category
        if category not in allowed_categories:
            flash("Please select a valid document category!")
            return redirect(url_for("add_document"))

        # Validate uploaded file
        if not uploaded_file or uploaded_file.filename == "":
            flash("Please select a document to upload!")
            return redirect(url_for("add_document"))

        if not allowed_document_file(uploaded_file.filename):
            flash("Only PDF, JPG, JPEG and PNG files are allowed!")
            return redirect(url_for("add_document"))

        # Validate equipment selection
        equipment_name = "General Document"
        saved_equipment_id = None

        if equipment_id:

            if not ObjectId.is_valid(equipment_id):
                flash("Invalid equipment selection!")
                return redirect(url_for("add_document"))

            equipment = equipment_collection.find_one({
                "_id": ObjectId(equipment_id),
                "user_id": session["user_id"]
            })

            if not equipment:
                flash("Selected equipment was not found!")
                return redirect(url_for("add_document"))

            equipment_name = equipment.get("equipment_name", "Unknown Equipment")
            saved_equipment_id = equipment_id

        # Generate a safe and unique filename
        original_filename = secure_filename(uploaded_file.filename)

        if not original_filename:
            flash("Invalid filename!")
            return redirect(url_for("add_document"))

        stored_filename = f"{uuid4().hex}_{original_filename}"

        file_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            stored_filename
        )

        # Save the uploaded file
        uploaded_file.save(file_path)

        # Store document information in MongoDB
        document_data = {
            "user_id": session["user_id"],
            "file_name": original_filename,
            "stored_filename": stored_filename,
            "category": category,
            "equipment_id": saved_equipment_id,
            "equipment_name": equipment_name,
            "description": description,
            "uploaded_at": datetime.now()
        }

        documents_collection.insert_one(document_data)

        flash("Document uploaded successfully!", "success")
        return redirect(url_for("documents"))

    return render_template(
        "add_document.html",
        equipment_list=equipment_list
    )

# View Uploaded Document
@app.route("/view-document/<document_id>")
def view_document(document_id):

    if "user_id" not in session:
        flash("Please log in to view documents!")
        return redirect(url_for("home"))

    # Validate document ID
    if not ObjectId.is_valid(document_id):
        flash("Invalid document!")
        return redirect(url_for("documents"))

    # Fetch only the logged-in user's document
    document = documents_collection.find_one({
        "_id": ObjectId(document_id),
        "user_id": session["user_id"]
    })

    if not document:
        flash("Document not found!")
        return redirect(url_for("documents"))

    # Open the document in the browser
    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        document["stored_filename"],
        as_attachment=False
    )


# Download Uploaded Document
@app.route("/download-document/<document_id>")
def download_document(document_id):

    if "user_id" not in session:
        flash("Please log in to download documents!")
        return redirect(url_for("home"))

    # Validate document ID
    if not ObjectId.is_valid(document_id):
        flash("Invalid document!")
        return redirect(url_for("documents"))

    # Fetch only the logged-in user's document
    document = documents_collection.find_one({
        "_id": ObjectId(document_id),
        "user_id": session["user_id"]
    })

    if not document:
        flash("Document not found!")
        return redirect(url_for("documents"))

    # Download the document
    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        document["stored_filename"],
        as_attachment=True,
        download_name=document["file_name"]
    )

# Delete Uploaded Document
@app.route("/delete-document/<document_id>", methods=["POST"])
def delete_document(document_id):

    if "user_id" not in session:
        flash("Please log in to delete documents!")
        return redirect(url_for("home"))

    # Validate document ID
    if not ObjectId.is_valid(document_id):
        flash("Invalid document!")
        return redirect(url_for("documents"))

    # Fetch only the logged-in user's document
    document = documents_collection.find_one({
        "_id": ObjectId(document_id),
        "user_id": session["user_id"]
    })

    if not document:
        flash("Document not found!")
        return redirect(url_for("documents"))

    # Get the stored filename
    stored_filename = document.get("stored_filename", "")

    if not stored_filename or os.path.basename(stored_filename) != stored_filename:
        flash("Unable to delete this document safely!")
        return redirect(url_for("documents"))

    # Delete the physical file
    file_path = os.path.join(
        app.config["UPLOAD_FOLDER"],
        stored_filename
    )

    try:

        if os.path.exists(file_path):
            os.remove(file_path)

        # Delete the MongoDB record
        documents_collection.delete_one({
            "_id": ObjectId(document_id),
            "user_id": session["user_id"]
        })

        flash("Document deleted successfully!", "success")

    except OSError:
        flash("Unable to delete the document file. Please try again!")

    return redirect(url_for("documents"))

# Reminders Page
@app.route("/reminders")
def reminders():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to access Reminders!")
        return redirect(url_for("home"))

    # Fetch reminders belonging to the logged-in user
    reminder_list = list(reminders_collection.find({
        "user_id": session["user_id"]
    }).sort("reminder_date", 1))

    # Calculate reminder summary counts
    total_reminders = len(reminder_list)

    completed_reminders = sum(
        1 for reminder in reminder_list
        if reminder.get("completed", False)
    )

    pending_reminders = total_reminders - completed_reminders
    
    # Fetch equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    # Get today's date
    now_date = datetime.now().date()
    # Calculate pending reminders due today
    due_today = sum(
        1 for reminder in reminder_list
        if reminder.get("reminder_date")
        and reminder["reminder_date"].date() == now_date
        and not reminder.get("completed", False)
    )

    return render_template(
        "reminders.html",
        reminder_list=reminder_list,
        total_reminders=total_reminders,
        completed_reminders=completed_reminders,
        pending_reminders=pending_reminders,
        equipment_list=equipment_list,
        now_date=now_date,
        due_today_reminders=due_today
    )


# Add Reminder
@app.route("/add-reminder", methods=["GET", "POST"])
def add_reminder():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to add reminders!")
        return redirect(url_for("home"))

    # Fetch equipment belonging to the logged-in user
    equipment_list = list(equipment_collection.find({
        "user_id": session["user_id"]
    }))

    if request.method == "POST":

        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        equipment_id = request.form.get("equipment_id", "").strip()
        reminder_date_input = request.form.get("reminder_date", "").strip()
        reminder_time = request.form.get("reminder_time", "").strip()
        description = request.form.get("description", "").strip()

        allowed_categories = {
            "Warranty",
            "Maintenance",
            "Personal",
            "Other"
        }

        # Validate reminder title
        if not title:
            flash("Please enter a reminder title!")
            return redirect(url_for("add_reminder"))

        # Validate category
        if category not in allowed_categories:
            flash("Please select a valid reminder category!")
            return redirect(url_for("add_reminder"))

        # Validate reminder date
        try:
            reminder_date = datetime.strptime(
                reminder_date_input, "%Y-%m-%d"
            )

        except ValueError:
            flash("Please select a valid reminder date!")
            return redirect(url_for("add_reminder"))

        # Validate equipment selection
        equipment_name = "Personal Reminder"
        saved_equipment_id = None

        if equipment_id:

            if not ObjectId.is_valid(equipment_id):
                flash("Invalid equipment selection!")
                return redirect(url_for("add_reminder"))

            equipment = equipment_collection.find_one({
                "_id": ObjectId(equipment_id),
                "user_id": session["user_id"]
            })

            if not equipment:
                flash("Selected equipment was not found!")
                return redirect(url_for("add_reminder"))

            equipment_name = equipment.get(
                "equipment_name", "Unnamed Equipment"
            )

            saved_equipment_id = equipment_id

        # Prepare reminder data
        reminder_data = {
            "user_id": session["user_id"],
            "title": title,
            "category": category,
            "equipment_id": saved_equipment_id,
            "equipment_name": equipment_name,
            "reminder_date": reminder_date,
            "reminder_time": reminder_time,
            "description": description,
            "completed": False,
            "created_at": datetime.now()
        }

        # Save reminder in MongoDB
        reminders_collection.insert_one(reminder_data)

        flash("Reminder added successfully!", "success")
        return redirect(url_for("reminders"))

    return render_template(
        "add_reminder.html",
        equipment_list=equipment_list
    )

# Mark Reminder as Completed
@app.route("/complete-reminder/<reminder_id>", methods=["POST"])
def complete_reminder(reminder_id):

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to update reminders!")
        return redirect(url_for("home"))

    # Validate reminder ID
    if not ObjectId.is_valid(reminder_id):
        flash("Invalid reminder!")
        return redirect(url_for("reminders"))

    # Update only the logged-in user's reminder
    result = reminders_collection.update_one(
        {
            "_id": ObjectId(reminder_id),
            "user_id": session["user_id"]
        },
        {
            "$set": {"completed": True}
        }
    )

    if result.modified_count > 0:
        flash("Reminder marked as completed!", "success")
    else:
        flash("Reminder was not found or is already completed!")

    return redirect(url_for("reminders"))

# Delete Selected Reminders
@app.route("/delete-reminders", methods=["POST"])
def delete_reminders():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to delete reminders!")
        return redirect(url_for("home"))

    # Get selected reminder IDs from the form
    selected_reminders = request.form.getlist("reminder_ids")

    # Check whether any reminders were selected
    if not selected_reminders:
        flash("Please select at least one reminder to delete!")
        return redirect(url_for("reminders"))

    # Validate all reminder IDs
    if not all(ObjectId.is_valid(reminder_id) for reminder_id in selected_reminders):
        flash("Invalid reminder selection!")
        return redirect(url_for("reminders"))

    # Delete only reminders belonging to the logged-in user
    result = reminders_collection.delete_many({
        "_id": {
            "$in": [ObjectId(reminder_id) for reminder_id in selected_reminders]
        },
        "user_id": session["user_id"]
    })

    if result.deleted_count > 0:
        flash(f"{result.deleted_count} reminder(s) deleted successfully!", "success")
    else:
        flash("No matching reminders were found!")

    return redirect(url_for("reminders"))

# Settings Page
@app.route("/settings")
def settings():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to access Settings!")
        return redirect(url_for("home"))
    
    # Fetch logged-in user's details
    user = users_collection.find_one({
       "_id": ObjectId(session["user_id"])
    })
    # Fetch logged-in user's details
    user = users_collection.find_one({
        "_id": ObjectId(session["user_id"])
    })

    # Create default notification preferences if not already present
    if "notification_preferences" not in user:
        users_collection.update_one(
            {"_id": ObjectId(session["user_id"])},
            {
                "$set": {
                    "notification_preferences": {
                        "warranty_alerts": True,
                        "service_notifications": True,
                        "reminder_notifications": True
                    }
                }
            }
        )

        # Fetch updated user details
        user = users_collection.find_one({
            "_id": ObjectId(session["user_id"])
        })

        
    return render_template("settings.html", user=user)

# Update Profile
@app.route("/update-profile", methods=["POST"])
def update_profile():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to update your profile!")
        return redirect(url_for("home"))

    full_name = request.form.get("full_name")
    email = request.form.get("email")

    # Check whether the email is already used by another account
    existing_user = users_collection.find_one({
        "email": email,
        "_id": {"$ne": ObjectId(session["user_id"])}
    })

    if existing_user:
        flash("This email is already registered!")
        return redirect(url_for("settings"))

    # Update user details in MongoDB
    users_collection.update_one(
        {"_id": ObjectId(session["user_id"])},
        {"$set": {
            "full_name": full_name,
            "email": email
        }}
    )

    flash("Profile updated successfully!", "success")
    return redirect(url_for("settings"))

# Update Notification Preferences
@app.route("/update-notification-preferences", methods=["POST"])
def update_notification_preferences():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to update notification preferences!")
        return redirect(url_for("home"))

    # Get switch values from the form
    warranty_alerts = request.form.get("warranty_alerts") == "on"
    service_notifications = request.form.get("service_notifications") == "on"
    reminder_notifications = request.form.get("reminder_notifications") == "on"

    # Update preferences in MongoDB
    users_collection.update_one(
        {"_id": ObjectId(session["user_id"])},
        {
            "$set": {
                "notification_preferences": {
                    "warranty_alerts": warranty_alerts,
                    "service_notifications": service_notifications,
                    "reminder_notifications": reminder_notifications
                }
            }
        }
    )

    flash("Notification preferences updated successfully!", "success")
    return redirect(url_for("settings"))

# Change Password
@app.route("/change-password", methods=["POST"])
def change_password():

    # Check whether the user is logged in
    if "user_id" not in session:
        flash("Please log in to change your password!")
        return redirect(url_for("home"))

    # Get password values from the form
    current_password = request.form.get("current_password")
    new_password = request.form.get("new_password")
    confirm_password = request.form.get("confirm_password")

    # Fetch logged-in user's details
    user = users_collection.find_one({
        "_id": ObjectId(session["user_id"])
    })

    # Verify current password
    if not check_password_hash(user["password"], current_password):
        flash("Your current password is incorrect!")
        return redirect(url_for("settings"))

    # Check whether new passwords match
    if new_password != confirm_password:
        flash("New passwords do not match!")
        return redirect(url_for("settings"))

    # Prevent reusing the current password
    if check_password_hash(user["password"], new_password):
        flash("Your new password must be different from your current password!")
        return redirect(url_for("settings"))

    # Hash the new password
    hashed_password = generate_password_hash(new_password)

    # Update password in MongoDB
    users_collection.update_one(
        {"_id": ObjectId(session["user_id"])},
        {"$set": {"password": hashed_password}}
    )

    flash("Password changed successfully!", "success")
    return redirect(url_for("settings"))

# Mark Notification as Read
@app.route("/mark_notification_read/<notification_id>", methods=["POST"])
def mark_notification_read(notification_id):

    if "user_id" not in session:
        return redirect(url_for("home"))

    notification = notifications_collection.find_one_and_update(
        {
            "_id": ObjectId(notification_id),
            "user_id": session["user_id"]
        },
        {
            "$set": {
                "read": True
            }
        }
    )

    if notification:
        return redirect(url_for(
            "edit_warranty",
            warranty_id=notification["warranty_id"]
        ))

    return redirect(url_for("dashboard"))

# Delete Notification
@app.route("/delete_notification/<notification_id>", methods=["POST"])
def delete_notification(notification_id):

    if "user_id" not in session:
        return redirect(url_for("home"))

    notifications_collection.update_one(
        {
            "_id": ObjectId(notification_id),
            "user_id": session["user_id"]
        },
        {
            "$set": {
                "deleted": True
            }
        }
    )

    return redirect(url_for("dashboard"))

# Logout Page
@app.route("/logout")
def logout():
    session.clear() #removes the stored login information.
    flash("You have been logged out successfully!", "success")
    return redirect(url_for("home"))

# Registration page
@app.route("/register", methods=["GET", "POST"]) #GET displays the registration page. POST receives the information submitted through the form.
def register():
    if request.method == "POST":

        full_name = request.form.get("full_name")
        email = request.form.get("email") #request.form.get() retrieves the values using the name attributes in your HTML.
        password = request.form.get("password")
        confirm_password = request.form.get("confirm_password") 

        if password != confirm_password:
            flash("Passwords do not match!")
            return redirect(url_for("register"))
    
        existing_user = users_collection.find_one({"email": email})

        if existing_user:
            flash("This email is already registered!")
            return redirect(url_for("register"))
        hashed_password = generate_password_hash(password)
        users_collection.insert_one({
           "full_name": full_name,
           "email": email,
           "password": hashed_password
        })
        flash("Account created successfully! Please log in.")
        return redirect(url_for("home"))

    return render_template("register.html")

print(app.url_map) #Contains the list of registered URLs and their corresponding functions.

# Run warranty checker inside Flask application context
def run_warranty_email_checker():

    with app.app_context():
        check_warranty_email_notifications()

# Run application
if __name__ == "__main__":

    scheduler = BackgroundScheduler(
        timezone="Asia/Kolkata"
    )

    scheduler.add_job(
        func=lambda: run_warranty_email_checker(),
        trigger="interval",
        hours=24,
        id="warranty_email_checker",
        replace_existing=True
    )

    if os.environ.get("WERKZEUG_RUN_MAIN") == "true":

        scheduler.start()

        print("Warranty email notification scheduler started.")
        run_warranty_email_checker()

        app.logger.info(
            "Warranty email notification scheduler started."
        )
        run_warranty_email_checker()
    app.run(debug=True)
    
"""
What this code does
- Creates our Flask application.
- Connects Python to MongoDB Atlas.
- Selects the warrantywise database.
- Creates a basic home route to test Flask.
"""