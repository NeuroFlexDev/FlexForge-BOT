from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
import logging
from datetime import datetime
from urllib.parse import urlparse, parse_qs

from states import OrderState
from utils import GoogleSheetsManager, create_yookassa_payment, get_yookassa_payment_status
from config import OWNER_ID
from pricing import router as pricing_router

router = Router()
router.include_router(pricing_router)

# Initialize Google Sheets Manager (assuming a fixed spreadsheet name for now)
gsheets_manager = GoogleSheetsManager("FlexForge Orders") # Replace with your spreadsheet name

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def normalize_image_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        return ""

    try:
        parsed = urlparse(url)
    except ValueError:
        return url

    if "drive.google.com" in parsed.netloc:
        # Handle /file/d/<ID>/view and similar
        path_parts = [part for part in parsed.path.split("/") if part]
        if len(path_parts) >= 3 and path_parts[0] == "file" and path_parts[1] == "d":
            file_id = path_parts[2]
            return f"https://drive.google.com/uc?export=view&id={file_id}"

        # Handle legacy formats like /open?id=<ID> or query parameter id=<ID>
        query = parse_qs(parsed.query)
        file_ids = query.get("id")
        if file_ids:
            return f"https://drive.google.com/uc?export=view&id={file_ids[0]}"

    return url

@router.message(CommandStart())
async def command_start_handler(message: Message, state: FSMContext) -> None:
    current_state = await state.get_state()
    logging.info(f"User {message.from_user.id} started the bot with state: {current_state}")
    if current_state == OrderState.waiting_for_payment:
        data = await state.get_data()
        payment_id = data.get("payment_id")
        order_id = data.get("order_id")
        if payment_id:
            payment = get_yookassa_payment_status(payment_id)
            if payment and payment.status == 'succeeded':
                if order_id:
                    gsheets_manager.update_order_status(order_id, "Оплачено")
                await message.answer("Ваш заказ успешно оплачен и принят в работу!")
                await state.clear()
                return
            else:
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="Проверить оплату", callback_data=f"check_payment_{payment_id}")]
                ])
                await message.answer("Ваш платеж еще не подтвержден. Нажмите кнопку ниже, чтобы проверить статус оплаты.", reply_markup=keyboard)
                return

    await state.clear()
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Своя модель → консультация", callback_data="consultation"),
            ],
            [
                InlineKeyboardButton(text="Из каталога", callback_data="from_catalog"),
            ],
            [
                InlineKeyboardButton(text="💰 Оценка стоимости", callback_data="pricing"),
            ],
        ]
    )
    await message.answer("Добро пожаловать в FlexForge! Выберите вариант:", reply_markup=keyboard)

@router.callback_query(F.data == "consultation")
async def consultation_callback_handler(callback: CallbackQuery):
    await callback.message.answer("Для консультации по вашей модели свяжитесь с @jesuisdetesteparlemondeentierrr")
    await callback.answer()

@router.callback_query(F.data == "from_catalog")
async def from_catalog_callback_handler(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("Загружаю каталог...")
    catalog = gsheets_manager.get_catalog()
    if not catalog:
        await callback.message.answer("Не удалось загрузить каталог. Попробуйте позже.")
        await callback.answer()
        return

    # Store catalog in FSM for later use
    await state.update_data(catalog=catalog, current_catalog_page=0)
    await send_catalog_page(callback.message, catalog, 0)
    await state.set_state(OrderState.choosing_model)
    await callback.answer()

async def send_catalog_page(message: Message, catalog: list, page: int):
    items_per_page = 6  # Adjust as needed
    start_index = page * items_per_page
    end_index = start_index + items_per_page
    page_items = catalog[start_index:end_index]

    if not page_items:
        await message.answer("Каталог пуст или достигнут конец.")
        return

    keyboard_buttons = []
    for item in page_items:
        keyboard_buttons.append([InlineKeyboardButton(text=f"{item['Название']} - {item['Цена (руб)']} руб.", callback_data=f"select_model_{item['ID']}")])

    # Add pagination buttons
    pagination_buttons = []
    if page > 0:
        pagination_buttons.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"catalog_page_{page - 1}"))
    if end_index < len(catalog):
        pagination_buttons.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"catalog_page_{page + 1}"))
    if pagination_buttons:
        keyboard_buttons.append(pagination_buttons)

    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    await message.answer("Выберите модель из каталога:", reply_markup=keyboard)

