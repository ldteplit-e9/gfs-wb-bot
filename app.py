import os, re, requests
from flask import Flask, request
from slack_bolt import App
from slack_bolt.adapter.flask import SlackRequestHandler

# ----- ENV -----
SLACK_BOT_TOKEN = os.environ["SLACK_BOT_TOKEN"]
SLACK_SIGNING_SECRET = os.environ["SLACK_SIGNING_SECRET"]
WEALTHBOX_BASE = os.getenv("WEALTHBOX_BASE", "https://api.wealthbox.com")
WEALTHBOX_TOKEN = os.environ["WEALTHBOX_TOKEN"]

# ----- SLACK APP (Bolt) -----
app = App(token=SLACK_BOT_TOKEN, signing_secret=SLACK_SIGNING_SECRET)
flask_app = Flask(__name__)
handler = SlackRequestHandler(app)

# ----- Wealthbox helpers -----
def wb_headers():
    return {
        "Authorization": f"Bearer {WEALTHBOX_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

def wb_create_contact(first_name, last_name, email=None, phone=None, tags=None):
    payload = {"first_name": first_name, "last_name": last_name or " "}
    if email: payload["emails"] = [{"address": email, "is_primary": True}]
    if phone: payload["phones"] = [{"number": phone, "is_primary": True}]
    if tags:  payload["tags"] = tags
    r = requests.post(f"{WEALTHBOX_BASE}/v1/contacts", headers=wb_headers(), json=payload, timeout=15)
    r.raise_for_status()
    return r.json()

def wb_create_task(subject, description=None, due_date=None, contact_id=None, assignee_id=None):
    payload = {"subject": subject}
    if description: payload["description"] = description
    if due_date: payload["due_date"] = due_date      # YYYY-MM-DD
    if contact_id: payload["contact_id"] = contact_id
    if assignee_id: payload["assignee_id"] = assignee_id
    r = requests.post(f"{WEALTHBOX_BASE}/v1/tasks", headers=wb_headers(), json=payload, timeout=15)
    r.raise_for_status()
    return r.json()

def wb_create_note(body, contact_id=None):
    payload = {"body": body}
    if contact_id: payload["contact_id"] = contact_id
    r = requests.post(f"{WEALTHBOX_BASE}/v1/notes", headers=wb_headers(), json=payload, timeout=15)
    r.raise_for_status()
    return r.json()

# ----- Slash: /wb-contact -----
@app.command("/wb-contact")
def create_contact_cmd(ack, say, command):
    ack()
    text = (command.get("text") or "").strip()
    if not text:
        return say("Usage: `/wb-contact First Last, email@x.com, 555-123-4567, tags: lead Tremco`")
    parts = [p.strip() for p in text.split(",")]
    name = parts[0]
    first, last = (name.split(" ", 1) + [""])[:2]
    email = phone = None
    tags = []
    for p in parts[1:]:
        if p.lower().startswith("tags:"):
            tags = re.split(r"\s+", p.split(":", 1)[1].strip())
        elif "@" in p:
            email = p
        elif re.sub(r"\D", "", p):
            phone = p
    try:
        c = wb_create_contact(first, last, email=email, phone=phone, tags=tags or None)
        url = (c.get("contact") or {}).get("url", "")
        say(f"✅ Created Wealthbox contact *{first} {last}* {f'(<{url}|open>)' if url else ''}")
    except requests.HTTPError as e:
        say(f"❌ Contact error: `{e.response.status_code}` {e.response.text[:180]}")

# ----- Slash: /wb-task -----
@app.command("/wb-task")
def create_task_cmd(ack, say, command):
    ack()
    text = (command.get("text") or "").strip()
    if not text:
        return say("Usage: `/wb-task Subject, due: YYYY-MM-DD`")
    m = re.search(r"due:\s*(\d{4}-\d{2}-\d{2})", text, re.I)
    due = m.group(1) if m else None
    subject = re.sub(r"due:\s*\d{4}-\d{2}-\d{2}", "", text, flags=re.I).strip(", ").strip()
    try:
        t = wb_create_task(subject, due_date=due)
        url = (t.get("task") or {}).get("url", "")
        say(f"📝 Task created: *{subject}* {f'(<{url}|open>)' if url else ''}")
    except requests.HTTPError as e:
        say(f"❌ Task error: `{e.response.status_code}` {e.response.text[:180]}")

# ----- Message action: Add to Wealthbox Note -----
@app.action("add_to_wealthbox_note")
def add_to_note(ack, body, say):
    ack()
    msg = body.get("message", {})
    text = msg.get("text", "")
    try:
        wb_create_note(body=text)
        say("📎 Saved message to Wealthbox as a note.")
    except requests.HTTPError as e:
        say(f"❌ Note error: `{e.response.status_code}` {e.response.text[:180]}")

# ----- Slack events endpoint -----
@flask_app.route("/slack/events", methods=["POST"])
def slack_events():
    return handler.handle(request)

if __name__ == "__main__":
    flask_app.run(host="0.0.0.0", port=int(os.getenv("PORT", "3000")))

