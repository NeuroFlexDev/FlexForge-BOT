import gspread
import json
import logging
from yookassa import Configuration, Payment

from config import GOOGLE_CREDENTIALS_JSON, YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Google Sheets integration
def get_google_sheet_client():
    try:
        gc = gspread.service_account_from_dict(GOOGLE_CREDENTIALS_JSON)
        return gc
    except Exception as e:
        logging.error(f"Error initializing Google Sheets client: {e}")
        return None

class GoogleSheetsManager:
    def __init__(self, spreadsheet_name):
        self.client = get_google_sheet_client()
        if not self.client:
            raise Exception("Failed to initialize Google Sheets client.")
        self.spreadsheet = self.client.open(spreadsheet_name)

    def get_catalog(self):
        try:
            worksheet = self.spreadsheet.worksheet("Catalog")
            records = worksheet.get_all_records()
            return records
        except Exception as e:
            logging.error(f"Error reading catalog from Google Sheets: {e}")
            return []

    def append_order(self, order_data):
        try:
            worksheet = self.spreadsheet.worksheet("Orders")
            worksheet.append_row(order_data)
            return True
        except Exception as e:
            logging.error(f"Error appending order to Google Sheets: {e}")
            return False

    def get_user_id_from_order(self, order_id):
        try:
            worksheet = self.spreadsheet.worksheet("Orders")
            cell = worksheet.find(str(order_id), in_column=1) # Assuming order_id is in the first column
            if cell:
                # Assuming user_id is in the second column
                user_id = worksheet.cell(cell.row, 2).value
                return int(user_id)
            return None
        except Exception as e:
            logging.error(f"Error getting user_id for order {order_id}: {e}")
            return None

    def update_order_status(self, order_id, status):
        try:
            worksheet = self.spreadsheet.worksheet("Orders")
            # Assuming 'ID_заказа' is in the first column
            cell = worksheet.find(str(order_id), in_column=1)
            if cell:
                # Assuming 'Статус' is in the 10th column after adding the user link column
                worksheet.update_cell(cell.row, 10, status)
                return True
            return False
        except Exception as e:
            logging.error(f"Error updating order status in Google Sheets: {e}")
            return False

# Yookassa integration
Configuration.account_id = YOOKASSA_SHOP_ID
Configuration.secret_key = YOOKASSA_SECRET_KEY

def create_yookassa_payment(amount, description, order_id, return_url):
    try:
        payment = Payment.create({
            "amount": {
                "value": str(float(amount)),
                "currency": "RUB"
            },
            "confirmation": {
                "type": "redirect",
                "return_url": return_url
            },
            "capture": True,
            "description": description,
            "metadata": {
                "order_id": order_id
            }
        },
        idempotency_key=str(order_id))
        return payment
    except Exception as e:
        logging.error(f"Error creating Yookassa payment: {e}")
        return None

def get_yookassa_payment_status(payment_id):
    try:
        payment = Payment.find_one(payment_id)
        return payment
    except Exception as e:
        logging.error(f"Error getting Yookassa payment status: {e}")
        return None
