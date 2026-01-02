"""
ICRMS - Integrated Control Room Management System

Run instructions:
- Ensure MySQL is running and you have created the database using `database_schema.sql`.
  Example (MySQL client):
    mysql -u root -p < database_schema.sql
- Install dependencies:
    pip install -r requirements.txt
- Run the app:
    python app.py
  or
    set FLASK_APP=app.py
    flask run

The app will be available at http://127.0.0.1:5000
"""

from flask import Flask, render_template, request, redirect, url_for, flash, session
from config import get_db_connection
from datetime import datetime
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'dev-key'


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user'):
            flash('Please log in to continue.')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def ensure_user_table_and_seed():
    # create users table if missing and seed admin user 'james' with password 'james@123'
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
              id INT NOT NULL AUTO_INCREMENT,
              username VARCHAR(150) NOT NULL UNIQUE,
              password_hash VARCHAR(255) NOT NULL,
              created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY (id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """)
            # check if user exists
            cur.execute("SELECT id FROM users WHERE username=%s", ('james',))
            row = cur.fetchone()
            if not row:
                pw_hash = generate_password_hash('james@123')
                cur.execute("INSERT INTO users (username, password_hash) VALUES (%s,%s)", ('james', pw_hash))
        conn.commit()
    finally:
        conn.close()


# ensure admin user exists at startup
ensure_user_table_and_seed()

# Helper to query database
def query_db(query, args=(), fetch_one=False, commit=False):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(query, args)
            if commit:
                conn.commit()
            else:
                result = cur.fetchall()
                return (result[0] if result else None) if fetch_one else result
    except Exception as e:
        print('DB error:', e)
        raise
    finally:
        conn.close()

@app.route('/')
def dashboard():
    incidents = query_db("SELECT id, title, location, priority, status, created_at FROM incidents ORDER BY created_at DESC")
    return render_template('dashboard.html', incidents=incidents)

@app.route('/create', methods=['GET', 'POST'])
@login_required
def create_incident():
    if request.method == 'POST':
        title = request.form.get('title')
        location = request.form.get('location')
        incident_type = request.form.get('incident_type')
        priority = request.form.get('priority')
        reporter_name = request.form.get('reporter_name')
        reporter_contact = request.form.get('reporter_contact')
        description = request.form.get('description')
        now = datetime.now()
        query_db(
            """
            INSERT INTO incidents (title, location, incident_type, priority, reporter_name, reporter_contact, description, status, created_at, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'Reported',%s,%s)
            """,
            (title, location, incident_type, priority, reporter_name, reporter_contact, description, now, now),
            commit=True
        )
        flash('Incident logged.')
        return redirect(url_for('dashboard'))
    return render_template('create.html')


@app.route('/incident/<int:incident_id>', methods=['GET', 'POST'])
def incident_detail(incident_id):
    if request.method == 'POST':
        # Add communication log (require login)
        if not session.get('user'):
            flash('Please log in to add communication logs.')
            return redirect(url_for('login'))
        channel = request.form.get('channel')
        summary = request.form.get('summary')
        logged_by = request.form.get('logged_by')
        query_db(
            "INSERT INTO communications (incident_id, channel, summary, logged_by) VALUES (%s,%s,%s,%s)",
            (incident_id, channel, summary, logged_by),
            commit=True
        )
        flash('Communication logged.')
        return redirect(url_for('incident_detail', incident_id=incident_id))

    incident = query_db('SELECT * FROM incidents WHERE id = %s', (incident_id,), fetch_one=True)
    if not incident:
        flash('Incident not found.')
        return redirect(url_for('dashboard'))
    comms = query_db('SELECT * FROM communications WHERE incident_id = %s ORDER BY logged_at DESC', (incident_id,))
    return render_template('detail.html', incident=incident, comms=comms)

@app.route('/update_status/<int:incident_id>', methods=['POST'])
def update_status(incident_id):
    if not session.get('user'):
        flash('Please log in to update status.')
        return redirect(url_for('login'))
    new_status = request.form.get('status')
    query_db('UPDATE incidents SET status = %s, updated_at = %s WHERE id = %s', (new_status, datetime.now(), incident_id), commit=True)
    flash('Status updated.')
    return redirect(url_for('incident_detail', incident_id=incident_id))

@app.route('/delete/<int:incident_id>', methods=['POST'])
def delete_incident(incident_id):
    if not session.get('user'):
        flash('Please log in to delete incidents.')
        return redirect(url_for('login'))
    query_db('DELETE FROM incidents WHERE id = %s', (incident_id,), commit=True)
    flash('Incident deleted.')
    return redirect(url_for('dashboard'))

@app.route('/reports', methods=['GET', 'POST'])
def reports():
    results = []
    counts = {'priority': {}, 'status': {}}
    start_date = ''
    end_date = ''
    if request.method == 'POST':
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')
        q = 'SELECT * FROM incidents WHERE DATE(created_at) BETWEEN %s AND %s ORDER BY created_at DESC'
        results = query_db(q, (start_date, end_date))
        # counts
        for row in results:
            p = row.get('priority')
            s = row.get('status')
            counts['priority'][p] = counts['priority'].get(p, 0) + 1
            counts['status'][s] = counts['status'].get(s, 0) + 1
    return render_template('reports.html', results=results, counts=counts, start_date=start_date, end_date=end_date)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = query_db('SELECT * FROM users WHERE username = %s', (username,), fetch_one=True)
        if user and check_password_hash(user['password_hash'], password):
            session['user'] = username
            flash('Logged in.')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid credentials.')
            return redirect(url_for('login'))
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.pop('user', None)
    flash('Logged out.')
    return redirect(url_for('dashboard'))

if __name__ == '__main__':
    app.run(debug=True)
