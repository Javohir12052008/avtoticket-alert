import json
import os
import requests

API_URL = "https://wapi.avtoticket.uz/api/api-trips"
TARGET_DATE = "2026-12-24"
STATE_FILE = "seen_state.json"
BOOKING_URL = "https://avtoticket.uz/trips/1726/1722401/2026-12-24"

BEARER_TOKEN = os.environ["AVTOTICKET_TOKEN"]
TG_BOT_TOKEN = os.environ["TG_BOT_TOKEN"]
TG_CHAT_ID = os.environ["TG_CHAT_ID"]

HEADERS = {
    "accept": "application/json, text/plain, */*",
    "accept-language": "ru",
    "authorization": f"Bearer {BEARER_TOKEN}",
    "content-type": "application/json",
    "origin": "https://avtoticket.uz",
    "referer": "https://avtoticket.uz/",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/159.0.0.0 Safari/537.36"
    ),
}

PAYLOAD = {
    "date": TARGET_DATE,
    "from": "1726",
    "to": "1722401",
    "days": 3,
}


def send_telegram(message: str) -> None:
  url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
  r = requests.post(
      url,
      json={"chat_id": TG_CHAT_ID, "text": message, "parse_mode": "HTML"},
      timeout=15,
  )
  r.raise_for_status()


def load_state() -> dict:
  if os.path.exists(STATE_FILE):
    with open(STATE_FILE, "r", encoding="utf-8") as f:
      return json.load(f)
  return {"known_ids": [130706, 130696, 130602], "last_seats": {}}


def save_state(state: dict) -> None:
  with open(STATE_FILE, "w", encoding="utf-8") as f:
    json.dump(state, f, indent=2)


def main() -> None:
  r = requests.post(API_URL, headers=HEADERS, json=PAYLOAD, timeout=20)
  if r.status_code == 401:
    send_telegram(
        "⚠️ Avtoticket Bearer token expired (401). Grab a fresh one from"
        " DevTools and update AVTOTICKET_TOKEN."
    )
    return
  r.raise_for_status()

  body = r.json()
  if not body.get("success"):
    print("API returned success=false:", body)
    return

  state = load_state()
  known_ids = set(state.get("known_ids", []))
  last_seats = state.get("last_seats", {})
  alerts = []
  summary_lines = []

  for day in body.get("data", []):
    if day.get("name") != TARGET_DATE:
      continue

    for trip in day.get("trips", []):
      tid = trip["id"]
      dep = trip["departure_at"][11:16]
      seats = trip["seats"]
      sold = trip["sold_seats"]
      free = seats - sold
      bus = trip["bus_model_name"]
      price = trip["price"]
      prev_free = last_seats.get(str(tid), 0)

      summary_lines.append(f"• {dep} ({bus}): {free} free (ID {tid})")

      if tid not in known_ids:
        alerts.append(
            f"🆕 <b>New trip!</b> {TARGET_DATE} {dep} ({bus})\n"
            f"Free: <b>{free}</b>/{seats} | {price:,} sum | ID {tid}"
        )
        known_ids.add(tid)
      elif free > 0 and free != prev_free:
        alerts.append(
            f"🎟 <b>Seats opened!</b> {TARGET_DATE} {dep} ({bus})\n"
            f"Free: <b>{free}</b>/{seats} | {price:,} sum | ID {tid}"
        )

      last_seats[str(tid)] = free

  is_manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"

  if alerts:
    send_telegram("\n\n".join(alerts) + f"\n\n{BOOKING_URL}")
    print("Alert sent.")
  elif is_manual:
    header = f"✅ <b>Manual check OK</b> for {TARGET_DATE}\n"
    body_text = "\n".join(summary_lines) if summary_lines else "No trips listed."
    send_telegram(f"{header}{body_text}\n\n{BOOKING_URL}")
    print("Manual test message sent to Telegram.")
  else:
    print(f"No new trips or open seats for {TARGET_DATE}.")

  state["known_ids"] = sorted(known_ids)
  state["last_seats"] = last_seats
  save_state(state)


if __name__ == "__main__":
  main()
