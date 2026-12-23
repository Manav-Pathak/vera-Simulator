from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from .models import Scenario, Workflow

Output = dict[str, int | str | bool]
Evaluate = Callable[[dict[str, Output]], Output]


@dataclass(frozen=True)
class Step:
    key: str
    name: str
    parents: tuple[str, ...]
    criticality: float
    reversible: bool
    calculate: Evaluate


@dataclass(frozen=True)
class Product:
    label: str
    price: int
    stock: int
    category: str


PRODUCTS = {
    "P101": Product("Canvas tote", 100_000, 25, "Bags"),
    "P102": Product("Travel backpack", 149_900, 18, "Bags"),
    "P103": Product("Desk lamp", 85_000, 12, "Home"),
    "P104": Product("Bamboo organizer", 62_500, 32, "Home"),
    "P105": Product("Travel mug", 52_000, 20, "Accessories"),
    "P106": Product("Insulated bottle", 74_900, 9, "Accessories"),
}


@dataclass(frozen=True)
class Order:
    number: int
    sku: str
    quantity: int
    coupon: int
    gst: int
    postal_code: str


ORDERS = (
    Order(1042, "P101", 1, 0, 18, "400001"),
    Order(1053, "P102", 2, 10, 18, "411001"),
    Order(1077, "P103", 3, 5, 12, "560001"),
    Order(1089, "P104", 2, 15, 18, "110001"),
    Order(1102, "P105", 4, 0, 12, "400076"),
    Order(1121, "P106", 1, 20, 18, "380001"),
)


def order_options() -> list[dict]:
    return [
        {"id": index, "label": f"#{order.number} · {PRODUCTS[order.sku].label} × {order.quantity}"}
        for index, order in enumerate(ORDERS)
    ]


