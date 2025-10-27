import os
from dotenv import load_dotenv
import json

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
GOOGLE_CREDENTIALS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH")
YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID")
YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY")
OWNER_ID = os.getenv("OWNER_ID")

# Load Google Credentials from file
GOOGLE_CREDENTIALS_JSON = None
if GOOGLE_CREDENTIALS_PATH:
    try:
        with open(GOOGLE_CREDENTIALS_PATH, "r") as f:
            GOOGLE_CREDENTIALS_JSON = json.load(f)
    except FileNotFoundError:
        raise FileNotFoundError(f"Google credentials file not found at {GOOGLE_CREDENTIALS_PATH}")
    except json.JSONDecodeError:
        raise ValueError(f"Invalid JSON in Google credentials file at {GOOGLE_CREDENTIALS_PATH}")

# Ensure all required environment variables are set
if not all([BOT_TOKEN, GOOGLE_CREDENTIALS_JSON, YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY, OWNER_ID]):
    raise ValueError("One or more environment variables are not set or Google credentials are invalid. Please check your .env file and credentials path.")