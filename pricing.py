import json
import logging
from typing import Any, Dict

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from llm.vsellm import VSELLM_MODEL, client
from states import PricingState
from pricing_engine import estimate_quote

router = Router()
logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Ты ассистент студии 3D-печати. Твоя задача — вежливо собирать данные для расчёта "
    "предварительной стоимости заказа.\n\n"
    "ПРАВИЛА ВЫВОДА:\n"
    "- Отвечай ТОЛЬКО JSON, без пояснений.\n"
    "- Если для расчёта не хватает данных — верни следующий ВОПРОС пользователю в поле \"follow_up\".\n"
    "- Если данных достаточно — верни \"ready\": true.\n"
    "- Не выдумывай фактов — пропуски оставляй null.\n\n"
    "СХЕМА ВЫВОДА (JSON):\n"
    "{\n"
    "  \"slots\": {\n"
    "    \"purpose\": \"figurine|spare_part|prototype|merch|other|null\",\n"
    "    \"tech\": \"FDM|SLA|null\",\n"
    "    \"size_cm\": {\"x\": number|null, \"y\": number|null, \"z\": number|null},\n"
    "    \"quality_level\": \"L1|L2|L3|null\",\n"
    "    \"material\": \"PLA|PETG|ABS|Standard|Tough|ABS_like|null\",\n"
    "    \"color\": \"black|white|grey|null\",\n"
    "    \"postprocess\": [\"trim_sand\",\"prime\",\"paint_base\",\"paint_detail\"],\n"
    "    \"deadline\": {\"type\":\"normal|rush|super_rush|null\",\"date\":\"YYYY-MM-DD|null\"},\n"
    "    \"quantity\": number|null,\n"
    "    \"has_stl\": true|false|null,\n"
    "    \"attachments\": []\n"
    "  },\n"
    "  \"confidence\": 0.0,\n"
    "  \"ready\": false,\n"
    "  \"follow_up\": \"короткий вопрос на русском, чтобы уточнить следующее нужное поле\"\n"
    "}\n\n"
    "ПОДСКАЗКИ (для выбора технологии, учитывая парк 1×FDM и 1×SLA):\n"
    "- Фигурки: SLA — максимально детально; FDM — бюджетнее, со слоями (шлиф/покраска).\n"
    "- Многоматериальной/цветной печати нет; сложные цвета — через покраску.\n"
    "- Если пользователь не уверен, предлагай короткий выбор (FDM — дешевле / SLA — детальнее).\n\n"
    "Когда все обязательные поля заполнены (purpose, tech, size_cm.any, quality_level, material, postprocess[], "
    "deadline.type, quantity, has_stl), ставь \"ready\": true.\n"
)

PRICING_CTA_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="📄 Загрузить STL для точности", callback_data="pricing_upload_stl")],
        [InlineKeyboardButton(text="🛒 Оформить по оценке", callback_data="pricing_checkout")],
    ]
)


def _default_slots() -> Dict[str, Any]:
    return {
        "purpose": None,
        "tech": None,
        "size_cm": {"x": None, "y": None, "z": None},
        "quality_level": None,
        "material": None,
        "color": None,
        "postprocess": [],
        "deadline": {"type": None, "date": None},
        "quantity": None,
        "has_stl": None,
        "attachments": [],
    }


def init_session(data: Dict[str, Any]) -> None:
    data.setdefault("history", [{"role": "system", "content": SYSTEM_PROMPT}])
    data.setdefault("slots", _default_slots())


def are_required(slots: Dict[str, Any]) -> bool:
    size = slots.get("size_cm") or {}
    size_ok = (size.get("x") and size.get("y")) or size.get("z")
    deadline = slots.get("deadline") or {}
    has_stl = slots.get("has_stl")
    return bool(
        slots.get("purpose")
        and slots.get("tech")
        and size_ok
        and slots.get("quality_level")
        and slots.get("material")
        and isinstance(deadline.get("type"), str)
        and slots.get("quantity") is not None
        and isinstance(has_stl, bool)
    )


@router.callback_query(F.data == "pricing")
async def pricing_entry(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(PricingState.gathering)
    data = await state.get_data()
    init_session(data)
    await state.set_data(data)
    await callback.message.answer(
        "Запускаю предварительную оценку. Расскажите коротко, что печатаем (например: «фигурка 12 см, детально»)."
    )
    await callback.answer()


@router.message(PricingState.gathering, F.text)
async def pricing_turn(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    init_session(data)
    data["history"].append({"role": "user", "content": message.text})

    try:
        response = client.chat.completions.create(
            model=VSELLM_MODEL,
            messages=data["history"],
            temperature=0.2,
        )
    except Exception as exc:
        logger.exception("VseLLM request failed")
        await state.set_data(data)
        await message.answer("Не удалось связаться с моделью. Попробуйте повторить запрос чуть позже.")
        return

    content = response.choices[0].message.content or "{}"
    data["history"].append({"role": "assistant", "content": content})

    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        logger.warning("Failed to decode JSON from VseLLM response: %s", content)
        await message.answer("Не удалось обработать ответ модели. Переформулируйте, пожалуйста, запрос.")
        await state.set_data(data)
        return

    slots = data["slots"]
    incoming_slots = payload.get("slots") or {}
    slots.update({k: v for k, v in incoming_slots.items() if k not in {"size_cm", "deadline", "postprocess"}})

    if "size_cm" in incoming_slots and isinstance(incoming_slots["size_cm"], dict):
        slots["size_cm"].update({k: incoming_slots["size_cm"].get(k) for k in ("x", "y", "z")})
    if "deadline" in incoming_slots and isinstance(incoming_slots["deadline"], dict):
        slots["deadline"].update({k: incoming_slots["deadline"].get(k) for k in ("type", "date")})
    if isinstance(incoming_slots.get("postprocess"), list):
        slots["postprocess"] = incoming_slots["postprocess"]

    await state.set_data(data)

    if payload.get("ready") or are_required(slots):
        try:
            quote = estimate_quote(slots)
        except ValueError as exc:
            logger.exception("Quote estimation failed")
            await message.answer(f"Не удалось посчитать стоимость: {exc}")
            await state.clear()
            return
        assumptions = "; ".join(quote.get("assumptions", []))
        await message.answer(
            (
                f"Предварительная цена: ~{quote['price_estimate_rub']['min']}–"
                f"{quote['price_estimate_rub']['max']} ₽\n"
                f"Срок: {quote['lead_time_days']}\n"
                f"Допущения: {assumptions}\n\n"
                "Это предварительная оценка. Для точности пришлите STL."
            ),
            reply_markup=PRICING_CTA_KEYBOARD,
        )
        await state.clear()
        return

    follow_up = payload.get("follow_up") or "Уточните, пожалуйста, следующие параметры (технология, размеры, материал и т.д.)."
    await message.answer(follow_up)


@router.message(PricingState.gathering)
async def pricing_non_text(message: Message) -> None:
    await message.answer("Пришлите текстовое сообщение. STL можно прикрепить отдельным файлом — учту в расчёте.")


@router.callback_query(F.data == "pricing_upload_stl")
async def pricing_upload_stl(callback: CallbackQuery) -> None:
    await callback.message.answer("Пришлите STL файлом в чат, и я уточню расчёт после обработки.")
    await callback.answer()


@router.callback_query(F.data == "pricing_checkout")
async def pricing_checkout(callback: CallbackQuery) -> None:
    await callback.message.answer("Перейдите к оформлению заказа по оценке: выберите подходящую модель или опишите задачу менеджеру.")
    await callback.answer()
