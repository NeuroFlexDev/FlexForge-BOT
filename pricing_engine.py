import math
from typing import Any, Dict, Optional

ACQUIRING_RATE = 0.028
TAX_RATE = 0.06
PLA_COST_PER_G = 0.80
SLA_COST_PER_ML = 2.50
LABOR_RATE = 250.0
MACHINE_RATE = 40.0
TARGET_MARGIN = 0.30
DESIGN_HOURS_NO_STL = 1.5

QUALITY_FACTORS = {
    "L1": {"material": 0.95, "labor": 0.85, "machine": 0.9},
    "L2": {"material": 1.0, "labor": 1.0, "machine": 1.0},
    "L3": {"material": 1.1, "labor": 1.25, "machine": 1.05},
}

FDM_MATERIAL_MULTIPLIER = {
    "PLA": 1.0,
    "PETG": 1.1,
    "ABS": 1.15,
}

SLA_MATERIAL_COST = {
    "Standard": SLA_COST_PER_ML,
    "Tough": SLA_COST_PER_ML * 1.2,
    "ABS_like": SLA_COST_PER_ML * 1.25,
}

POSTPROCESS_MODIFIERS = {
    "trim_sand": {"labor_h": 0.35, "materials_rub": 20.0},
    "prime": {"labor_h": 0.4, "materials_rub": 35.0},
    "paint_base": {"labor_h": 0.6, "materials_rub": 55.0},
    "paint_detail": {"labor_h": 0.9, "materials_rub": 80.0},
}

RUSH_MARKUP = {
    "normal": {"price": 0.0, "speed": 1.0},
    "rush": {"price": 0.12, "speed": 0.7},
    "super_rush": {"price": 0.25, "speed": 0.5},
}

BASE_PROFILES = [
    {
        "id": "fdm_micro",
        "label": "FDM Micro 3–5 см",
        "tech": "FDM",
        "ref_size_cm": 4.0,
        "max_size_cm": 6.0,
        "pla_g": 30.0,
        "resin_ml": 0.0,
        "labor_h": 2.0,
        "machine_h": 2.4,
        "ipa_misc_rub": 0.0,
        "packaging_rub": 40.0,
    },
    {
        "id": "fdm_small",
        "label": "FDM Small 7–10 см",
        "tech": "FDM",
        "ref_size_cm": 8.5,
        "max_size_cm": 12.0,
        "pla_g": 80.0,
        "resin_ml": 0.0,
        "labor_h": 0.33,
        "machine_h": 3.0,
        "ipa_misc_rub": 0.0,
        "packaging_rub": 50.0,
    },
    {
        "id": "fdm_big",
        "label": "FDM Big 15–20 см",
        "tech": "FDM",
        "ref_size_cm": 18.0,
        "max_size_cm": 26.0,
        "pla_g": 200.0,
        "resin_ml": 0.0,
        "labor_h": 0.67,
        "machine_h": 6.0,
        "ipa_misc_rub": 0.0,
        "packaging_rub": 60.0,
    },
    {
        "id": "sla_mini",
        "label": "SLA Mini ~6 см",
        "tech": "SLA",
        "ref_size_cm": 6.0,
        "max_size_cm": 8.0,
        "pla_g": 0.0,
        "resin_ml": 30.0,
        "labor_h": 0.3,
        "machine_h": 2.0,
        "ipa_misc_rub": 20.0,
        "packaging_rub": 60.0,
    },
    {
        "id": "sla_classic",
        "label": "SLA Classic ~9 см",
        "tech": "SLA",
        "ref_size_cm": 9.0,
        "max_size_cm": 11.5,
        "pla_g": 0.0,
        "resin_ml": 60.0,
        "labor_h": 0.5,
        "machine_h": 3.0,
        "ipa_misc_rub": 30.0,
        "packaging_rub": 60.0,
    },
    {
        "id": "sla_hero",
        "label": "SLA Hero ~13 см",
        "tech": "SLA",
        "ref_size_cm": 13.0,
        "max_size_cm": 18.0,
        "pla_g": 0.0,
        "resin_ml": 120.0,
        "labor_h": 0.75,
        "machine_h": 4.0,
        "ipa_misc_rub": 60.0,
        "packaging_rub": 70.0,
    },
]

