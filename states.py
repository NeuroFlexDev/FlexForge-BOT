from aiogram.fsm.state import State, StatesGroup

class OrderState(StatesGroup):
    choosing_model = State()
    reviewing_model = State()
    entering_quantity = State()
    choosing_material = State()  # Optional, if multiple materials are available
    entering_address = State()
    entering_contact = State()
    confirming_order = State()
    waiting_for_payment = State()


class PricingState(StatesGroup):
    gathering = State()
