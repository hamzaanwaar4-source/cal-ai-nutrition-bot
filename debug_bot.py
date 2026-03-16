import os
import requests
from dotenv import load_dotenv

load_dotenv()

token = os.getenv('TELEGRAM_BOT_TOKEN')
if not token:
    print("No token")
    exit(1)

url = f"https://api.telegram.org/bot{token}/getMe"
try:
    print(f"Checking {url}...")
    resp = requests.get(url, timeout=10)
    print(f"Status: {resp.status_code}")
    print(f"Body: {resp.text}")
    
    # Check webhook status
    wh_url = f"https://api.telegram.org/bot{token}/getWebhookInfo"
    print(f"Checking Webhook: {wh_url}...")
    resp = requests.get(wh_url, timeout=10)
    print(f"Webhook Status: {resp.status_code}")
    print(f"Webhook Body: {resp.text}")
    
except Exception as e:
    print(f"Error: {e}")
