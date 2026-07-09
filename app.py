import os
import time
import datetime
import json
import jwt
import requests
from flask import Flask, redirect, request, session, render_template_string
import os
from dotenv import load_dotenv

# Charge les variables du fichier .env dans l'environnement
load_dotenv()


app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY')

# =====================================================================
# CONFIGURATION ENABLE BANKING
# =====================================================================
APP_ID = os.environ.get('APP_ID')
PEM_FILE = os.environ.get('PEM_FILE')
REDIRECT_URL = "http://localhost:5000/callback" 
CACHE_FILE = "banque_cache.json"

def gerer_jwt_token():
    """Génère un jeton JWT frais pour s'authentifier auprès de l'API."""
    with open(PEM_FILE, "rb") as f:
        private_key = f.read()
    iat = int(time.time())
    payload = {
        "iss": "enablebanking.com",
        "aud": "api.enablebanking.com",
        "iat": iat,
        "exp": iat + 3600
    }
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": APP_ID})


def obtenir_donnees_banque_via_cache(session_id, accounts_data):
    """
    Vérifie si un cache local valide existe pour aujourd'hui.
    Sinon, requête l'API pour chaque compte et met à jour le fichier JSON.
    """
    aujourd_hui = datetime.date.today().isoformat()
    
    # 1. Tenter de lire le cache existant
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                cache = json.load(f)
            # Si le cache a été créé aujourd'hui, on l'utilise directement !
            if cache.get("date_mise_a_jour") == aujourd_hui:
                print("⚡ [CACHE HIT] Lecture des données depuis le fichier JSON local.")
                return cache.get("comptes", {})
        except Exception as e:
            print(f"⚠️ Erreur lors de la lecture du cache : {e}, recalcul nécessaire.")

    # 2. Si aucun cache valide, on requête l'API (Une seule fois par jour maximum)
    print("🌐 [CACHE MISS] Requêtage des APIs Enable Banking pour mise à jour quotidienne...")
    donnees_comptes = {}
    token = gerer_jwt_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    
    for acc in accounts_data:
        uid = acc.get('uid')
        if not uid:
            continue
            
        url = f"https://api.enablebanking.com/accounts/{uid}/balances?session_id={session_id}"
        response = requests.get(url, headers=headers)
        
        if response.status_code == 200:
            donnees_comptes[uid] = response.json()
        else:
            print(f"❌ Impossible de récupérer le solde pour le compte {uid} (Code {response.status_code})")

    # 3. Sauvegarder les données fraîchement acquises dans le fichier JSON
    nouveau_cache = {
        "date_mise_a_jour": aujourd_hui,
        "comptes": donnees_comptes
    }
    
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(nouveau_cache, f, indent=4, ensure_ascii=False)
    print(f"💾 [CACHE WRITE] Fichier '{CACHE_FILE}' sauvegardé avec succès.")
    
    return donnees_comptes

# =====================================================================
# ROUTES WEB
# =====================================================================