@router.callback_query(F.data.startswith("catalog_page_"))
async def catalog_pagination_handler(callback: CallbackQuery, state: FSMContext):
    page = int(callback.data.split("_")[1])
    data = await state.get_data()
    catalog = data.get("catalog")

    if catalog:
        await state.update_data(current_catalog_page=page)
        await send_catalog_page(callback.message, catalog, page)
    await callback.answer()

@router.callback_query(F.data.startswith("select_model_"), OrderState.choosing_model)
async def select_model_handler(callback: CallbackQuery, state: FSMContext):
    model_id = int(callback.data.split("_")[2])
    data = await state.get_data()
    catalog = data.get("catalog")
    selected_model = next((item for item in catalog if item['ID'] == model_id), None)

    if selected_model:
        await state.update_data(selected_model=selected_model)
        image_url = (selected_model.get('Изображение') or "").strip()
        normalized_image_url = normalize_image_url(image_url)
        description = (selected_model.get('Описание') or "").strip()
        material_info = selected_model.get('Материал', "").strip()
        caption_parts = [
            f"<b>{selected_model['Название']}</b>",
        ]
        if description:
            caption_parts.append(description)
        caption_parts.append(f"Цена: {selected_model['Цена (руб)']} руб.")
        if material_info:
            caption_parts.append(f"Материалы: {material_info}")
        caption = "\n\n".join(caption_parts)

        if normalized_image_url:
            try:
                await callback.message.answer_photo(normalized_image_url, caption=caption)
            except Exception as e:
                logging.warning(f"Не удалось отправить изображение для модели {selected_model['Название']}: {e}")
                await callback.message.answer(caption)
        else:
            await callback.message.answer(caption)

        options_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Продолжить оформление", callback_data="model_action_proceed")],
            [InlineKeyboardButton(text="⬅️ Вернуться к каталогу", callback_data="model_action_back")]
        ])
        await callback.message.answer("Продолжаем с этой моделью или вернемся к каталогу?", reply_markup=options_keyboard)
        await state.set_state(OrderState.reviewing_model)
    else:
        await callback.message.answer("Выбранная модель не найдена. Попробуйте снова.")
    await callback.answer()

