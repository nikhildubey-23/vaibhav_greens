from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from sqlalchemy import inspect
from sqlalchemy.engine import make_url
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import os

basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(basedir, '.env'))

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'
database_url = os.environ.get('DATABASE_URL')
if not database_url:
    raise RuntimeError('DATABASE_URL must be set in the environment or .env file')
if not make_url(database_url).drivername.startswith('postgresql'):
    raise RuntimeError('DATABASE_URL must point to a PostgreSQL database')
app.config['SQLALCHEMY_DATABASE_URI'] = database_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'

STATUS_COLORS = {
    'available': '#22c55e',
    'booked': '#ff3d71',
    'agreement signed': '#f59e0b',
    'registry': '#3b82f6'
}

STATUS_WORKFLOW = ['available', 'booked', 'agreement signed', 'registry']


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255))
    is_admin = db.Column(db.Boolean, default=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Plot(db.Model):
    __tablename__ = 'plots'

    id = db.Column(db.Integer, primary_key=True)
    plot_number = db.Column(db.Integer, unique=True, nullable=False)
    area_sqft = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(50), nullable=False, default='available')
    owner_name = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    def get_status_color(self):
        return STATUS_COLORS.get(self.status, '#6b7280')


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def init_database():
    with app.app_context():
        db.create_all()
        if db.engine.dialect.name == 'postgresql':
            password_hash_column = next(
                (column for column in inspect(db.engine).get_columns('users')
                 if column['name'] == 'password_hash'),
                None
            )
            current_length = getattr(password_hash_column['type'], 'length', None) if password_hash_column else None
            if current_length is not None and current_length < 255:
                db.session.execute(db.text(
                    'ALTER TABLE users ALTER COLUMN password_hash TYPE VARCHAR(255)'
                ))
                db.session.commit()

        admin = User.query.filter_by(username='admin').first()
        if not admin:
            admin = User(username='admin', email='admin@example.com')
            admin.set_password('admin123')
            admin.is_admin = True
            db.session.add(admin)
            db.session.commit()
        areas_1_9 = [1872, 1088, 1088, 1088, 1088, 1088, 1088, 1088, 1092]
        owner_names_1_9 = ['Rajesh Kumar', 'Priya Sharma', 'Amit Patel', 'Sunita Roy', 'Vikram Singh', 'Kavita Desai', 'Suresh Menon', 'Anita Goswami', 'Rohit Jain']
        areas_10_19 = [952, 925, 923, 1320, 1340, 1361, 1382, 1404, 1424, 1344]
        owner_names_10_19 = ['Neha Agarwal', 'Mike Torres', 'Sarah Johnson', 'David Kim', 'Lisa Wang', 'Tom Baker', 'Emma Davis', 'Chris Miller', 'Amy Rodriguez', 'Daniel Lee']
        base_areas = [1290, 1150, 1400, 1350, 1250, 1300, 1450, 1100, 1200, 1375]

        existing = Plot.query.count()
        if existing == 0:
            plot_data = []
            for i in range(1, 10):
                plot_data.append(Plot(plot_number=i, area_sqft=areas_1_9[i-1], status='available', owner_name=owner_names_1_9[i-1]))
            for i in range(10, 20):
                plot_data.append(Plot(plot_number=i, area_sqft=areas_10_19[i-10], status='available', owner_name=owner_names_10_19[i-10]))
            for i in range(20, 140):
                area_idx = (i - 20) % len(base_areas)
                plot_data.append(Plot(
                    plot_number=i, 
                    area_sqft=base_areas[area_idx], 
                    status=STATUS_WORKFLOW[area_idx % len(STATUS_WORKFLOW)],
                    owner_name=f'Plot Owner {(i - 20) // len(base_areas) + 1}'
                ))
            for p in plot_data:
                db.session.add(p)
            db.session.commit()

        existing_numbers = {number for (number,) in db.session.query(Plot.plot_number).all()}
        missing_plots = []
        for number in range(1, 140):
            if number in existing_numbers:
                continue
            if number <= 9:
                area_sqft = areas_1_9[number - 1]
            elif number <= 19:
                area_sqft = areas_10_19[number - 10]
            else:
                area_sqft = base_areas[(number - 20) % len(base_areas)]
            missing_plots.append(Plot(
                plot_number=number,
                area_sqft=area_sqft,
                status='available',
                owner_name=None
            ))
        if missing_plots:
            db.session.add_all(missing_plots)
            db.session.commit()


@app.route('/')
def index():
    return render_template('vaibhav_greens_colorful.html')


@app.route('/plot/<int:plot_id>')
def plot_detail(plot_id):
    plot = Plot.query.get_or_404(plot_id)
    return 'Plot %d: %s sq ft - %s<br><a href="/">Back to Map</a>' % (plot.plot_number, plot.area_sqft, plot.status)


@app.route('/admin/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('admin_panel'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password) and user.is_admin:
            login_user(user)
            return redirect(url_for('admin_panel'))
        flash('Invalid credentials or not an admin')

    return render_template('login.html')


@app.route('/admin/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out')
    return redirect(url_for('login'))


@app.route('/admin', methods=['GET', 'POST'])
@login_required
def admin_panel():
    if request.method == 'POST':
        try:
            plot_id = int(request.form.get('plot_id', ''))
        except ValueError:
            flash('Invalid plot ID', 'error')
            return redirect(url_for('admin_panel'))

        action = request.form.get('action')

        plot = db.session.get(Plot, plot_id)
        if plot:
            if action == 'update_status':
                new_status = request.form.get('status')
                if new_status not in STATUS_WORKFLOW:
                    flash('Invalid plot status', 'error')
                else:
                    current_idx = STATUS_WORKFLOW.index(plot.status) if plot.status in STATUS_WORKFLOW else 0
                    new_idx = STATUS_WORKFLOW.index(new_status)

                    if new_idx >= current_idx:
                        plot.status = new_status
                        db.session.commit()
                        flash(f'Plot {plot.plot_number} status updated to {new_status}', 'success')
                    else:
                        flash('Invalid status transition', 'error')
            elif action == 'update_owner':
                new_owner = request.form.get('owner_name', '').strip()
                if new_owner:
                    plot.owner_name = new_owner
                    db.session.commit()
                    flash(f'Plot {plot.plot_number} owner updated', 'success')
                else:
                    flash('Owner name cannot be empty', 'error')
            else:
                flash('Invalid update action', 'error')
        else:
            flash('Plot not found', 'error')

        return redirect(url_for('admin_panel'))

    plots = Plot.query.order_by(Plot.plot_number).all()
    return render_template('admin.html', plots=plots, STATUS_COLORS=STATUS_COLORS, STATUS_WORKFLOW=STATUS_WORKFLOW)


@app.route('/api/plot/<int:plot_id>')
def api_plot_detail(plot_id):
    plot = Plot.query.get_or_404(plot_id)
    return jsonify({
        'id': plot.id,
        'plot_number': plot.plot_number,
        'area_sqft': plot.area_sqft,
        'status': plot.status,
        'owner_name': plot.owner_name if plot.status != 'available' else None,
        'status_color': plot.get_status_color()
    })


@app.route('/api/plots')
def api_all_plots():
    plots = Plot.query.all()
    return jsonify([
        {
            'id': p.id,
            'plot_number': p.plot_number,
            'area_sqft': p.area_sqft,
            'status': p.status,
            'owner_name': p.owner_name if p.status != 'available' else None,
            'status_color': p.get_status_color()
        } for p in plots
    ])


init_database()

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)