def order_steps(order: Order) -> tuple[Step, ...]:
    def read_order(data):
        return {"order_id": order.number, "sku": order.sku, "quantity": order.quantity}

    def identify(data):
        sku = data["read"]["sku"]
        return {"sku": sku, "product": PRODUCTS[sku].label}

    def stock(data):
        sku = data["product"]["sku"]
        quantity = data["read"]["quantity"]
        return {"sku": sku, "available": PRODUCTS[sku].stock, "quantity": quantity}

    def price(data):
        sku = data["product"]["sku"]
        return {"subtotal_paise": PRODUCTS[sku].price * data["read"]["quantity"]}

    def discount(data):
        return {"net_paise": (data["price"]["subtotal_paise"] * (100 - order.coupon) + 50) // 100}

    def tax(data):
        net = data["discount"]["net_paise"]
        tax_amount = (net * order.gst + 50) // 100
        return {"tax_paise": tax_amount, "total_paise": net + tax_amount}

    def address(data):
        return {"postal_code": order.postal_code, "zone": order.postal_code[:2]}

    def invoice(data):
        return {
            "invoice_id": f"INV-{data['read']['order_id']}",
            "sku": data["product"]["sku"],
            "total_paise": data["tax"]["total_paise"],
        }

    def reserve(data):
        stock_data = data["stock"]
        return {
            "sku": stock_data["sku"],
            "remaining": stock_data["available"] - stock_data["quantity"],
        }

    def delivery(data):
        return {
            "postal_code": data["address"]["postal_code"],
            "carrier": f"Courier {data['address']['zone']}",
            "sku": data["reserve"]["sku"],
        }

    def pack(data):
        return {
            "sku": data["reserve"]["sku"],
            "quantity": data["read"]["quantity"],
            "inventory_remaining": data["reserve"]["remaining"],
        }

    def confirm(data):
        return {
            "invoice": data["invoice"]["invoice_id"],
            "total_paise": data["invoice"]["total_paise"],
            "carrier": data["delivery"]["carrier"],
            "destination": data["delivery"]["postal_code"],
            "sku": data["pack"]["sku"],
            "quantity": data["pack"]["quantity"],
        }

    return (
        Step("read", "Read customer order", (), 0.9, True, read_order),
        Step("product", "Identify product", ("read",), 0.9, True, identify),
        Step("stock", "Check inventory", ("read", "product"), 0.65, True, stock),
        Step("price", "Calculate price", ("read", "product"), 0.74, True, price),
        Step("discount", "Apply discount", ("price",), 0.43, True, discount),
        Step("tax", "Calculate tax", ("discount",), 0.82, True, tax),
        Step("address", "Validate delivery address", (), 0.72, True, address),
        Step("invoice", "Generate invoice", ("read", "product", "tax"), 0.95, True, invoice),
        Step("reserve", "Update inventory", ("stock",), 0.92, False, reserve),
        Step("delivery", "Schedule delivery", ("address", "reserve"), 0.78, False, delivery),
        Step("pack", "Pack items", ("read", "reserve"), 0.61, True, pack),
        Step("confirm", "Send confirmation", ("invoice", "delivery", "pack"), 0.96, False, confirm),
    )


def airline_steps() -> tuple[Step, ...]:
    """Offline adaptation of τ²-Bench airline task 12. See README for the mapping."""
    def reservation(data):
        return {"reservation": "YAX4DR", "passengers": 2, "bos_mco_usd": 122, "mco_msp_usd": 127}

    def first_leg(data):
        return {"extra_usd": 350 - data["booking"]["bos_mco_usd"]}

    def second_leg(data):
        return {"extra_usd": 499 - data["booking"]["mco_msp_usd"]}

    def quote(data):
        per_person = data["bos_mco"]["extra_usd"] + data["mco_msp"]["extra_usd"]
        return {"quote_usd": data["booking"]["passengers"] * per_person}

    def cabin(data):
        # The whole party must travel in one cabin. No single-person fallback.
        return {"upgrade_all": data["quote"]["quote_usd"] <= 650}

    def baggage(data):
        return {"reservation": data["booking"]["reservation"], "free_bags": 2}

    def summary(data):
        return {**data["cabin"], **data["bags"]}

    return (
        Step("booking", "Read reservation", (), 0.9, True, reservation),
        Step("bos_mco", "Price BOS → MCO", ("booking",), 0.65, True, first_leg),
        Step("mco_msp", "Price MCO → MSP", ("booking",), 0.65, True, second_leg),
        Step("quote", "Quote full party", ("booking", "bos_mco", "mco_msp"), 1.0, True, quote),
        Step("cabin", "Apply $650 limit", ("quote",), 0.95, True, cabin),
        Step("bags", "Add free bags", ("booking",), 0.8, False, baggage),
        Step("summary", "Confirm changes", ("cabin", "bags"), 0.95, False, summary),
    )


def linear_step(index: int) -> Step:
    parent = f"step_{index - 1}"

    def calculate(data):
        return {"state": (data[parent]["state"] if index > 1 else 0) + index}

    return Step(f"step_{index}", f"Step {index}", (parent,) if index > 1 else (),
                0.9 if index == 1 else 0.52, True, calculate)


@dataclass(frozen=True)
class Benchmark:
    steps: tuple[Step, ...]
    truth: dict[str, Output]
    descendants: dict[str, int]


@lru_cache(maxsize=40)
def benchmark(workflow: Workflow, length: int, template: int) -> Benchmark:
    if workflow == Workflow.AIRLINE:
        steps = airline_steps()
    elif workflow == Workflow.ORDER:
        steps = order_steps(ORDERS[template])
    else:
        steps = tuple(linear_step(index) for index in range(1, length + 1))
    truth = {}
    reachable = {step.key: set() for step in steps}
    for step in steps:
        truth[step.key] = step.calculate(truth)
    for step in reversed(steps):
        for parent in step.parents:
            reachable[parent].add(step.key)
            reachable[parent].update(reachable[step.key])
    return Benchmark(steps, truth, {key: len(nodes) for key, nodes in reachable.items()})


def load_benchmark(scenario: Scenario) -> Benchmark:
    template = scenario.order_template if scenario.workflow == Workflow.ORDER else 0
    return benchmark(scenario.workflow, scenario.step_count, template)


def describe(scenario: Scenario) -> list[dict]:
    return [
        {
            "key": step.key,
            "name": step.name,
            "parents": list(step.parents),
            "criticality": step.criticality,
            "reversible": step.reversible,
        }
        for step in load_benchmark(scenario).steps
    ]


def corrupt(step: Step, expected: Output, attempt: int) -> Output:
    result = expected.copy()
    if step.key == "booking":
        result["passengers"] = 1
    elif step.key in {"bos_mco", "mco_msp"}:
        result["extra_usd"] = 0
    elif step.key == "quote":
        result["quote_usd"] = expected["quote_usd"] // 2 or 1
    elif step.key in {"cabin", "summary"}:
        result["upgrade_all"] = not expected["upgrade_all"]
    elif step.key == "bags":
        result["free_bags"] = 1
    elif step.key in {"read", "product"}:
        sku = expected["sku"]
        alternatives = [candidate for candidate in PRODUCTS if candidate != sku]
        result["sku"] = alternatives[attempt % len(alternatives)]
        if step.key == "product":
            result["product"] = PRODUCTS[result["sku"]].label
    elif step.key == "address":
        result["postal_code"] = "600001" if expected["postal_code"] != "600001" else "700001"
        result["zone"] = result["postal_code"][:2]
    else:
        for field in ("state", "available", "subtotal_paise", "net_paise", "total_paise",
                      "remaining", "quantity"):
            if field in result:
                result[field] += (attempt + 1) * (1_000 if field.endswith("_paise") else 1)
                if step.key == "tax":
                    result["tax_paise"] += (attempt + 1) * 1_000
                break
        else:
            result["postal_code"] = "600001" if expected["postal_code"] != "600001" else "700001"
    return result
