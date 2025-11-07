# app.py
"""
WhatAmIDrinking? - simple Flask backend prototype

Run:
  python app.py

This file contains:
- init_db() to create SQLite schema
- endpoints as specified in the project prompt
- loads data/alcohols.json from data/alcohols.json
"""

import os
import sqlite3
import json
import string
import random
from datetime import datetime
from flask import Flask, request, jsonify, g, send_from_directory, abort
from flask_cors import CORS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "wamid.db")
ALCOHOLS_PATH = os.path.join(BASE_DIR, "data", "alcohols.json")

app = Flask(__name__, static_folder=None)
CORS(app)  # In production, restrict origins

# ---------- DB helpers ----------
def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
        g._database = db
    return db

def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=()):
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    return cur.lastrowid

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()

# ---------- Utility ----------
def now_iso():
    return datetime.utcnow().isoformat() + "Z"

def generate_code(length=6):
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choices(chars, k=length))

def load_alcohols():
    with open(ALCOHOLS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

ALCOHOLS_CACHE = None

def get_alcohol_by_id(alcohol_id):
    global ALCOHOLS_CACHE
    if ALCOHOLS_CACHE is None:
        ALCOHOLS_CACHE = load_alcohols()
    for a in ALCOHOLS_CACHE:
        if a.get("id") == alcohol_id:
            return a
    return None

# ---------- Initialization ----------
def init_db(drop=False):
    os.makedirs(os.path.join(BASE_DIR, "data"), exist_ok=True)
    if drop and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # create tables
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        avatar TEXT,
        last_prefs TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS parties (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE,
        name TEXT,
        organiser_name TEXT,
        created_at TEXT,
        published INTEGER DEFAULT 0
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS party_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        party_id INTEGER,
        user_id INTEGER,
        display_name TEXT,
        joined_at TEXT,
        paid INTEGER DEFAULT 0,
        FOREIGN KEY(party_id) REFERENCES parties(id),
        FOREIGN KEY(user_id) REFERENCES users(id)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS preferences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        party_member_id INTEGER,
        rank INTEGER,
        alcohol_id INTEGER,
        FOREIGN KEY(party_member_id) REFERENCES party_members(id)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS allocations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        party_member_id INTEGER,
        alcohol_id INTEGER,
        allocated_at TEXT,
        FOREIGN KEY(party_member_id) REFERENCES party_members(id)
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        party_member_id INTEGER,
        amount REAL,
        paid_at TEXT,
        note TEXT,
        FOREIGN KEY(party_member_id) REFERENCES party_members(id)
    )
    """)

    conn.commit()
    conn.close()
    print("Initialized DB at", DB_PATH)

# ---------- REST endpoints ----------
@app.route("/api/alcohols", methods=["GET"])
def api_alcohols():
    global ALCOHOLS_CACHE
    if ALCOHOLS_CACHE is None:
        ALCOHOLS_CACHE = load_alcohols()
    return jsonify(ALCOHOLS_CACHE), 200

@app.route("/api/party", methods=["POST"])
def create_party():
    body = request.get_json() or {}
    name = body.get("name")
    organiser_name = body.get("organiser_name")
    if not name or not organiser_name:
        return jsonify({"error": "name and organiser_name are required"}), 400

    # generate unique code
    code = generate_code()
    # ensure uniqueness
    db = get_db()
    cur = db.execute("SELECT id FROM parties WHERE code = ?", (code,))
    if cur.fetchone():
        # extremely rare; regenerate
        code = generate_code()

    created_at = now_iso()
    party_id = execute_db(
        "INSERT INTO parties (code, name, organiser_name, created_at) VALUES (?, ?, ?, ?)",
        (code, name, organiser_name, created_at)
    )

    link = f"/party/{code}"  # frontend route; host will prepend base URL
    return jsonify({"id": party_id, "code": code, "link": link, "name": name, "organiser_name": organiser_name, "created_at": created_at}), 201

@app.route("/api/party/<string:code>", methods=["GET"])
def get_party(code):
    # find party
    party = query_db("SELECT * FROM parties WHERE code = ?", (code,), one=True)
    if not party:
        return jsonify({"error": "Party not found"}), 404

    # members
    members_rows = query_db("SELECT pm.*, u.name as user_name, u.avatar as user_avatar, u.last_prefs as user_last_prefs FROM party_members pm LEFT JOIN users u ON pm.user_id = u.id WHERE pm.party_id = ?", (party["id"],))
    members = []
    for m in members_rows:
        # preferences
        prefs_rows = query_db("SELECT rank, alcohol_id FROM preferences WHERE party_member_id = ? ORDER BY rank ASC", (m["id"],))
        prefs = [r["alcohol_id"] for r in prefs_rows]
        # allocation
        alloc_row = query_db("SELECT alcohol_id, allocated_at FROM allocations WHERE party_member_id = ?", (m["id"],), one=True)
        allocated = None
        if alloc_row:
            allocated = {
                "alcohol_id": alloc_row["alcohol_id"],
                "allocated_at": alloc_row["allocated_at"],
                "alcohol": get_alcohol_by_id(alloc_row["alcohol_id"])
            }
        members.append({
            "member_id": m["id"],
            "user_id": m["user_id"],
            "display_name": m["display_name"],
            "joined_at": m["joined_at"],
            "paid": bool(m["paid"]),
            "prefs": prefs,
            "last_prefs": json.loads(m["user_last_prefs"]) if m["user_last_prefs"] else None,
            "allocated": allocated
        })

    party_info = {
        "id": party["id"],
        "code": party["code"],
        "name": party["name"],
        "organiser_name": party["organiser_name"],
        "created_at": party["created_at"],
        "published": bool(party["published"]),
        "members": members
    }
    return jsonify(party_info), 200

@app.route("/api/party/<string:code>/join", methods=["POST"])
def join_party(code):
    body = request.get_json() or {}
    name = body.get("name")
    avatar = body.get("avatar")
    if not name:
        return jsonify({"error": "name is required"}), 400

    party = query_db("SELECT * FROM parties WHERE code = ?", (code,), one=True)
    if not party:
        return jsonify({"error": "Party not found"}), 404

    # find or create user: simple heuristic -> create new user every time name+avatar pair not found
    user_row = query_db("SELECT * FROM users WHERE name = ? AND (avatar = ? OR (? IS NULL AND avatar IS NULL))", (name, avatar, avatar), one=True)
    if user_row:
        user_id = user_row["id"]
    else:
        user_id = execute_db("INSERT INTO users (name, avatar, last_prefs) VALUES (?, ?, ?)", (name, avatar, None))

    joined_at = now_iso()
    member_id = execute_db("INSERT INTO party_members (party_id, user_id, display_name, joined_at) VALUES (?, ?, ?, ?)", (party["id"], user_id, name, joined_at))

    return jsonify({"member_id": member_id, "user_id": user_id, "party_code": code}), 201

@app.route("/api/party/<string:code>/preferences", methods=["POST"])
def save_preferences(code):
    body = request.get_json() or {}
    member_id = body.get("member_id")
    prefs = body.get("prefs")  # expected list of alcohol ids, ordered

    if member_id is None or prefs is None:
        return jsonify({"error": "member_id and prefs are required"}), 400

    party = query_db("SELECT * FROM parties WHERE code = ?", (code,), one=True)
    if not party:
        return jsonify({"error": "Party not found"}), 404

    # verify member exists and is part of this party
    pm = query_db("SELECT * FROM party_members WHERE id = ? AND party_id = ?", (member_id, party["id"]), one=True)
    if not pm:
        return jsonify({"error": "member_id invalid for this party"}), 400

    # validate prefs length <=3 and ranks
    if not isinstance(prefs, list) or len(prefs) > 3:
        return jsonify({"error": "prefs must be an array of up to 3 alcohol ids"}), 400

    # delete old prefs for this member
    execute_db("DELETE FROM preferences WHERE party_member_id = ?", (member_id,))
    rank = 1
    for a_id in prefs:
        # confirm alcohol exists in data file (optional)
        if get_alcohol_by_id(a_id) is None:
            return jsonify({"error": f"alcohol id {a_id} not found"}), 400
        execute_db("INSERT INTO preferences (party_member_id, rank, alcohol_id) VALUES (?, ?, ?)", (member_id, rank, a_id))
        rank += 1

    # update user's last_prefs
    user_id = pm["user_id"]
    execute_db("UPDATE users SET last_prefs = ? WHERE id = ?", (json.dumps(prefs), user_id))

    return jsonify({"status": "ok"}), 200

@app.route("/api/party/<string:code>/allocate", methods=["POST"])
def allocate(code):
    body = request.get_json() or {}
    # body could include optional "mode" but for now top pref only
    party = query_db("SELECT * FROM parties WHERE code = ?", (code,), one=True)
    if not party:
        return jsonify({"error": "Party not found"}), 404

    members_rows = query_db("SELECT * FROM party_members WHERE party_id = ?", (party["id"],))
    allocations_created = []
    for m in members_rows:
        # fetch first pref
        pref_row = query_db("SELECT alcohol_id FROM preferences WHERE party_member_id = ? AND rank = 1", (m["id"],), one=True)
        if not pref_row:
            # allocate null => no allocation
            continue
        alcohol_id = pref_row["alcohol_id"]
        allocated_at = now_iso()

        # delete existing allocation for member (if any)
        execute_db("DELETE FROM allocations WHERE party_member_id = ?", (m["id"],))
        alloc_id = execute_db("INSERT INTO allocations (party_member_id, alcohol_id, allocated_at) VALUES (?, ?, ?)", (m["id"], alcohol_id, allocated_at))
        allocations_created.append({
            "alloc_id": alloc_id,
            "member_id": m["id"],
            "alcohol_id": alcohol_id
        })

    return jsonify({"allocations": allocations_created}), 200

@app.route("/api/party/<string:code>/compute-bill", methods=["POST"])
def compute_bill(code):
    body = request.get_json() or {}
    split = body.get("split", "individual")
    if split not in ("individual", "equal"):
        return jsonify({"error": "split must be 'individual' or 'equal'"}), 400

    party = query_db("SELECT * FROM parties WHERE code = ?", (code,), one=True)
    if not party:
        return jsonify({"error": "Party not found"}), 404

    members_rows = query_db("SELECT pm.*, u.name as user_name FROM party_members pm LEFT JOIN users u ON pm.user_id = u.id WHERE pm.party_id = ?", (party["id"],))
    per_member = []
    total = 0.0
    # gather allocations
    for m in members_rows:
        alloc_row = query_db("SELECT alcohol_id FROM allocations WHERE party_member_id = ?", (m["id"],), one=True)
        if alloc_row:
            alcohol = get_alcohol_by_id(alloc_row["alcohol_id"])
            if alcohol:
                price = float(alcohol.get("price", 0.0))
                total += price
                per_member.append({
                    "member_id": m["id"],
                    "name": m["display_name"],
                    "allocated": f"{alcohol.get('name')}",
                    "amount_due": round(price, 2)
                })
            else:
                per_member.append({
                    "member_id": m["id"],
                    "name": m["display_name"],
                    "allocated": None,
                    "amount_due": 0.0
                })
        else:
            # no allocation => 0
            per_member.append({
                "member_id": m["id"],
                "name": m["display_name"],
                "allocated": None,
                "amount_due": 0.0
            })

    total = round(total, 2)
    if split == "individual":
        response = {
            "total": total,
            "split": "individual",
            "per_member": per_member
        }
    else:
        # equal split among all joined members (count all members)
        member_count = len(members_rows)
        if member_count == 0:
            per_each = 0.0
        else:
            per_each = round(total / member_count, 2)
        # override amounts
        per_member_equal = []
        for m in members_rows:
            per_member_equal.append({
                "member_id": m["id"],
                "name": m["display_name"],
                "allocated": None,  # still show allocated on separate payloads; here optional
                "amount_due": per_each
            })
        response = {
            "total": total,
            "split": "equal",
            "per_member": per_member_equal
        }

    return jsonify(response), 200

@app.route("/api/party/<string:code>/publish", methods=["POST"])
def publish_party(code):
    party = query_db("SELECT * FROM parties WHERE code = ?", (code,), one=True)
    if not party:
        return jsonify({"error": "Party not found"}), 404
    execute_db("UPDATE parties SET published = 1 WHERE id = ?", (party["id"],))
    return jsonify({"status": "published"}), 200

# Optional: mark paid for a member
@app.route("/api/party/<string:code>/member/<int:member_id>/paid", methods=["POST"])
def mark_member_paid(code, member_id):
    body = request.get_json() or {}
    paid = body.get("paid", True)
    party = query_db("SELECT * FROM parties WHERE code = ?", (code,), one=True)
    if not party:
        return jsonify({"error": "Party not found"}), 404
    pm = query_db("SELECT * FROM party_members WHERE id = ? AND party_id = ?", (member_id, party["id"]), one=True)
    if not pm:
        return jsonify({"error": "Member not found in party"}), 404
    execute_db("UPDATE party_members SET paid = ? WHERE id = ?", (1 if paid else 0, member_id))
    return jsonify({"status": "ok"}), 200

# Error handling for nicer responses
@app.errorhandler(400)
def bad_request(e):
    return jsonify({"error": getattr(e, "description", "Bad Request")}), 400

@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": getattr(e, "description", "Not Found")}), 404

# ---------- CLI ----------
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--init-db", action="store_true", help="Initialize DB")
    parser.add_argument("--drop-db", action="store_true", help="Drop existing DB and init")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5002)
    args = parser.parse_args()

    if args.init_db:
        init_db(drop=args.drop_db)
        # ensure sample alcohols exist
        if not os.path.exists(ALCOHOLS_PATH):
            print("Missing data/alcohols.json — please put it there (sample provided).")
        exit(0)

    # ensure DB exists
    if not os.path.exists(DB_PATH):
        print("DB not found — initializing DB.")
        init_db(drop=False)

    # preload alcohols
    try:
        ALCOHOLS_CACHE = load_alcohols()
    except Exception as ex:
        print("Warning: Could not load alcohols.json:", ex)
        ALCOHOLS_CACHE = []

    print(f"Starting server on {args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=True)
