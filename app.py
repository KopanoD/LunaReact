import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# Strict AI Agent Allowlist: The voice agent & chatbot can ONLY offer/call numbers defined inside this app.
ALLOWED_NUMBERS = {
    "0679534796": {
        "name": "Designated Emergency Line",
        "display": "0679534796",
        "e164": "+27679534796",
    },
    "0861322322": {
        "name": "Lifeline South Africa",
        "display": "0861 322 322",
        "e164": "+27861322322",
    },
    "0800428428": {
        "name": "GBV Command Centre",
        "display": "0800 428 428",
        "e164": "+27800428428",
    },
    "0800001005": {
        "name": "National Shelter Helpline",
        "display": "0800 001 005",
        "e164": "+27800001005",
    },
    "10111": {
        "name": "SAPS Emergency Police",
        "display": "10111",
        "e164": "10111",
    },
    "112": {
        "name": "Mobile Emergency",
        "display": "112",
        "e164": "112",
    },
    "116": {
        "name": "Childline South Africa",
        "display": "116",
        "e164": "116",
    },
    "0800567567": {
        "name": "SADAG Suicide Crisis Line",
        "display": "0800 567 567",
        "e164": "+27800567567",
    },
}

URGENCY_CATALOG = {
    "low": {
        "rank": 1,
        "label": "Level 1 — Low Risk (Verbal / Emotional Abuse)",
        "default_number": "0679534796",
    },
    "medium": {
        "rank": 2,
        "label": "Level 2 — Medium Risk (Physical Threats / Control)",
        "default_number": "0679534796",
    },
    "high": {
        "rank": 3,
        "label": "Level 3 — High Risk (Physical Abuse / Shelter)",
        "default_number": "0679534796",
    },
    "critical": {
        "rank": 4,
        "label": "Level 4 — Critical (Sexual Assault / Rape / Life Danger)",
        "default_number": "0679534796",
    },
}