BULK_DISCOUNTS = [
    (10, 0.95),
    (20, 0.9),
    (50, 0.85),
]


def _resolve_size_cm(size_slots: Optional[Dict[str, Any]]) -> Optional[float]:
    if not size_slots:
        return None
    dims = [
        value
        for value in (size_slots.get("x"), size_slots.get("y"), size_slots.get("z"))
        if isinstance(value, (int, float))
    ]
    if not dims:
        return None
    return max(dims)


def _pick_profile(tech: str, size_cm: Optional[float]) -> Dict[str, Any]:
    candidates = [item for item in BASE_PROFILES if item["tech"] == tech]
    if not candidates:
        raise ValueError(f"Unsupported technology: {tech}")

    if size_cm is None:
        return candidates[0]

    for profile in candidates:
        if size_cm <= profile["max_size_cm"]:
            return profile
    return candidates[-1]


def _scale_usage(profile: Dict[str, Any], size_cm: Optional[float]) -> Dict[str, float]:
    if size_cm is None:
        ratio = 1.0
    else:
        ratio = size_cm / profile["ref_size_cm"]
        ratio = max(0.5, min(ratio, 2.5))

    material_factor = ratio ** 2.2
    labor_factor = ratio ** 1.2
    machine_factor = ratio ** 2.0
    ipa_factor = max(1.0, ratio)

    return {
        "pla_g": profile["pla_g"] * material_factor,
        "resin_ml": profile["resin_ml"] * material_factor,
        "labor_h": profile["labor_h"] * labor_factor,
        "machine_h": profile["machine_h"] * machine_factor,
        "ipa_misc_rub": profile["ipa_misc_rub"] * ipa_factor,
        "packaging_rub": profile["packaging_rub"],
    }


def _quality_multipliers(level: Optional[str]) -> Dict[str, float]:
    return QUALITY_FACTORS.get(level or "L2", QUALITY_FACTORS["L2"])


def _material_cost(tech: str, material_code: Optional[str]) -> float:
    if tech == "FDM":
        multiplier = FDM_MATERIAL_MULTIPLIER.get(material_code or "PLA", 1.1)
        return PLA_COST_PER_G * multiplier
    resin_cost = SLA_MATERIAL_COST.get(material_code or "Standard", SLA_COST_PER_ML * 1.1)
    return resin_cost


def _postprocess_totals(operations: Optional[Any]) -> Dict[str, float]:
    labor = 0.0
    materials = 0.0
    if not isinstance(operations, list):
        return {"labor_h": 0.0, "materials_rub": 0.0}

    for op in operations:
        data = POSTPROCESS_MODIFIERS.get(op)
        if not data:
            continue
        labor += data["labor_h"]
        materials += data["materials_rub"]
    return {"labor_h": labor, "materials_rub": materials}


def _bulk_discount(quantity: int) -> float:
    if quantity <= 1:
        return 1.0
    factor = 1.0
    for threshold, discount in BULK_DISCOUNTS:
        if quantity >= threshold:
            factor = discount
    return factor


def _rush_adjustment(deadline_type: Optional[str]) -> Dict[str, float]:
    return RUSH_MARKUP.get(deadline_type or "normal", RUSH_MARKUP["normal"])


def _round_money(value: float) -> int:
    return int(max(0, round(value / 10.0) * 10))