@router.callback_query(F.data == "model_action_back", OrderState.reviewing_model)
async def model_action_back_handler(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    catalog = data.get("catalog")
    page = data.get("current_catalog_page", 0)

    if catalog:
        await send_catalog_page(callback.message, catalog, page)
        await state.update_data(selected_model=None)
        await state.set_state(OrderState.choosing_model)
    else:
        await callback.message.answer("Каталог недоступен. Попробуйте снова через /start.")
        await state.clear()
    await callback.answer()

@router.callback_query(F.data == "model_action_proceed", OrderState.reviewing_model)
async def model_action_proceed_handler(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("Введите желаемое количество:")
    await state.set_state(OrderState.entering_quantity)
    await callback.answer()

@router.message(OrderState.entering_quantity)
async def enter_quantity_handler(message: Message, state: FSMContext):
    try:
        quantity = int(message.text)
        if quantity <= 0:
            await message.answer("Количество должно быть больше нуля. Введите корректное количество:")
            return
        await state.update_data(quantity=quantity)
        data = await state.get_data()
        selected_model = data.get("selected_model")

        if selected_model and selected_model.get('Материал'):
            materials = [m.strip() for m in selected_model['Материал'].split(',')]
            if len(materials) > 1:
                keyboard_buttons = []
                for material in materials:
                    keyboard_buttons.append([InlineKeyboardButton(text=material, callback_data=f"select_material_{material}")])
                keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
                await message.answer("Выберите материал:", reply_markup=keyboard)
                await state.set_state(OrderState.choosing_material)
                return
            else:
                await state.update_data(material=materials[0])

        await message.answer("Введите адрес доставки:")
        await state.set_state(OrderState.entering_address)

    except ValueError:
        await message.answer("Пожалуйста, введите числовое значение для количества.")

@router.callback_query(F.data.startswith("select_material_"), OrderState.choosing_material)
async def select_material_handler(callback: CallbackQuery, state: FSMContext):
    material = callback.data.split("_")[1]
    await state.update_data(material=material)
    await callback.message.answer(f"Вы выбрали материал: {material}.\nВведите адрес доставки:")
    await state.set_state(OrderState.entering_address)
    await callback.answer()

@router.message(OrderState.entering_address)
async def enter_address_handler(message: Message, state: FSMContext):
    address = message.text
    if len(address) < 10:
        await message.answer("Пожалуйста, введите более полный адрес (не менее 10 символов).")
        return
    await state.update_data(address=address)
    await message.answer("Введите ваш контактный телефон или email:")
    await state.set_state(OrderState.entering_contact)

import re

@router.message(OrderState.entering_contact)
async def enter_contact_handler(message: Message, state: FSMContext):
    contact = message.text
    # Simple regex for phone (allows digits, +, -) and email
    if not re.match(r"(^\+?[0-9\s\-]{7,15}$)|(^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$)", contact):
        await message.answer("Пожалуйста, введите корректный номер телефона или email.")
        return
    await state.update_data(contact=contact)

    data = await state.get_data()
    selected_model = data.get("selected_model")
    quantity = data.get("quantity")
    material = data.get("material", "Не указан")
    address = data.get("address")

    description = (selected_model.get('Описание') or "").strip()
    total_price = float(selected_model['Цена (руб)']) * quantity

    description_line = f"\nОписание: {description}" if description else ""
    summary = (
        f"*Подтверждение заказа:*\n\n"
        f"Модель: {selected_model['Название']}{description_line}\n"
        f"Количество: {quantity}\n"
        f"Материал: {material}\n"
        f"Цена за ед.: {selected_model['Цена (руб)']} руб.\n"
        f"Итого: {total_price:.2f} руб.\n"
        f"Адрес доставки: {address}\n"
        f"Контакт: {contact}\n\n"
        f"Все верно?"
    )

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Подтвердить", callback_data="confirm_order"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_order"),
        ]
    ])
    await message.answer(summary, reply_markup=keyboard, parse_mode="Markdown")
    await state.set_state(OrderState.confirming_order)

@router.callback_query(F.data == "cancel_order", OrderState.confirming_order)
async def cancel_order_handler(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer("Заказ отменен. Вы можете начать заново с /start")
    await callback.answer()

@router.callback_query(F.data == "confirm_order", OrderState.confirming_order)
async def confirm_order_handler(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    selected_model = data.get("selected_model")
    quantity = data.get("quantity")
    material = data.get("material", "Не указан")
    address = data.get("address")
    contact = data.get("contact")
    user_id = callback.from_user.id

    total_price = float(selected_model['Цена (руб)']) * quantity

    # Generate a simple order ID (for now, can be improved)
    order_id = f"{user_id}-{int(datetime.now().timestamp())}"

    username = callback.from_user.username
    full_name = callback.from_user.full_name or ""
    profile_label = f"@{username}" if username else full_name.strip() or f"ID {user_id}"
    safe_profile_label = profile_label.replace('"', '""')
    profile_url = f"https://t.me/{username}" if username else f"https://t.me/user?id={user_id}"
    user_profile_link = f'=HYPERLINK("{profile_url}", "{safe_profile_label}")'

    order_data = [
        order_id,
        user_id,
        user_profile_link,
        selected_model['Название'],
        quantity,
        selected_model['Цена (руб)'],
        total_price,
        address,
        contact,
        "Новый", # Status
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"), # Date
    ]

    if gsheets_manager.append_order(order_data):
        await state.update_data(order_id=order_id, total_price=total_price)
        
        # Create Yookassa payment
        payment_description = f"Заказ модели {selected_model['Название']} от FlexForge"
        # In a real scenario, return_url should be a public URL where Yookassa can redirect the user
        # For development, you might use a placeholder or ngrok URL
        return_url = "https://t.me/flexforge_bot"
        
        payment = create_yookassa_payment(total_price, payment_description, order_id, return_url)

        if payment and payment.confirmation and payment.confirmation.confirmation_url:
            await state.update_data(payment_id=payment.id)
            await callback.message.answer(
                f"Заказ успешно создан! Для оплаты перейдите по ссылке: {payment.confirmation.confirmation_url}",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="Проверить оплату", callback_data=f"check_payment_{payment.id}")]
                ])
            )
            await state.set_state(OrderState.waiting_for_payment)
        else:
            await callback.message.answer("Произошла ошибка при создании платежа. Попробуйте позже.")
            # Optionally, update order status to 'Payment Failed' in Google Sheets
            gsheets_manager.update_order_status(order_id, "Ошибка оплаты")
