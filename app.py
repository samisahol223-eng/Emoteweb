import json
import os
import threading
import urllib.parse
import http.client
from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)

# আপনার আসল API সার্ভার বা বট URL
UPSTREAM_API_BASE = "https://limon-emote-group-api.onrender.com"

# প্রতিটি worker thread-এর জন্য আলাদা persistent HTTPS connection
_UPSTREAM = urllib.parse.urlsplit(UPSTREAM_API_BASE)
_thread_local = threading.local()


def _get_upstream_connection():
    conn = getattr(_thread_local, "connection", None)
    if conn is None or conn.sock is None:
        conn = http.client.HTTPSConnection(
            _UPSTREAM.hostname,
            _UPSTREAM.port or 443,
            timeout=15,
        )
        _thread_local.connection = conn
    return conn


# ---------------- FRONTEND ROUTES ----------------
@app.route("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/emote-ids.js")
def emote_ids():
    return send_from_directory(BASE_DIR, "emote-ids.js")


@app.route("/assets/<path:filename>")
def assets(filename):
    return send_from_directory(os.path.join(BASE_DIR, "assets"), filename)


# ---------------- HELPER FUNCTION ----------------
def forward_to_upstream(endpoint, params):
    query = urllib.parse.urlencode(params)
    path = f"{_UPSTREAM.path.rstrip('/')}/{endpoint}?{query}"
    if not path.startswith("/"):
        path = "/" + path

    try:
        conn = _get_upstream_connection()
        conn.request(
            "GET",
            path,
            headers={
                "Accept": "application/json, text/plain, */*",
                "User-Agent": "LimonEmote/1.0",
                "Connection": "keep-alive",
            },
        )
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            if resp.status >= 400:
                data = {"error": raw or f"HTTP {resp.status}"}
            else:
                data = {"message": raw}

        return jsonify(data), resp.status

    except Exception as e:
        # ভাঙা connection পরের request-এ নতুন করে তৈরি হবে।
        conn = getattr(_thread_local, "connection", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            _thread_local.connection = None
        return jsonify({"error": f"Upstream API error: {str(e)}"}), 502


# ---------------- API 1: EMOTE ----------------
@app.route("/emote", methods=["GET"])
def api_emote():
    tc = request.args.get("tc", "").strip()
    emote_id = request.args.get("id", "").strip()

    uids = []
    for i in range(1, 6):
        val = request.args.get(f"uid{i}", "").strip()
        if val:
            uids.append((f"uid{i}", val))

    if not tc:
        return jsonify({"error": "Team Code (tc) is required!"}), 400
    if not emote_id or not emote_id.isdigit():
        return jsonify({"error": "Valid Emote ID is required!"}), 400
    if not uids:
        return jsonify({"error": "At least 1 Player UID is required!"}), 400
    if not all(val.isdigit() for _, val in uids):
        return jsonify({"error": "Invalid Player UID!"}), 400

    params = {"tc": tc, "id": emote_id}
    for key, val in uids:
        params[key] = val

    return forward_to_upstream("emote", params)


# ---------------- API 2: 5 PLAYER GROUP ----------------
@app.route("/group", methods=["GET"])
def api_group():
    uid = request.args.get("uid", "").strip()

    if not uid:
        return jsonify({"error": "Free Fire UID is required!"}), 400
    if not uid.isdigit():
        return jsonify({"error": "Invalid UID!"}), 400

    return forward_to_upstream("group", {"uid": uid})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True, use_reloader=False)
