
from flask import Flask, render_template, request, redirect, url_for, flash, session
import os
from dotenv import load_dotenv
from pymongo import MongoClient 
from bson.objectid import ObjectId

from werkzeug.security import generate_password_hash, check_password_hash #generate_password_hash() – converts a password into a secure hash before storing it in MongoDB.
                                                                          #check_password_hash() – verifies a password during login without storing the original password.
from datetime import datetime
from flask_mail import Mail, Message
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadTimeSignature

# Load environment variables
load_dotenv()

# Create Flask application
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "warrantywise-development-key") #Flask uses a secret key to securely sign session data and flash messages.

# Gmail SMTP Configuration
app.config["MAIL_SERVER"] = "smtp.gmail.com"
app.config["MAIL_PORT"] = 587
app.config["MAIL_USE_TLS"] = True
app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")
app.config["MAIL_DEFAULT_SENDER"] = os.getenv("MAIL_USERNAME")

mail = Mail(app)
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

#Dashboard Page
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session: #"user_id" not in session checks whether a user is logged in.
        flash("Please log in to access the dashboard!")
        return redirect(url_for("home"))

    return render_template("dashboard.html")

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
            "expiry_date": expiry_date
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
# Run application
if __name__ == "__main__":
    app.run(debug=True)

"""
What this code does
- Creates our Flask application.
- Connects Python to MongoDB Atlas.
- Selects the warrantywise database.
- Creates a basic home route to test Flask.
"""