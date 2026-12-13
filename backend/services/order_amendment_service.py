"""Customer order amendments: scoped previews, explicit confirmation and atomic commits."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from database import db, NO_ID, new_id, now_iso
from events import bus
from services import order_service as orders

class AmendmentError(ValueError):
    pass


def revision_filter(order):
    return {"id": order["id"], "restaurant_id": order["restaurant_id"],
            "revision": order.get("revision", {"$exists": False}), "status": order["status"]}


def check_permission(order, action):
    history = [h.get("status") for h in order.get("status_history", [])]
    if order["status"] in {"Out for Delivery", "Delivered", "Picked Up", "Cancelled"} or any(s in history for s in ("Out for Delivery", "Delivered", "Picked Up", "Cancelled")):
        raise AmendmentError("This order is dispatched or closed and cannot be changed.")
    if action != "add" and (order["status"] != "New" or any(s != "New" for s in history)):
        raise AmendmentError("The restaurant has confirmed this order. Only additional items are allowed before dispatch; editing and cancellation are closed.")


def build_update(order, restaurant, menu, request):
    if request.get("cancel"):
        check_permission(order, "cancel")
        if request.get("changes") or request.get("address") or request.get("contact_number"):
            raise AmendmentError("Cancellation cannot be combined with edits.")
        return {"status": "Cancelled"}
    lines = deepcopy(order["items"])
    changes = request.get("changes") or []
    if not changes and not request.get("address") and not request.get("contact_number"):
        raise AmendmentError("Specify the requested change.")
    seen = set()
    # Existing line numbers refer to the original receipt; removals are applied last.
    removed = set()
    for change in changes:
        action = change.get("action")
        if action not in {"add", "set_quantity", "remove"}:
            raise AmendmentError("Unknown item change.")
        check_permission(order, "add" if action == "add" else "edit")
        qty = change.get("quantity", 1)
        if type(qty) is not int or not 1 <= qty <= 99:
            raise AmendmentError("Quantity must be a whole number between 1 and 99.")
        if action != "add":
            index = change.get("line")
            if type(index) is not int or not 1 <= index <= len(order["items"]) or index in seen:
                raise AmendmentError("Choose a unique line number from the current receipt.")
            seen.add(index)
            if action == "remove": removed.add(index - 1)
            else: lines[index - 1]["qty"] = qty
            continue
        item = next((i for i in menu if i["name"].strip().lower() == (change.get("item_name") or "").strip().lower()), None)
        if not item or not item.get("available", True):
            raise AmendmentError("Choose an available item using its exact menu name.")
        variant, options = orders.match_variant(item, change.get("variant"))
        if options: raise AmendmentError("Select a variant: " + ", ".join(options))
        addons, unknown = orders.match_addons(item, change.get("addons"))
        if unknown: raise AmendmentError("One or more selected add-ons are unavailable.")
        price = float(variant["price"] if variant else item["price"]) + sum(float(a["price"]) for a in addons)
        label = item["name"] + (f" ({variant['name']})" if variant else "") + (f" + {', '.join(a['name'] for a in addons)}" if addons else "")
        lines.append({"item_id":item["id"], "name":label, "qty":qty, "unit_price":round(price,2), "variant":variant["name"] if variant else None, "addons":[a["name"] for a in addons]})
    lines = [line for index,line in enumerate(lines) if index not in removed]
    if not lines: raise AmendmentError("An order must contain an item. Request cancellation instead.")
    updates = {}
    fee = float(order.get("delivery_fee",0))
    zone = orders.find_zone(restaurant, order.get("delivery_zone"))
    if request.get("address"):
        check_permission(order,"edit")
        address = request["address"].strip()
        if order.get("order_type") != "delivery" or not any(c.isdigit() for c in address) or len(address.split()) < 3:
            raise AmendmentError("Provide a complete delivery address including house, street and area.")
        zone = orders.find_zone(restaurant,address)
        if orders.zones_enabled(restaurant) and not zone and restaurant.get("restrict_to_zones",True):
            raise AmendmentError("The new address is outside our delivery areas.")
        fee = orders.delivery_fee_for(restaurant,zone)
        updates.update(address=address,delivery_zone=zone["name"] if zone else None)
    if request.get("contact_number"):
        check_permission(order,"edit")
        updates["contact_number"] = request["contact_number"].strip()
    for line in lines: line["line_total"] = round(float(line["unit_price"]) * line["qty"],2)
    subtotal = round(sum(line["line_total"] for line in lines),2)
    if subtotal < orders.min_order_for(restaurant,zone):
        raise AmendmentError("The revised order is below the minimum order amount.")
    return {**updates,"items":lines,"subtotal":subtotal,"delivery_fee":fee,"total":round(subtotal+fee,2)}


async def scoped_order(restaurant_id,customer_id,number):
    order=await db.orders.find_one({"restaurant_id":restaurant_id,"customer_id":customer_id,"order_number":number},NO_ID)
    if not order: raise AmendmentError("Order not found for this customer.")
    return order


async def preview(restaurant,customer,conversation_id,request):
    order=await scoped_order(restaurant["id"],customer["id"],request.get("order_number"))
    menu=await db.menu_items.find({"restaurant_id":restaurant["id"]},NO_ID).to_list(1000)
    updates=build_update(order,restaurant,menu,request)
    incoming=await db.messages.find_one({"conversation_id":conversation_id,"direction":"in"},NO_ID,sort=[("created_at",-1)])
    if not incoming: raise AmendmentError("A customer message is required.")
    proposal={"id":new_id(),"order_id":order["id"],"customer_id":customer["id"],"request":request,"updates":updates,"revision":order.get("revision",0),"status":order["status"],"message_id":incoming["id"],"expires_at":(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat()}
    result=await db.conversations.update_one({"id":conversation_id,"restaurant_id":restaurant["id"],"customer_id":customer["id"]},{"$set":{"pending_order_change":proposal}})
    if not result.matched_count: raise AmendmentError("Conversation not found.")
    return {"ok":True,"proposal_id":proposal["id"],"order_number":order["order_number"],"before_total":order["total"],"new_total":0 if request.get("cancel") else updates["total"],"items":updates.get("items",[]),"address":updates.get("address",order.get("address")),"cancellation":bool(request.get("cancel")),"instruction":"Show this summary and ask the customer to confirm. Do not apply until their next explicit confirmation message."}


async def confirm(restaurant,customer,conversation_id,proposal_id):
    conversation=await db.conversations.find_one({"id":conversation_id,"restaurant_id":restaurant["id"],"customer_id":customer["id"]},NO_ID) or {}
    p=conversation.get("pending_order_change") or {}
    if p.get("id") != proposal_id: raise AmendmentError("No matching change proposal. Preview the change first.")
    order=await scoped_order(restaurant["id"],customer["id"],p["request"]["order_number"])
    if any(h.get("id")==proposal_id for h in order.get("amendments",[])):
        return {"ok":True,"already_applied":True,"order_number":order["order_number"],"total":order["total"],"status":order["status"]}
    incoming=await db.messages.find_one({"conversation_id":conversation_id,"direction":"in"},NO_ID,sort=[("created_at",-1)])
    if not incoming or incoming["id"] == p["message_id"]:
        raise AmendmentError("Wait for the customer's next explicit confirmation message.")
    if datetime.now(timezone.utc)>datetime.fromisoformat(p["expires_at"]): raise AmendmentError("Change preview expired. Preview again.")
    if order.get("revision",0)!=p["revision"] or order["status"]!=p["status"]:
        raise AmendmentError("Order changed since the preview. Fetch its latest status and preview again.")
    menu=await db.menu_items.find({"restaurant_id":restaurant["id"]},NO_ID).to_list(1000)
    updates=build_update(order,restaurant,menu,p["request"])
    if updates != p["updates"]: raise AmendmentError("Prices or availability changed. Preview the new total again.")
    cancelled=updates.get("status")=="Cancelled"
    stamp=now_iso()
    entry={"id":proposal_id,"at":stamp,"actor":"customer","summary":"Customer cancelled order" if cancelled else "Customer updated order", "before_total":order["total"],"after_total":0 if cancelled else updates["total"],"before_items":order["items"],"after_items":updates.get("items",[]),"before_address":order.get("address"),"after_address":updates.get("address",order.get("address"))}
    push={"amendments":entry}
    if cancelled: push["status_history"]={"status":"Cancelled","at":stamp}
    updated=await db.orders.find_one_and_update(revision_filter(order),{"$set":{**updates,"updated_at":stamp},"$inc":{"revision":1},"$push":push},return_document=True,projection=NO_ID)
    if not updated: raise AmendmentError("Order changed while saving. Review the latest order and try again.")
    delta=entry["after_total"]-order["total"]
    await db.customers.update_one({"id":customer["id"],"restaurant_id":restaurant["id"]},{"$inc":{"total_spent":delta}})
    await bus.publish(restaurant["id"],"order_update",{"order":updated,"reason":"customer_amendment"})
    return {"ok":True,"order_number":updated["order_number"],"status":updated["status"],"total":updated["total"],"items":updated["items"],"cancelled":cancelled}
