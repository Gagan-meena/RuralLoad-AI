"""Tools the voice agent's LLM may call. The LLM never computes routes or prices itself:
every number comes from the backend through these tools.

`TOOLS` is in the JSON-schema shape most LLM tool-calling APIs accept. `CONFIRM_REQUIRED`
lists tools that must only run after the farmer's spoken "yes" to a read-back.
Wire `call_tool` to your LLM provider once it is chosen.
"""
import os

import httpx

API = os.getenv("RURALLOAD_API", "http://localhost:8000")

DROP = {"type": "object", "required": ["location_id"],
        "properties": {"location_id": {"type": "string"},
                       "quantity_qtl": {"type": "number", "description": "Leave out for an equal split"}}}

TOOLS = [
    {"name": "create_shipment",
     "description": "Book an order from the caller's spoken details. Big orders come back split into lots "
                    "(one vehicle each) that share one order_id; the price is per order, known after planning.",
     "input_schema": {"type": "object", "required": ["day", "pickup_id", "commodity", "ready_min", "deadline_min"],
                      "properties": {"day": {"type": "string"}, "shipper_id": {"type": "string"},
                                     "load_type": {"type": "string", "enum": ["produce", "goods", "livestock"]},
                                     "pickup_id": {"type": "string"},
                                     "destinations": {"type": "array", "items": DROP, "maxItems": 3},
                                     "drop_id": {"type": "string"}, "commodity": {"type": "string"},
                                     "quantity_qtl": {"type": "number"}, "heads": {"type": "integer"},
                                     "perishable": {"type": "boolean"},
                                     "ready_min": {"type": "integer"}, "deadline_min": {"type": "integer"}}}},
    {"name": "plan_day", "description": "Run the optimizer for a day and return shared trips with price shares.",
     "input_schema": {"type": "object", "required": ["day"], "properties": {"day": {"type": "string"}}}},
    {"name": "get_quote", "description": "Price of an order (sum of its lots) and how each lot's share was set.",
     "input_schema": {"type": "object", "required": ["day", "order_id"],
                      "properties": {"day": {"type": "string"}, "order_id": {"type": "string"}}}},
    {"name": "get_status", "description": "Trip, vehicle, stops and ETAs for every lot of an order.",
     "input_schema": {"type": "object", "required": ["day", "order_id"],
                      "properties": {"day": {"type": "string"}, "order_id": {"type": "string"}}}},
    {"name": "cancel_shipment", "description": "Cancel every lot of an order and re-plan the day.",
     "input_schema": {"type": "object", "required": ["order_id"],
                      "properties": {"order_id": {"type": "string"}}}},
]

CONFIRM_REQUIRED = {"create_shipment", "cancel_shipment"}


def _order(c, day, order_id):
    return c.get("/orders", params={"day": day}).json().get(order_id)


def _lot_ids(c, order_id):
    return [s["id"] for s in c.get("/shipments").json() if s["order_id"] == order_id]


def call_tool(name, args, confirmed=False, client=None):
    """Run one tool against the API. `client` (any httpx.Client) is for tests; default is API."""
    if name in CONFIRM_REQUIRED and not confirmed:
        return {"error": "confirmation_required", "message": "Read the details back and get a clear yes first."}
    c = client or httpx.Client(base_url=API, timeout=60)
    try:
        if name == "create_shipment":
            r = c.post("/shipments", json=args)
            if r.status_code != 201:
                return {"error": "rejected", "message": r.json().get("detail")}
            o = r.json()
            return {"order_id": o["order_id"], "quantity_qtl": o["quantity_qtl"],
                    "lots": [{"shipment_id": s["id"], "quantity_qtl": s["quantity_qtl"],
                              "destinations": s["destinations"], "split_mode": s["split_mode"]} for s in o["shipments"]],
                    "price_rs": None, "price_note": "Price per order is known after planning (get_quote)."}
        if name == "plan_day":
            return c.post(f"/plans/{args['day']}").json()
        if name == "get_quote":
            o = _order(c, args["day"], args["order_id"])
            if not o or not o["lots_planned"]:
                return {"error": "not_planned"}
            plan = c.get(f"/plans/{args['day']}").json()
            shares = {sid: b for t in plan["trips"] for sid, b in t["price_shares"].items()}
            return {"order_id": o["order_id"], "price_rs": o["price_rs"], "solo_price_rs": o["solo_price_rs"],
                    "platform_fee_rs": o["platform_fee_rs"], "driver_rs": o["driver_rs"],
                    "saving_rs": o["saving_vs_solo_rs"], "lots_planned": o["lots_planned"], "lots": len(o["lots"]),
                    "breakdown": [shares[lot["shipment_id"]] for lot in o["lots"] if lot.get("trip_id")]}
        if name == "get_status":
            o = _order(c, args["day"], args["order_id"])
            if not o:
                return {"error": "not_planned"}
            plan = c.get(f"/plans/{args['day']}").json()
            trips = {t["id"]: t for t in plan["trips"]}
            return {"order_id": o["order_id"], "lots": [
                lot | {"stops": [s for s in trips[lot["trip_id"]]["stops"] if s["shipment_id"] == lot["shipment_id"]]
                       if lot.get("trip_id") else []} for lot in o["lots"]]}
        if name == "cancel_shipment":
            out = None
            for sid in _lot_ids(c, args["order_id"]):
                out = c.post(f"/shipments/{sid}/cancel").json()
            return out or {"error": "unknown_order"}
        return {"error": "unknown_tool"}
    finally:
        if client is None:
            c.close()
