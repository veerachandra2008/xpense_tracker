# -*- coding: utf-8 -*-
import datetime
import mysql.connector
from mysql.connector import errorcode, IntegrityError
from flask import Flask, jsonify, request, render_template
from werkzeug.security import generate_password_hash, check_password_hash
from flask_cors import CORS

# ------------------ FLASK APP CONFIG ------------------
app = Flask(
    __name__,
    template_folder='templates',
    static_folder='static'
)
CORS(app)

# ------------------ MYSQL CONFIG ------------------
DB_CONFIG = {
    'user': 'root',
    'password': 'Veera@2008',
    'host': 'localhost',
    'database': 'xpensetrack_db',
    'raise_on_warnings': True,
    'autocommit': True,
    'charset': 'utf8mb4',
    'collation': 'utf8mb4_unicode_ci'
}


class Database:
    """Context manager for MySQL connection + cursor(dict)."""
    def __enter__(self):
        try:
            self.conn = mysql.connector.connect(**DB_CONFIG)
            self.cursor = self.conn.cursor(dictionary=True)
            return self.cursor
        except mysql.connector.Error as err:
            if err.errno == errorcode.ER_ACCESS_DENIED_ERROR:
                print("❌ DB Error: wrong username or password")
            elif err.errno == errorcode.ER_BAD_DB_ERROR:
                print("❌ DB Error: database does not exist")
            else:
                print("❌ DB Error:", err)
            raise ConnectionError("Database connection failed") from err

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.cursor:
            self.cursor.close()
        if self.conn:
            self.conn.close()

# ------------------ PAGE ROUTES ------------------

@app.route('/signup')
def signup_page():
    # signup.html = signup page
    return render_template('signup.html')

@app.route('/')
def home_page():
    # home.html = main landing page
    return render_template('home.html')

@app.route('/login')
def login_page():
    # tracker.html = login page
    return render_template('tracker.html')

@app.route('/dashboard')
def dashboard_page():
    # expenses.html = main dashboard, shown after login
    return render_template('expenses.html')

@app.route('/about')
def about_page():
    # about.html = about us
    return render_template('about.html')

@app.route('/graphs')
def graphs_page():
    # graphs.html = charts / analysis
    return render_template('charts.html')

# ------------------ AUTH APIs ------------------

@app.route('/api/register', methods=['POST'])
def register():
    """
    Registers a new user.
    Expects JSON: { "username": "...", "password": "..." }
    """
    data = request.get_json() or {}
    username = data.get('username')
    password = data.get('password')

    if not username or not password:
        return jsonify({'message': 'Username and password are required'}), 400

    hashed_password = generate_password_hash(password)

    try:
        with Database() as cursor:
            # Optional: check manually first (helps with custom message)
            cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
            if cursor.fetchone():
                return jsonify({'message': 'Username already exists'}), 409

            cursor.execute(
                "INSERT INTO users (username, password) VALUES (%s, %s)",
                (username, hashed_password)
            )
            return jsonify({'message': 'User registered successfully'}), 201

    except IntegrityError:
        # If unique constraint is hit
        return jsonify({'message': 'Username already exists'}), 409
    except ConnectionError as e:
        return jsonify({'message': str(e)}), 500
    except Exception as e:
        print("Error in /api/register:", e)
        return jsonify({'message': 'Failed to register user', 'error': str(e)}), 500


@app.route('/api/login', methods=['POST'])
def login():
    """
    Logs in a user.
    Expects JSON: { "username": "...", "password": "..." }
    """
    data = request.get_json() or {}
    username = data.get('username')
    password = data.get('password')

    if not username or not password:
        return jsonify({'message': 'Username and password are required'}), 400

    try:
        with Database() as cursor:
            cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
            user = cursor.fetchone()
    except ConnectionError as e:
        return jsonify({'message': str(e)}), 500
    except Exception as e:
        print("Error in /api/login:", e)
        return jsonify({'message': 'Login failed', 'error': str(e)}), 500

    if not user:
        return jsonify({'message': 'User not found'}), 404

    if check_password_hash(user['password'], password):
        return jsonify({
            'message': 'Login successful',
            'user': {
                'id': user['id'],
                'user': user['username']
            }
        }), 200

    return jsonify({'message': 'Invalid password'}), 401