CHAT_SCENARIOS = [
    {
        "id": "critical",
        "keywords": [
            "rape", "sexual assault", "raped", "molest", "forced me", "weapon",
            "knife", "gun", "kill me", "choking", "bleeding", "life danger", "attacking me"
        ],
        "urgency": "critical",
        "urgency_label": "Level 4 — Critical Emergency",
        "title": "Immediate Safety & Sexual / Severe Assault Support",
        "reply": (
            "Your safety comes first right now. If you can move away from the person to a safe room, "
            "neighbour, clinic, or public space, do that immediately."
        ),
        "steps": [
            "Move to a safe location or lockable room with an exit if possible.",
            "If sexual assault occurred, try not to shower, wash, or change clothes before a medical exam if you may report it—and seek medical care within 72 hours (clinics / Thuthuzela Care Centres provide free PEP & support).",
            "Call emergency services or your designated contact right away, or shout your Level 4 safeword."
        ],
        "helpline_keys": ["10111", "0800428428", "0679534796"],
        "can_trigger_sos": True,
    },
    {
        "id": "physical",
        "keywords": [
            "hit", "hitting", "slap", "punch", "beat", "beating", "shove", "push",
            "physical", "shelter", "kick out", "unsafe at home", "hurt me", "threatened to hit"
        ],
        "urgency": "high",
        "urgency_label": "Level 3 — High Risk (Physical Abuse / Shelter)",
        "title": "Handling Physical Abuse & Finding Safe Shelter",
        "reply": (
            "Physical violence or threats to hurt you are never okay. Focus on creating physical distance "
            "and reaching safe support."
        ),
        "steps": [
            "Avoid enclosed rooms without exits (like bathrooms or kitchens where hard objects are nearby).",
            "If safe to leave, take your ID, phone, charger, keys, and essential medication.",
            "Contact the National Shelter Helpline for 24/7 emergency accommodation or SAPS if violence is happening now."
        ],
        "helpline_keys": ["0800001005", "10111", "0679534796"],
        "can_trigger_sos": True,
    },
    {
        "id": "verbal",
        "keywords": [
            "verbal", "yell", "yelling", "scream", "screaming", "shout", "shouting",
            "insult", "insults", "name calling", "swear", "humiliate", "belittle",
            "gaslight", "put me down", "curse", "arguing", "toxic words", "minor"
        ],
        "urgency": "low",
        "urgency_label": "Level 1 — Low Risk (Verbal / Emotional Incident)",
        "title": "How to Handle Verbal Abuse & Emotional Incidents",
        "reply": (
            "Verbal abuse (yelling, insults, humiliation, or constant blaming) is still harmful, even when "
            "it is non-physical. You do not have to argue back to prove your worth."
        ),
        "steps": [
            "De-escalate safely: Keep your voice calm and brief (e.g., 'I'm going to step away until we can speak calmly') and move to another room or go for a short walk if safe.",
            "Do not get pulled into defending every accusation—protect your energy rather than trying to 'win' an angry argument.",
            "Keep a private note of dates and what was said (not on a shared device) so you can recognise patterns.",
            "Talk confidentially with a trained counsellor at Lifeline or the GBV Command Centre to plan boundaries."
        ],
        "helpline_keys": ["0861322322", "0800428428", "0679534796"],
        "can_trigger_sos": False,
    },
    {
        "id": "control",
        "keywords": [
            "control", "controlling", "password", "phone", "track", "location", "stalk",
            "stalking", "money", "financial", "isolate", "friends", "family", "jealous", "threat"
        ],
        "urgency": "medium",
        "urgency_label": "Level 2 — Medium Risk (Control / Threats)",
        "title": "Handling Digital, Financial & Emotional Control",
        "reply": (
            "Monitoring your phone, demanding passwords, isolating you from loved ones, or withholding money "
            "are warning signs of controlling behaviour."
        ),
        "steps": [
            "On a safe device, review WhatsApp Linked Devices and turn on two-factor authentication (2FA).",
            "Check location-sharing settings in Google Maps and social apps.",
            "Keep a backup copy or photo of your ID and bank details with someone you trust.",
            "Speak to the GBV Command Centre for free guidance on setting safe boundaries."
        ],
        "helpline_keys": ["0800428428", "0861322322", "0679534796"],
        "can_trigger_sos": False,
    },
    {
        "id": "mental_health",
        "keywords": [
            "panic", "anxiety", "anxious", "depressed", "depression", "overwhelmed",
            "stress", "stressed", "cry", "crying", "suicide", "self harm", "hopeless", "scared"
        ],
        "urgency": "low",
        "urgency_label": "Level 1 — Emotional & Mental Health Support",
        "title": "Calming Panic, Stress & Emotional Distress",
        "reply": (
            "You are not alone, and it is okay to feel overwhelmed. Let's slow things down one step at a time."
        ),
        "steps": [
            "Slow breathing: Inhale for 4 seconds, hold for 4 seconds, and exhale slowly for 6 seconds.",
            "Ground yourself: Name 3 things you can see, 2 things you can touch, and 1 sound you hear.",
            "Reach out right away to SADAG or Lifeline—free 24/7 counsellors are ready to listen without judgement."
        ],
        "helpline_keys": ["0800567567", "0861322322", "0679534796"],
        "can_trigger_sos": False,
    },
    {
        "id": "youth",
        "keywords": [
            "child", "teen", "school", "bully", "bullying", "parent", "parents", "minor", "kid", "student"
        ],
        "urgency": "medium",
        "urgency_label": "Youth & Student Support",
        "title": "Support for Young People, Bullying & Home Conflict",
        "reply": (
            "If you are a young person facing bullying, verbal abuse, or feeling unsafe at home or school, "
            "you deserve support from a safe adult."
        ),
        "steps": [
            "Tell a trusted teacher, school counsellor, nurse, or relative what is happening.",
            "Save screenshots of cyberbullying before blocking the person.",
            "Call Childline South Africa free on 116 anytime—they help youth confidentially 24/7."
        ],
        "helpline_keys": ["116", "0800428428", "0679534796"],
        "can_trigger_sos": False,
    },
]


