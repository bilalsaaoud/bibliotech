from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, timedelta
from functools import wraps

app = Flask(__name__)
app.config['SECRET_KEY'] = 'bilal-bibliotheque-secret-2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///bibliotheque.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ─────────────── MODÈLES ───────────────

class Utilisateur(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    mot_de_passe = db.Column(db.String(200), nullable=False)
    est_admin = db.Column(db.Boolean, default=False)
    date_inscription = db.Column(db.DateTime, default=datetime.utcnow)
    emprunts = db.relationship('Emprunt', backref='utilisateur', lazy=True)

class Livre(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(200), nullable=False)
    auteur = db.Column(db.String(150), nullable=False)
    isbn = db.Column(db.String(20), unique=True)
    genre = db.Column(db.String(80))
    annee = db.Column(db.Integer)
    stock = db.Column(db.Integer, default=1)
    description = db.Column(db.Text)
    date_ajout = db.Column(db.DateTime, default=datetime.utcnow)
    emprunts = db.relationship('Emprunt', backref='livre', lazy=True)

    @property
    def disponible(self):
        empruntes = Emprunt.query.filter_by(livre_id=self.id, rendu=False).count()
        return max(0, self.stock - empruntes)

class Emprunt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    utilisateur_id = db.Column(db.Integer, db.ForeignKey('utilisateur.id'), nullable=False)
    livre_id = db.Column(db.Integer, db.ForeignKey('livre.id'), nullable=False)
    date_emprunt = db.Column(db.Date, default=date.today)
    date_retour_prevue = db.Column(db.Date, default=lambda: date.today() + timedelta(days=14))
    date_retour_reelle = db.Column(db.Date)
    rendu = db.Column(db.Boolean, default=False)

    @property
    def en_retard(self):
        return not self.rendu and date.today() > self.date_retour_prevue

# ─────────────── DÉCORATEURS ───────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Connectez-vous pour accéder à cette page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        user = Utilisateur.query.get(session['user_id'])
        if not user or not user.est_admin:
            flash('Accès réservé aux administrateurs.', 'danger')
            return redirect(url_for('accueil'))
        return f(*args, **kwargs)
    return decorated

# ─────────────── ROUTES AUTHENTIFICATION ───────────────

@app.route('/inscription', methods=['GET', 'POST'])
def inscription():
    if request.method == 'POST':
        nom = request.form['nom'].strip()
        email = request.form['email'].strip().lower()
        mdp = request.form['mot_de_passe']
        if Utilisateur.query.filter_by(email=email).first():
            flash('Email déjà utilisé.', 'danger')
            return redirect(url_for('inscription'))
        user = Utilisateur(
            nom=nom,
            email=email,
            mot_de_passe=generate_password_hash(mdp)
        )
        db.session.add(user)
        db.session.commit()
        flash('Compte créé ! Connectez-vous.', 'success')
        return redirect(url_for('login'))
    return render_template('inscription.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        mdp = request.form['mot_de_passe']
        user = Utilisateur.query.filter_by(email=email).first()
        if user and check_password_hash(user.mot_de_passe, mdp):
            session['user_id'] = user.id
            session['user_nom'] = user.nom
            session['est_admin'] = user.est_admin
            flash(f'Bienvenue, {user.nom} !', 'success')
            return redirect(url_for('accueil'))
        flash('Email ou mot de passe incorrect.', 'danger')
    return render_template('login.html')

@app.route('/deconnexion')
def deconnexion():
    session.clear()
    flash('Déconnexion réussie.', 'info')
    return redirect(url_for('login'))

# ─────────────── ROUTES PRINCIPALES ───────────────

@app.route('/')
@login_required
def accueil():
    total_livres = Livre.query.count()
    total_users = Utilisateur.query.count()
    emprunts_actifs = Emprunt.query.filter_by(rendu=False).count()
    en_retard = [e for e in Emprunt.query.filter_by(rendu=False).all() if e.en_retard]
    livres_recents = Livre.query.order_by(Livre.date_ajout.desc()).limit(5).all()
    return render_template('accueil.html',
        total_livres=total_livres,
        total_users=total_users,
        emprunts_actifs=emprunts_actifs,
        en_retard=len(en_retard),
        livres_recents=livres_recents
    )

# ─────────────── ROUTES LIVRES ───────────────

@app.route('/livres')
@login_required
def livres():
    recherche = request.args.get('q', '')
    genre = request.args.get('genre', '')
    query = Livre.query
    if recherche:
        query = query.filter(
            (Livre.titre.ilike(f'%{recherche}%')) |
            (Livre.auteur.ilike(f'%{recherche}%'))
        )
    if genre:
        query = query.filter_by(genre=genre)
    tous_livres = query.order_by(Livre.titre).all()
    genres = db.session.query(Livre.genre).distinct().all()
    genres = [g[0] for g in genres if g[0]]
    return render_template('livres.html', livres=tous_livres, genres=genres,
                           recherche=recherche, genre_filtre=genre)

@app.route('/livres/ajouter', methods=['GET', 'POST'])
@admin_required
def ajouter_livre():
    if request.method == 'POST':
        livre = Livre(
            titre=request.form['titre'],
            auteur=request.form['auteur'],
            isbn=request.form.get('isbn') or None,
            genre=request.form.get('genre'),
            annee=request.form.get('annee') or None,
            stock=int(request.form.get('stock', 1)),
            description=request.form.get('description')
        )
        db.session.add(livre)
        db.session.commit()
        flash(f'Livre « {livre.titre} » ajouté !', 'success')
        return redirect(url_for('livres'))
    return render_template('ajouter_livre.html')

@app.route('/livres/<int:livre_id>/modifier', methods=['GET', 'POST'])
@admin_required
def modifier_livre(livre_id):
    livre = Livre.query.get_or_404(livre_id)
    if request.method == 'POST':
        livre.titre = request.form['titre']
        livre.auteur = request.form['auteur']
        livre.isbn = request.form.get('isbn') or None
        livre.genre = request.form.get('genre')
        livre.annee = request.form.get('annee') or None
        livre.stock = int(request.form.get('stock', 1))
        livre.description = request.form.get('description')
        db.session.commit()
        flash('Livre modifié avec succès.', 'success')
        return redirect(url_for('livres'))
    return render_template('modifier_livre.html', livre=livre)

@app.route('/livres/<int:livre_id>/supprimer', methods=['POST'])
@admin_required
def supprimer_livre(livre_id):
    livre = Livre.query.get_or_404(livre_id)
    db.session.delete(livre)
    db.session.commit()
    flash('Livre supprimé.', 'info')
    return redirect(url_for('livres'))

# ─────────────── ROUTES EMPRUNTS ───────────────

@app.route('/livres/<int:livre_id>/emprunter', methods=['POST'])
@login_required
def emprunter(livre_id):
    livre = Livre.query.get_or_404(livre_id)
    if livre.disponible == 0:
        flash('Ce livre n\'est plus disponible.', 'warning')
        return redirect(url_for('livres'))
    deja = Emprunt.query.filter_by(
        utilisateur_id=session['user_id'],
        livre_id=livre_id,
        rendu=False
    ).first()
    if deja:
        flash('Vous avez déjà emprunté ce livre.', 'warning')
        return redirect(url_for('livres'))
    emprunt = Emprunt(
        utilisateur_id=session['user_id'],
        livre_id=livre_id,
        date_retour_prevue=date.today() + timedelta(days=14)
    )
    db.session.add(emprunt)
    db.session.commit()
    flash(f'Vous avez emprunté « {livre.titre} ». Retour avant le {emprunt.date_retour_prevue.strftime("%d/%m/%Y")}.', 'success')
    return redirect(url_for('mes_emprunts'))

@app.route('/mes-emprunts')
@login_required
def mes_emprunts():
    emprunts = Emprunt.query.filter_by(utilisateur_id=session['user_id']).order_by(Emprunt.date_emprunt.desc()).all()
    return render_template('mes_emprunts.html', emprunts=emprunts)

@app.route('/emprunts/<int:emprunt_id>/rendre', methods=['POST'])
@login_required
def rendre(emprunt_id):
    emprunt = Emprunt.query.get_or_404(emprunt_id)
    if emprunt.utilisateur_id != session['user_id'] and not session.get('est_admin'):
        flash('Action non autorisée.', 'danger')
        return redirect(url_for('mes_emprunts'))
    emprunt.rendu = True
    emprunt.date_retour_reelle = date.today()
    db.session.commit()
    flash(f'Livre « {emprunt.livre.titre} » rendu. Merci !', 'success')
    return redirect(url_for('mes_emprunts'))

@app.route('/admin/emprunts')
@admin_required
def tous_emprunts():
    emprunts = Emprunt.query.order_by(Emprunt.date_emprunt.desc()).all()
    return render_template('tous_emprunts.html', emprunts=emprunts)

@app.route('/admin/utilisateurs')
@admin_required
def utilisateurs():
    users = Utilisateur.query.order_by(Utilisateur.date_inscription.desc()).all()
    return render_template('utilisateurs.html', users=users)

# ─────────────── INITIALISATION BDD ───────────────

def init_db():
    with app.app_context():
        db.create_all()
        if not Utilisateur.query.filter_by(email='admin@biblio.fr').first():
            admin = Utilisateur(
                nom='Administrateur',
                email='admin@biblio.fr',
                mot_de_passe=generate_password_hash('admin123'),
                est_admin=True
            )
            db.session.add(admin)
            livres_demo = [
                Livre(titre='Le Petit Prince', auteur='Antoine de Saint-Exupéry', genre='Roman', annee=1943, stock=3,
                      isbn='9782070612758', description='Un pilote échoué dans le désert rencontre un petit prince venu d\'une autre planète.'),
                Livre(titre='Introduction aux Algorithmes', auteur='Thomas H. Cormen', genre='Informatique', annee=2009, stock=2,
                      isbn='9780262033848', description='La référence en algorithmique : structures de données, tri, graphes, programmation dynamique.'),
                Livre(titre='Python Crash Course', auteur='Eric Matthes', genre='Informatique', annee=2019, stock=4,
                      isbn='9781593279288', description='Apprenez Python par la pratique : projets, jeux, visualisations de données.'),
                Livre(titre='Clean Code', auteur='Robert C. Martin', genre='Informatique', annee=2008, stock=2,
                      isbn='9780132350884', description='Les principes et pratiques pour écrire un code propre, lisible et maintenable.'),
                Livre(titre='1984', auteur='George Orwell', genre='Science-fiction', annee=1949, stock=3,
                      isbn='9780451524935', description='Dans un futur totalitaire, Winston Smith lutte contre un régime qui contrôle tout.'),
                Livre(titre='Dune', auteur='Frank Herbert', genre='Science-fiction', annee=1965, stock=2,
                      isbn='9780441013593', description='L\'épopée de Paul Atreides sur la planète désertique Arrakis.'),
            ]
            for l in livres_demo:
                db.session.add(l)
            db.session.commit()
            print("✅ Base de données initialisée avec admin et livres de démo.")

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)
