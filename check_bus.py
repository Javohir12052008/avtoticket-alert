from datetime import datetime, timedelta, timezone
import json
import os
import requests

API_URL = "https://wapi.avtoticket.uz/api/api-trips"
END_DATE = "2026-12-31"
STATE_FILE = "seen_state.json"
BOOKING_BASE_URL = "https://avtoticket.uz/trips/1726/1722401"
TASHKENT_TZ = timezone(timedelta(hours=5))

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


def send_telegram(message: str) -> None:
  url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
  # Telegram hard limit is 4096 chars per message
  for i in range(0, len(message), 3900):
    chunk = message[i : i + 3900]
    r = requests.post(
        url,
        json={"chat_id": TG_CHAT_ID, "text": chunk, "parse_mode": "HTML"},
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


def fetch_range(start_date: str, days: int) -> list[dict]:
  payload = {
      "date": start_date,
      "from": "1726",
      "to": "1722401",
      "days": days,
  }
  r = requests.post(API_URL, headers=HEADERS, json=payload, timeout=20)
  if r.status_code == 401:
    send_telegram(
        "⚠️ Avtoticket Bearer token expired (401). Grab a fresh one from"
        " DevTools and update AVTOTICKET_TOKEN."
    )
    return []
  r.raise_for_status()

  body = r.json()
  if not body.get("success"):
    print("API returned success=false:", body)
    return []
  return body.get("data", [])


def main() -> None:
  today_dt = datetime.now(TASHKENT_TZ).date()
  end_dt = datetime.strptime(END_DATE, "%Y-%m-%d").date()
  if today_dt > end_dt:
    print("Past 2026-12-31; nothing to check.")
    return

  # Query in chunks of 5 days so we cover today..2026-12-31 even if API caps `days`
  days_by_name = {}
  cursor = today_dt
  while cursor <= end_dt:
    remaining = (end_dt - cursor).days + 1
    chunk_days = min(5, remaining)
    for day in fetch_range(cursor.isoformat(), chunk_days):
      name = day.get("name")
      if name and today_dt.isoformat() <= name <= END_DATE:
        days_by_name[name] = day
    cursor += timedelta(days=5)

  if not days_by_name:
    print("No data returned (or token expired).")
    return

  state = load_state()
  known_ids = set(state.get("known_ids", []))
  last_seats = state.get("last_seats", {})
  alerts = []
  summary_lines = []

  for day_name in sorted(days_by_name.keys()):
    trips = days_by_name[day_name].get("trips", [])
    if trips:
      summary_lines.append(f"<b>{day_name}</b> ({len(trips)} trips):")

    for trip in trips:
      tid = trip["id"]
      dep = trip["departure_at"][11:16]
      seats = trip["seats"]
      sold = trip["sold_seats"]
      free = seats - sold
      bus = trip["bus_model_name"]
      price = trip["price"]
      prev_free = last_seats.get(str(tid), 0)

      summary_lines.append(f"• {dep} ({bus}): {free} free")

      if tid not in known_ids:
        alerts.append(
            f"🆕 <b>New trip!</b> {day_name} {dep} ({bus})\n"
            f"Free: <b>{free}</b>/{seats} | {price:,} sum | ID {tid}\n"
            f"{BOOKING_BASE_URL}/{day_name}"
        )
        known_ids.add(tid)
      elif free > 0 and free != prev_free:
        alerts.append(
            f"🎟 <b>Seats opened!</b> {day_name} {dep} ({bus})\n"
            f"Free: <b>{free}</b>/{seats} | {price:,} sum | ID {tid}\n"
            f"{BOOKING_BASE_URL}/{day_name}"
        )

      last_seats[str(tid)] = free

  is_manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"

  if alerts:
    send_telegram("\n\n".join(alerts))
    print(f"Sent {len(alerts)} alert(s).")
  elif is_manual:
    header = f"✅ <b>Multi-day check OK</b> ({today_dt.isoformat()} → {END_DATE})\n"
    body_text = (
        "\n".join(summary_lines)
        if summary_lines
        else "No trips listed in this range."
    )
    send_telegram(f"{header}{body_text}")
    print("Manual multi-day summary sent.")
  else:
    print(f"No new trips or open seats for {today_dt.isoformat()}..{END_DATE}.")

  state["known_ids"] = sorted(known_ids)
  state["last_seats"] = last_seats
  save_state(state)


if __name__ == "__main__":
  main()