def normalize_app_number(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("27") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits


def build_helplines_payload(keys):
    items = []
    for k in keys:
        if k in ALLOWED_NUMBERS:
            info = ALLOWED_NUMBERS[k]
            items.append(
                {
                    "number": k,
                    "display": info["display"],
                    "name": info["name"],
                }
            )
    return items


def analyze_chat_message(user_text):
    text = str(user_text or "").lower().strip()
    if not text:
        return {
            "urgency": "low",
            "urgency_label": "Guidance Assistant",
            "title": "How Can I Help Today?",
            "reply": (
                "Tell me what happened—for example, verbal abuse, yelling, controlling behaviour, "
                "anxiety, threats, or an urgent emergency—and I will share practical steps and the right helplines."
            ),
            "steps": [
                "Ask: 'How do I handle verbal abuse?'",
                "Ask: 'My partner is controlling my phone or money'",
                "Ask: 'I feel overwhelmed or unsafe'"
            ],
            "helplines": build_helplines_payload(["0861322322", "0800428428", "0679534796"]),
            "can_trigger_sos": False,
        }

    best_match = None
    best_score = 0
    for scenario in CHAT_SCENARIOS:
        score = sum(1 for kw in scenario["keywords"] if kw in text)
        if score > best_score:
            best_score = score
            best_match = scenario

    if best_match:
        return {
            "urgency": best_match["urgency"],
            "urgency_label": best_match["urgency_label"],
            "title": best_match["title"],
            "reply": best_match["reply"],
            "steps": best_match["steps"],
            "helplines": build_helplines_payload(best_match["helpline_keys"]),
            "can_trigger_sos": best_match["can_trigger_sos"],
        }

    # General supportive fallback
    return {
        "urgency": "low",
        "urgency_label": "General Guidance & Helplines",
        "title": "Handling an Uncomfortable or Harmful Incident",
        "reply": (
            "Even when an incident feels minor, your boundaries and emotional safety matter. "
            "Here are safe first steps and confidential South African helplines you can speak with:"
        ),
        "steps": [
            "Create space: Step away from the conversation or room if things feel tense.",
            "Set a short, clear boundary without getting drawn into an argument.",
            "Reach out to Lifeline (0861 322 322) or the GBV Command Centre (0800 428 428) for confidential advice."
        ],
        "helplines": build_helplines_payload(["0861322322", "0800428428", "0800567567", "0679534796"]),
        "can_trigger_sos": False,
    }


# Zero-footprint + Strict Least-Privilege Sandbox Headers
@app.after_request
def add_security_headers(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    response.headers["Permissions-Policy"] = (
        "camera=(), geolocation=(), usb=(), bluetooth=(), payment=(), microphone=(self)"
    )
    return response


def twilio_configured():
    return all(
        os.environ.get(k)
        for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER")
    )


def place_twilio_call(to_e164, spoken_alert):
    sid = os.environ["TWILIO_ACCOUNT_SID"].strip()
    token = os.environ["TWILIO_AUTH_TOKEN"].strip()
    from_number = os.environ["TWILIO_FROM_NUMBER"].strip()

    twiml = f"<Response><Say voice='alice'>{spoken_alert}</Say></Response>"
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json"
    payload = urllib.parse.urlencode(
        {"To": to_e164, "From": from_number, "Twiml": twiml}
    ).encode("utf-8")

    auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/capabilities", methods=["GET"])
def api_capabilities():
    live = twilio_configured()
    return jsonify(
        {
            "twilio_enabled": live,
            "mode": "LIVE_CARRIER_CALL" if live else "DEMO_SIMULATOR",
            "primary_number": "0679534796",
            "sandbox_enforced": True,
            "allowed_numbers": [
                {"number": k, "name": v["name"], "display": v["display"]}
                for k, v in ALLOWED_NUMBERS.items()
            ],
        }
    )


@app.route("/api/chatbot", methods=["POST"])
def api_chatbot():
    data = request.get_json(silent=True) or {}
    user_message = str(data.get("message", ""))[:500]
    result = analyze_chat_message(user_message)
    return jsonify({"ok": True, **result})


@app.route("/api/sos-dispatch", methods=["POST"])
def api_sos_dispatch():
    data = request.get_json(silent=True) or {}
    urgency = str(data.get("urgency", "critical")).lower().strip()
    if urgency not in URGENCY_CATALOG:
        urgency = "critical"

    meta = URGENCY_CATALOG[urgency]
    safeword = str(data.get("safeword", "Voice Trigger")).strip()[:60]
    requested_raw = data.get("destination_number") or meta["default_number"]
    normalized_num = normalize_app_number(requested_raw)

    # Enforce AI Agent Phone Sandbox: reject any number not explicitly defined inside the app
    if normalized_num not in ALLOWED_NUMBERS:
        return (
            jsonify(
                {
                    "ok": False,
                    "blocked": True,
                    "message": "Blocked by AI Agent Sandbox: Only approved in-app phone numbers may be called.",
                }
            ),
            403,
        )

    approved = ALLOWED_NUMBERS[normalized_num]
    demo_mode = bool(data.get("demo_mode", True))
    speaker_permitted = bool(data.get("speaker_permitted", False))

    effective_key = "0679534796" if demo_mode else normalized_num
    effective_target = ALLOWED_NUMBERS[effective_key]

    dispatch_id = f"LR-{uuid.uuid4().hex[:6].upper()}"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    print("\n" + "=" * 58)
    print(f"[LUNAREACT AI AGENT SOS DISPATCH] ID: {dispatch_id} | {timestamp}")
    print(f"  Urgency          : {meta['label']}")
    print(f"  Safeword         : {safeword}")
    print(f"  Requested Line   : {approved['name']} ({approved['display']})")
    print(f"  Routed Call Line : {effective_target['name']} ({effective_target['display']})")
    print(f"  Speaker Granted  : {speaker_permitted}")
    print(f"  Sandbox Verified : True (In-app allowlist only)")
    print("=" * 58 + "\n", flush=True)

    if twilio_configured():
        alert_msg = (
            f"LunaReact emergency alert. {meta['label']}. "
            f"Safeword detected. Calling {effective_target['name']}."
        )
        try:
            call_resp = place_twilio_call(effective_target["e164"], alert_msg)
            return jsonify(
                {
                    "ok": True,
                    "dispatch_id": dispatch_id,
                    "timestamp": timestamp,
                    "urgency": urgency,
                    "urgency_label": meta["label"],
                    "destination_name": effective_target["name"],
                    "routed_number": effective_target["display"],
                    "routed_e164": effective_target["e164"],
                    "mode": "LIVE_CARRIER_CALL",
                    "call_sid": call_resp.get("sid", ""),
                    "message": f"Live voice call initiated to {effective_target['display']}.",
                }
            )
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="ignore")
            return (
                jsonify(
                    {
                        "ok": False,
                        "dispatch_id": dispatch_id,
                        "mode": "CARRIER_ERROR",
                        "message": f"Carrier error ({err.code}): {err_body[:160]}",
                    }
                ),
                502,
            )
        except Exception as err:
            return (
                jsonify(
                    {
                        "ok": False,
                        "dispatch_id": dispatch_id,
                        "mode": "CARRIER_ERROR",
                        "message": f"Carrier call failed: {str(err)}",
                    }
                ),
                502,
            )

    return jsonify(
        {
            "ok": True,
            "dispatch_id": dispatch_id,
            "timestamp": timestamp,
            "urgency": urgency,
            "urgency_label": meta["label"],
            "destination_name": effective_target["name"],
            "routed_number": effective_target["display"],
            "routed_e164": effective_target["e164"],
            "mode": "DEMO_SIMULATOR",
            "message": f"Dispatched to {effective_target['display']} (device dialer + speaker alert active).",
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)