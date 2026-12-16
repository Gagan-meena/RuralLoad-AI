"""Order view of a plan: an FPO order split into lots (same order_id) is planned lot by lot, but the
shipper sees and pays for the order as a whole (SCOPE_V2 §11 item 7)."""


def order_summary(trips: list, shipments: list, unserved_ids: list) -> dict:
    """{order_id: totals + one entry per lot (trip, vehicle, share)}. `shipments` = the planned day's shipments."""
    where = {}
    for t in trips:
        for sid, share in t["price_shares"].items():
            where[sid] = (t, share)
    orders = {}
    for s in shipments:
        o = orders.setdefault(s["order_id"], {
            "order_id": s["order_id"], "shipper_id": s["shipper_id"], "shipper_role": s["shipper_role"],
            "load_type": s["load_type"], "commodity": s["commodity"], "pickup_id": s["pickup_id"],
            "destinations": s["destinations"], "lots": []})
        lot = {"shipment_id": s["id"], "quantity_qtl": s["quantity_qtl"]}
        if s["id"] in where:
            t, share = where[s["id"]]
            lot |= {"trip_id": t["id"], "vehicle_id": t["vehicle_id"], "status": t["status"],
                    "price_rs": share["price_rs"], "base_rs": share["base_rs"],
                    "platform_fee_rs": share["platform_fee_rs"], "solo_price_rs": share["solo_price_rs"]}
        else:
            lot |= {"trip_id": None, "status": "unserved" if s["id"] in unserved_ids else "not planned"}
        o["lots"].append(lot)
    for o in orders.values():
        planned = [lot for lot in o["lots"] if lot.get("trip_id")]
        solo = [lot["solo_price_rs"] for lot in planned]
        o |= {
            "quantity_qtl": round(sum(lot["quantity_qtl"] for lot in o["lots"]), 1),
            "planned_qtl": round(sum(lot["quantity_qtl"] for lot in planned), 1),
            "lots_planned": len(planned),
            "vehicles": sorted({lot["vehicle_id"] for lot in planned}),
            "price_rs": sum(lot["price_rs"] for lot in planned),
            "platform_fee_rs": sum(lot["platform_fee_rs"] for lot in planned),
            "driver_rs": sum(lot["base_rs"] for lot in planned),     # = price - platform fee
            "solo_price_rs": sum(solo) if solo and None not in solo else None,
        }
        o["saving_vs_solo_rs"] = o["solo_price_rs"] - o["price_rs"] if o["solo_price_rs"] is not None else None
    return orders