@router.callback_query(F.data.startswith("check_payment_"))
async def check_payment_handler(callback: CallbackQuery, state: FSMContext):
    payment_id = callback.data.split("_")[2]
    payment = get_yookassa_payment_status(payment_id)
    data = await state.get_data()
    order_id = data.get("order_id")
    if payment and payment.status == 'succeeded':
        if order_id:
            gsheets_manager.update_order_status(order_id, "Оплачено")
        await callback.message.answer("Ваш заказ успешно оплачен и принят в работу!")
        await callback.answer("Оплата подтверждена!", show_alert=True)
        await state.clear()
    else:
        await callback.message.answer("Платеж еще не подтвержден.")
        await callback.answer("Платеж еще не подтвержден.", show_alert=True)

# Placeholder for Yookassa Webhook Handler
# In a production environment with webhooks, this function would be exposed via an aiohttp web server.
# For polling mode, this function will not be automatically called by Yookassa.
async def yookassa_webhook_handler(request):
    try:
        # Parse the incoming JSON payload from Yookassa
        payload = await request.json()
        logging.info(f"Received Yookassa webhook: {payload}")

        # Verify the notification (optional but recommended for security)
        # You would typically use yookassa.Webhook.parse_notification(payload) and check signature

        event = payload.get("event")
        object_data = payload.get("object", {})
        payment_id = object_data.get("id")
        status = object_data.get("status")
        order_id = object_data.get("metadata", {}).get("order_id")

        if event == "payment.succeeded" and status == "succeeded" and order_id:
            logging.info(f"Payment {payment_id} for order {order_id} succeeded.")
            if gsheets_manager.update_order_status(order_id, "Оплачено"):
                logging.info(f"Order {order_id} status updated to 'Оплачено' in Google Sheets.")
                user_id = gsheets_manager.get_user_id_from_order(order_id)
                if user_id:
                    # In a real webhook setup, you would have access to the bot instance
                    # For example, if using aiohttp, the bot instance could be passed to the handler
                    # await bot.send_message(user_id, "Ваш заказ успешно оплачен и принят в обработку!")
                    logging.info(f"User {user_id} for order {order_id} should be notified of successful payment.")
                else:
                    logging.warning(f"Could not retrieve user_id for order {order_id} to send notification.")
            else:
                logging.warning(f"Failed to update order {order_id} status in Google Sheets.")
        elif event == "payment.canceled" and order_id:
            logging.info(f"Payment {payment_id} for order {order_id} canceled.")
            if gsheets_manager.update_order_status(order_id, "Отменено"):
                logging.info(f"Order {order_id} status updated to 'Отменено' in Google Sheets.")
        else:
            logging.info(f"Unhandled Yookassa event: {event} or status: {status}")

        return web.Response(status=200)
    except Exception as e:
        logging.error(f"Error processing Yookassa webhook: {e}")
        return web.Response(status=500)

@router.message(F.text == "/help")
async def help_command_handler(message: Message):
    help_text = r"""*Доступные команды:*
/start \- Начать взаимодействие с ботом
/help \- Показать это сообщение
/reload\_catalog \- Обновить каталог товаров \(только для администратора\)"""
    await message.answer(help_text, parse_mode="MarkdownV2")

@router.message(F.text == "/reload_catalog")
async def reload_catalog_command_handler(message: Message, state: FSMContext):
    if str(message.from_user.id) == OWNER_ID:
        await message.answer("Обновляю каталог...")
        catalog = gsheets_manager.get_catalog()
        if catalog:
            await state.update_data(catalog=catalog)
            await message.answer("Каталог успешно обновлен.")
        else:
            await message.answer("Не удалось обновить каталог. Проверьте настройки Google Sheets.")
    else:
        await message.answer("У вас нет прав для выполнения этой команды.")