# ------------------ TRANSACTIONS ------------------

@app.route('/api/transactions/<int:user_id>', methods=['GET'])
def get_transactions(user_id):
    """
    Returns all transactions for a user, newest first.
    """
    try:
        with Database() as cursor:
            cursor.execute(
                "SELECT * FROM transactions WHERE user_id = %s ORDER BY date DESC",
                (user_id,)
            )
            rows = cursor.fetchall()

            # Convert date fields to ISO string
            for t in rows:
                if isinstance(t.get('date'), (datetime.date, datetime.datetime)):
                    t['date'] = t['date'].isoformat()
                if isinstance(t.get('recurring_end_date'), (datetime.date, datetime.datetime)):
                    t['recurring_end_date'] = t['recurring_end_date'].isoformat()
                if isinstance(t.get('original_date'), (datetime.date, datetime.datetime)):
                    t['original_date'] = t['original_date'].isoformat()

            return jsonify(rows), 200

    except ConnectionError as e:
        return jsonify({'message': str(e)}), 500
    except Exception as e:
        print("Error in get_transactions:", e)
        return jsonify({'message': 'Failed to load transactions'}), 500


@app.route('/api/transactions', methods=['POST'])
def add_transaction():
    """
    Adds a transaction.
    Expects JSON:
    {
      "user_id": 1,
      "type": "expense" | "income",
      "amount": 123.45,
      "category": "...",
      "description": "...",
      "date": "2025-11-17",
      "recurrence": {
          "frequency": "monthly",
          "endDate": "2025-12-31",
          "originalDate": "2025-11-17"
      } (optional)
    }
    """
    data = request.get_json() or {}

    required = ['user_id', 'type', 'amount', 'category', 'description', 'date']
    if not all(k in data for k in required):
        return jsonify({'message': 'Missing required fields'}), 400

    recurrence = data.get('recurrence')
    is_recurring = recurrence is not None

    try:
        with Database() as cursor:
            cursor.execute(
                """
                INSERT INTO transactions
                (user_id, type, amount, category, description, date,
                 is_recurring, recurring_frequency, recurring_end_date, original_date)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    data['user_id'],
                    data['type'],
                    data['amount'],
                    data['category'],
                    data['description'],
                    data['date'],
                    is_recurring,
                    recurrence.get('frequency') if is_recurring else None,
                    recurrence.get('endDate') if is_recurring else None,
                    recurrence.get('originalDate') if is_recurring else None
                )
            )
            new_id = cursor.lastrowid
            return jsonify({'message': 'Transaction added', 'id': new_id}), 201

    except ConnectionError as e:
        return jsonify({'message': str(e)}), 500
    except Exception as e:
        print("Error in add_transaction:", e)
        return jsonify({'message': 'Failed to add transaction', 'error': str(e)}), 500


@app.route('/api/transactions/<int:transaction_id>', methods=['PUT'])
def update_transaction(transaction_id):
    """
    Updates a transaction by ID.
    """
    data = request.get_json() or {}
    recurrence = data.get('recurrence')
    is_recurring = recurrence is not None

    try:
        with Database() as cursor:
            cursor.execute(
                """
                UPDATE transactions SET
                  type=%s,
                  amount=%s,
                  category=%s,
                  description=%s,
                  date=%s,
                  is_recurring=%s,
                  recurring_frequency=%s,
                  recurring_end_date=%s,
                  original_date=%s
                WHERE id=%s
                """,
                (
                    data.get('type'),
                    data.get('amount'),
                    data.get('category'),
                    data.get('description'),
                    data.get('date'),
                    is_recurring,
                    recurrence.get('frequency') if is_recurring else None,
                    recurrence.get('endDate') if is_recurring else None,
                    recurrence.get('originalDate') if is_recurring else None,
                    transaction_id
                )
            )
            if cursor.rowcount == 0:
                return jsonify({'message': 'Transaction not found'}), 404
            return jsonify({'message': 'Transaction updated'}), 200

    except ConnectionError as e:
        return jsonify({'message': str(e)}), 500
    except Exception as e:
        print("Error in update_transaction:", e)
        return jsonify({'message': 'Failed to update transaction', 'error': str(e)}), 500


@app.route('/api/transactions/<int:transaction_id>', methods=['DELETE'])
def delete_transaction(transaction_id):
    """
    Deletes a transaction by ID.
    """
    try:
        with Database() as cursor:
            cursor.execute("DELETE FROM transactions WHERE id = %s", (transaction_id,))
            if cursor.rowcount == 0:
                return jsonify({'message': 'Transaction not found'}), 404
            return jsonify({'message': 'Transaction deleted'}), 200

    except ConnectionError as e:
        return jsonify({'message': str(e)}), 500
    except Exception as e:
        print("Error in delete_transaction:", e)
        return jsonify({'message': 'Failed to delete transaction', 'error': str(e)}), 500

# ------------------ BUDGET ------------------

@app.route('/api/budget', methods=['GET'])
def get_budget():
    """
    Gets budget for a given user + year + month.
    Query params: ?user_id=1&year=2025&month=11
    """
    user_id = request.args.get('user_id', type=int)
    year = request.args.get('year', type=int)
    month = request.args.get('month', type=int)

    if user_id is None or year is None or month is None:
        return jsonify({'message': 'user_id, year, and month are required'}), 400

    try:
        with Database() as cursor:
            cursor.execute(
                "SELECT amount FROM budgets WHERE user_id=%s AND year=%s AND month=%s",
                (user_id, year, month)
            )
            row = cursor.fetchone()
            if row:
                return jsonify({'amount': row['amount']}), 200
            else:
                return jsonify({'amount': 0}), 200

    except ConnectionError as e:
        return jsonify({'message': str(e)}), 500
    except Exception as e:
        print("Error in get_budget:", e)
        return jsonify({'message': 'Failed to fetch budget', 'error': str(e)}), 500


@app.route('/api/budget', methods=['POST'])
def set_budget():
    """
    Sets/updates budget for a user for a given year and month.
    """
    data = request.get_json() or {}
    user_id = data.get('user_id')
    year = data.get('year')
    month = data.get('month')
    amount = data.get('amount')
 
    if user_id is None or year is None or month is None or amount is None:
        return jsonify({'message': 'user_id, year, month, and amount are required'}), 400
 
    try:
        with Database() as cursor:
            cursor.execute(
                """
                INSERT INTO budgets (user_id, year, month, amount)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE amount = %s
                """,
                (user_id, year, month, amount, amount)
            )
            return jsonify({'message': 'Budget set'}), 200
    except Exception as e:
        print("Error in set_budget:", e)
        return jsonify({'message': 'Failed to set budget', 'error': str(e)}), 500

@app.route('/api/stats/monthly-summary', methods=['GET'])
def get_monthly_summary():
    """
    Gets monthly income vs expense summary for the last 6 months for a user.
    Query params: ?user_id=1
    """
    user_id = request.args.get('user_id', type=int)
    if user_id is None:
        return jsonify({'message': 'user_id is required'}), 400

    try:
        with Database() as cursor:
            # This query groups transactions by year and month for the last 6 months
            # and calculates total income and expenses for each group.
            cursor.execute(
                """
                SELECT
                    YEAR(date) AS year,
                    MONTH(date) AS month,
                    SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END) AS total_income,
                    SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END) AS total_expense
                FROM transactions
                WHERE user_id = %s AND date >= DATE_SUB(CURDATE(), INTERVAL 6 MONTH)
                GROUP BY YEAR(date), MONTH(date)
                ORDER BY year, month
                """,
                (user_id,)
            )
            rows = cursor.fetchall()
            return jsonify(rows), 200
    except Exception as e:
        print("Error in get_monthly_summary:", e)
        return jsonify({'message': 'Failed to fetch monthly summary', 'error': str(e)}), 500

# ------------------ RUN SERVER ------------------

if __name__ == '__main__':
    app.run(debug=True, port=5000)