@app.route('/')
def index():
    if 'bank_session_id' in session:
        session_id = session['bank_session_id']
        comptes_data = session.get('bank_accounts_data', [])
        
        # On récupère l'ensemble des soldes (soit via le fichier JSON, soit via l'API si périmé)
        soldes_globaux = obtenir_donnees_banque_via_cache(session_id, comptes_data)
        
        liste_html = ""
        if comptes_data:
            for acc in comptes_data:
                uid = acc.get('uid')
                account_name = acc.get('account_id', {}).get('iban') or f"Compte {uid[:8]}..."
                
                # Récupération des soldes associés à cet UID depuis notre dictionnaire global (le cache)
                info_solde = soldes_globaux.get(uid, {})
                balances = info_solde.get('balances', [])
                
                soldes_html_bloc = ""
                for b in balances:
                    amount = b.get('balance_amount', {}).get('amount')
                    currency = b.get('balance_amount', {}).get('currency', 'EUR')
                    type_solde = b.get('name') or b.get('balance_type') or 'Solde'
                    soldes_html_bloc += f"<div>• <b>{type_solde} :</b> <span style='color: #2e7d32; font-weight: bold;'>{amount} {currency}</span></div>"
                
                if not soldes_html_bloc:
                    soldes_html_bloc = "<div style='color: #7f8c8d; font-size: 14px;'>Aucun solde disponible</div>"
                
                # Affichage direct de la structure sur la page d'accueil sans lien secondaire
                liste_html += f"""
                <li style="margin-bottom: 15px; background: #f8f9fa; padding: 15px; border-radius: 6px; border-left: 4px solid #3498db;">
                    <div style="margin-bottom: 8px;">📁 <b>{account_name}</b></div>
                    <div style="padding-left: 15px; font-size: 15px; line-height: 1.5;">
                        {soldes_html_bloc}
                    </div>
                </li>
                """
        else:
            liste_html = "<li>Aucun compte disponible dans cette session Sandbox.</li>"

        return render_template_string("""
            <div style="font-family: sans-serif; max-width: 650px; margin: 40px auto; padding: 20px; border: 1px solid #ccc; border-radius: 8px;">
                <h1 style="color: #2c3e50; margin-bottom: 5px;">🏦 Votre Tableau de Bord Financier</h1>
                <p style="color: #7f8c8d; font-size: 13px; margin-top: 0;">Données optimisées (Mise à jour maximale : 1x / jour)</p>
                <p style="color: #27ae60;">✅ Mode Cache Local Activé</p>
                
                <h3 style="margin-top: 25px; color: #34495e;">📋 Liste complète de vos comptes et soldes :</h3>
                <ul style="list-style-type: none; padding-left: 0; font-size: 16px;">
                    """ + liste_html + """
                </ul>
                
                <hr style="margin: 25px 0; border: 0; border-top: 1px solid #eee;">
                <div style="display: flex; justify-content: space-between;">
                    <a href="/force-refresh"><button style="padding: 8px 15px; background: #f39c12; color: white; border: none; border-radius: 4px; cursor: pointer;">🔄 Forcer l'actualisation API</button></a>
                    <a href="/logout"><button style="padding: 8px 15px; background: #e74c3c; color: white; border: none; border-radius: 4px; cursor: pointer;">Se déconnecter</button></a>
                </div>
            </div>
        """)
    
    return render_template_string("""
        <div style="font-family: sans-serif; max-width: 600px; margin: 40px auto; text-align: center; padding: 40px; border: 1px solid #ccc; border-radius: 8px;">
            <h1 style="color: #2c3e50;">Mon Agrégateur Local</h1>
            <p style="color: #7f8c8d; margin-bottom: 30px;">Veuillez lier votre compte pour synchroniser et mettre en cache vos informations bancaires.</p>
            <a href="/login-bank"><button style="padding: 12px 24px; font-size: 16px; background: #3498db; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold;">🔗 Se connecter à la banque</button></a>
        </div>
    """)

@app.route('/force-refresh')
def force_refresh():
    """Supprime le fichier de cache pour forcer une nouvelle requête API lors du prochain rechargement."""
    if os.path.exists(CACHE_FILE):
        os.remove(CACHE_FILE)
    return redirect('/')

@app.route('/login-bank')
def login_bank():
    token = gerer_jwt_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    valid_until_date = (datetime.datetime.now() + datetime.timedelta(days=179)).isoformat() + "Z"
    
    auth_payload = {
        "access": {"balances": True, "transactions": True, "valid_until": valid_until_date},
        "aspsp": {"name": "BBVA", "country": "FR"},
        "state": "session_test_fedora",
        "redirect_url": REDIRECT_URL
    }
    
    response = requests.post("https://api.enablebanking.com/auth", json=auth_payload, headers=headers)
    if response.status_code in [200, 201]:
        return redirect(response.json().get("url"))
    return f"Erreur lors de la liaison API : {response.text}"

@app.route('/callback')
def callback():
    code = request.args.get('code')
    if not code:
        return "Erreur : Aucun code de redirection n'a été intercepté."
    
    token = gerer_jwt_token()
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    
    res_session = requests.post("https://api.enablebanking.com/sessions", json={"code": code}, headers=headers)
    
    if res_session.status_code in [200, 201]:
        session_id = res_session.json().get("session_id")
        session['bank_session_id'] = session_id
        
        res_info = requests.get(f"https://api.enablebanking.com/sessions/{session_id}", headers=headers)
        if res_info.status_code == 200:
            session_data = res_info.json()
            session['bank_accounts_data'] = session_data.get('accounts_data', [])
        else:
            session['bank_accounts_data'] = []
        
        # À la connexion, on supprime l'éventuel ancien cache pour forcer une première extraction propre
        if os.path.exists(CACHE_FILE):
            os.remove(CACHE_FILE)
            
        return redirect('/')
    else:
        return f"Erreur lors de l'échange du code : {res_session.text}"

@app.route('/logout')
def logout():
    session.pop('bank_session_id', None)
    session.pop('bank_accounts_data', None)
    return redirect('/')

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=True, ssl_context='adhoc')