def estimate_quote(slots: Dict[str, Any]) -> Dict[str, Any]:
    tech = (slots.get("tech") or "FDM").upper()
    size_cm = _resolve_size_cm(slots.get("size_cm"))
    quantity = int(slots.get("quantity") or 1)
    quantity = max(1, quantity)

    profile = _pick_profile(tech, size_cm)
    usage = _scale_usage(profile, size_cm)
    quality = _quality_multipliers(slots.get("quality_level"))
    postprocess = _postprocess_totals(slots.get("postprocess"))

    design_hours = 0.0 if slots.get("has_stl") else DESIGN_HOURS_NO_STL
    material_cost_per_unit = 0.0

    if tech == "FDM":
        unit_material_price = _material_cost(tech, slots.get("material"))
        material_cost_per_unit += usage["pla_g"] * unit_material_price
    else:
        unit_material_price = _material_cost(tech, slots.get("material"))
        material_cost_per_unit += usage["resin_ml"] * unit_material_price
        material_cost_per_unit += usage["ipa_misc_rub"]

    material_cost_per_unit += postprocess["materials_rub"]

    labor_hours = (usage["labor_h"] * quality["labor"]) + postprocess["labor_h"] + design_hours
    machine_hours = usage["machine_h"] * quality["machine"]
    machine_hours = max(machine_hours, 0.5 if tech == "FDM" else 0.25)

    labor_cost_per_unit = labor_hours * LABOR_RATE
    machine_cost_per_unit = machine_hours * MACHINE_RATE
    packaging_cost_per_unit = usage["packaging_rub"]

    base_cost_per_unit = (
        material_cost_per_unit
        + labor_cost_per_unit
        + machine_cost_per_unit
        + packaging_cost_per_unit
    )

    denominator = 1 - TARGET_MARGIN - ACQUIRING_RATE - TAX_RATE
    price_per_unit = base_cost_per_unit / denominator

    deadline_type = (slots.get("deadline") or {}).get("type")
    deadline_mod = _rush_adjustment(deadline_type)
    price_per_unit *= 1 + deadline_mod["price"]

    discount_factor = _bulk_discount(quantity)
    total_price = price_per_unit * quantity * discount_factor

    uncertainty = 0.08
    if not slots.get("has_stl"):
        uncertainty += 0.05
    if deadline_type in ("rush", "super_rush"):
        uncertainty += 0.03

    price_min = _round_money(total_price * (1 - uncertainty))
    price_max = _round_money(total_price * (1 + uncertainty))
    if price_min <= 0:
        price_min = _round_money(total_price * 0.8)
    if price_max < price_min:
        price_max = _round_money(total_price * 1.1)

    machine_hours_total = machine_hours * quantity
    labor_hours_total = labor_hours * quantity
    throughput_hours = max(machine_hours_total, labor_hours_total)
    throughput_hours *= deadline_mod["speed"]
    base_days = max(1, math.ceil(throughput_hours / 5.0))
    lead_time_days = f"{base_days}–{base_days + 1}"
    if deadline_type in ("rush", "super_rush"):
        lead_time_days = f"{max(1, base_days - 1)}–{max(1, base_days)}"

    postprocess_ops = slots.get("postprocess") or []

    assumptions = [
        f"Категория: {profile['label']}",
        f"Технология: {tech}",
        f"Материал: {slots.get('material') or 'не выбран'}",
        f"Качество: {slots.get('quality_level') or 'L2'}",
    ]
    if postprocess["labor_h"] > 0:
        assumptions.append("Учтён постпроцессинг: " + ", ".join(postprocess_ops))
    if not slots.get("has_stl"):
        assumptions.append("Добавлен дизайн без STL (+1.5 ч)")
    if quantity > 1:
        assumptions.append(f"Количество: {quantity} шт., учитывал фактор партии {discount_factor:.2f}")
    if deadline_type in ("rush", "super_rush"):
        assumptions.append("Наценка за срочность включена")

    return {
        "price_estimate_rub": {"min": price_min, "max": price_max},
        "lead_time_days": lead_time_days,
        "assumptions": assumptions,
    }


__all__ = ("estimate_quote",)
