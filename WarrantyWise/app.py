
from flask import Flask, render_template, request, redirect, url_for, flash, session
import os
from dotenv import load_dotenv
from pymongo import MongoClient 

from werkzeug.security import generate_password_hash, check_password_hash #generate_password_hash() – converts a password into a secure hash before storing it in MongoDB.
                                                                          #check_password_hash() – verifies a password during login without storing the original password.

# Load environment variables
load_dotenv()

# Create Flask application
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "warrantywise-development-key") #Flask uses a secret key to securely sign session data and flash messages.

# MongoDB connection
MONGO_URI = os.getenv("MONGO_URI")

client = MongoClient(MONGO_URI)
db = client["warrantywise"]
users_collection = db["users"] #users_collection is the Python variable we'll use to insert and retrieve user records.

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

#Dashboard Page
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session: #"user_id" not in session checks whether a user is logged in.
        flash("Please log in to access the dashboard!")
        return redirect(url_for("home"))

    return render_template("dashboard.html")

# Logout Page
@app.route("/logout")
def logout():
    session.clear() #removes the stored login information.
    flash("You have been logged out successfully!")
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

print(app.url_map)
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