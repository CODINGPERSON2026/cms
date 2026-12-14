from flask import Blueprint, render_template, redirect, session, request
from sqlalchemy import func
from extensions import db
from models import LoginUser, OrgLadder
from models.our_items import (
    ScmeItems,
    ScmeIssuedItems,
    TrackUnitItems,
    Transactions,
    CondemnationRequest,
    ItemRequestTable,
    IssueVoucher,
    ItemAuth,
    OurItems,
)

corps15c_bp = Blueprint("corps15c", __name__, url_prefix="/15c")


@corps15c_bp.route("/")
def dashboard_15c():
    if "user_id" not in session:
        return redirect("/auth/login")

    role = session.get("role", "")
    if role not in ("corps_15c", "super_admin"):
        return redirect(f"/{role}" if role else "/auth/login")

    user = LoginUser.query.get(session["user_id"])
    username = (user.username if user else session.get("username")) or "15C"

    selected_div = (request.args.get("div") or "").strip()

    # Collect known DOUs/Divisions + child units for optional read-only filtering
    all_divs = sorted({
        (u.username or "").strip()
        for u in LoginUser.query.filter(LoginUser.role.in_(["division_admin", "dou_admin"])).all()
        if u.username and u.username.strip()
    })

    # Map every unit to its parent DOU via OrgLadder
    unit_to_dou = {}
    all_orgs = OrgLadder.query.all()
    org_by_id = {o.id: o for o in all_orgs}
    for o in all_orgs:
        if (o.type or "").lower() == "unit" and o.name:
            p = org_by_id.get(o.parent_id)
            if p and p.name:
                unit_to_dou[o.name.strip().lower()] = p.name.strip()

    # Load all catalog items (ECC + SCME)
    all_items = ScmeItems.query.order_by(ScmeItems.type.asc(), ScmeItems.category.asc(), ScmeItems.item_name.asc()).all()

    # ── 1. ECC AUTH / HELD / DEFI / CONDEMNATION from TrackUnitItems & ItemAuth ──
    track_rows = TrackUnitItems.query.all()
    auth_rows = ItemAuth.query.all()

    # Group TrackUnitItems & ItemAuth by (item_id, unit_lower)
    item_unit_stats = {}  # (item_id, unit_lower) -> dict
    for tr in track_rows:
        if not tr.item_id or not tr.unit_name:
            continue
        u_clean = tr.unit_name.strip()
        u_low = u_clean.lower()
        if u_low in ("2 fod", "2_fod"):
            continue
        # When div filter selected, match either the DOU itself or its subordinate units
        if selected_div:
            parent_d = unit_to_dou.get(u_low, "")
            if u_low != selected_div.lower() and parent_d.lower() != selected_div.lower():
                continue

        entry = item_unit_stats.setdefault((tr.item_id, u_low), {
            "unit_name": u_clean,
            "is_dou": (u_low in {d.lower() for d in all_divs}),
            "auth": 0,
            "held": 0,
            "cond_ser": 0,
            "cond_pws": 0,
        })
        entry["auth"] = max(entry["auth"], int(tr.auth or 0))
        entry["held"] += tr.calc_held()
        entry["cond_ser"] += int(tr.condemned_ser or 0)
        entry["cond_pws"] += int(tr.condemned_pws or 0)

    for ia in auth_rows:
        if not ia.item_id or not ia.unit_name:
            continue
        u_clean = ia.unit_name.strip()
        u_low = u_clean.lower()
        if u_low in ("2 fod", "2_fod"):
            continue
        if selected_div:
            parent_d = unit_to_dou.get(u_low, "")
            if u_low != selected_div.lower() and parent_d.lower() != selected_div.lower():
                continue
        entry = item_unit_stats.setdefault((ia.item_id, u_low), {
            "unit_name": u_clean,
            "is_dou": (u_low in {d.lower() for d in all_divs}),
            "auth": 0,
            "held": 0,
            "cond_ser": 0,
            "cond_pws": 0,
        })
        if (ia.auth or 0) > entry["auth"]:
            entry["auth"] = int(ia.auth or 0)

    # ── 2. ISSUE totals from Transactions (outward issues to DOUs/Units, excluding ORD -> 2 FOD replenishment) ──
    tx_rows = Transactions.query.order_by(Transactions.timestamp.desc(), Transactions.id.desc()).all()
    ecc_issue_by_item = {}  # item_id -> {"ser": int, "pws": int, "total": int}
    issue_ledger = []
    dou_set_lower = {d.lower() for d in all_divs}

    for t in tx_rows:
        iss_by = (t.issued_by or "").strip()
        rec_by = (t.received_by or "").strip()
        if rec_by.lower() in ("2 fod", "2_fod"):
            # Inward depot receipt (not an outward unit/DOU issue)
            continue
        if selected_div:
            rec_low = rec_by.lower()
            parent_d = unit_to_dou.get(rec_low, "")
            if rec_low != selected_div.lower() and parent_d.lower() != selected_div.lower():
                continue

        s_val = int(t.ser or 0)
        p_val = int(t.pws or 0)
        tot_val = s_val + p_val
        if tot_val <= 0:
            continue

        # Aggregate issue to end units (or DOU if no unit-level filter) without double-counting 2_FOD->DOU and DOU->Unit inside All-Item issued summary?
        # Wait: show distinct DOU Receipts vs Unit Issues clearly; sum outward issues from 2_FOD + DOU?
        # Use 2_FOD issues when viewing DOU-level totals so 2_FOD->DOU isn't double counted with DOU->Unit, OR show Unit issues when below DOU.
        # Better: count 2_FOD->DOU as "Issued by 2 FOD" and sum(DOU->Unit + Direct->Unit) in ledger; for item total count outward from 2 FOD + direct to unit.
        is_from_fod = iss_by.lower().replace("_", " ") in ("2 fod", "scme", "admin", "super admin")
        is_to_unit = rec_by.lower() not in dou_set_lower
        if is_from_fod or is_to_unit:
            # Only add if issued by FOD to DOU/Unit cleanly (avoid counting both 2_FOD->DOU and DOU->Unit on same item if DOU forwarded)
            pass

        agg = ecc_issue_by_item.setdefault(t.item_id, {"ser": 0, "pws": 0, "total": 0})
        # Count unit-level receipt OR DOU-level receipt from FOD without double counting
        if is_from_fod:
            agg["ser"] += s_val
            agg["pws"] += p_val
            agg["total"] += tot_val

        if len(issue_ledger) < 250:
            issue_ledger.append({
                "id": t.id,
                "issued_by": iss_by.replace("_", " "),
                "received_by": rec_by.replace("_", " "),
                "item_name": t.item.item_name if t.item else f"Item #{t.item_id}",
                "category": t.item.category if t.item else "",
                "item_type": ((t.item.type if t.item else "") or "ECC").upper(),
                "ser": s_val,
                "pws": p_val,
                "total": tot_val,
                "scale": t.scale or "—",
                "type": t.type or "FREE STK",
                "timestamp": t.timestamp.strftime("%d %b %Y, %H:%M") if t.timestamp else "—",
            })

    # ── 3. SCME Clothing Auth / Held / Defi / Issued from ScmeIssuedItems ──
    scme_issued_rows = ScmeIssuedItems.query.order_by(ScmeIssuedItems.created_at.desc(), ScmeIssuedItems.id.desc()).all()
    scme_by_item = {}  # item_id -> {"auth": int, "held": int, "defi": int}
    for sr in scme_issued_rows:
        u_clean = (sr.unit_name or "").strip()
        u_low = u_clean.lower()
        if selected_div:
            parent_d = unit_to_dou.get(u_low, "")
            if u_low != selected_div.lower() and parent_d.lower() != selected_div.lower():
                continue
        s_agg = scme_by_item.setdefault(sr.item_id, {"auth": 0, "held": 0, "defi": 0})
        u_a = int(sr.unit_authorized or 0)
        h_v = int(sr.held or 0)
        s_agg["auth"] += u_a
        s_agg["held"] += h_v
        s_agg["defi"] += max(0, u_a - h_v)

    # ── 4. Condemnation Requests (pending + approved + rejected) ──
    cond_requests = CondemnationRequest.query.order_by(CondemnationRequest.created_at.desc(), CondemnationRequest.id.desc()).all()
    cond_req_by_item = {}  # item_id -> {"pending": int, "approved": int, "rejected": int}
    condemnation_list = []
    for cr in cond_requests:
        u_clean = (cr.unit_name or "").strip()
        u_low = u_clean.lower()
        p_dou = (cr.parent_dou_name or "").strip()
        if selected_div and u_low != selected_div.lower() and p_dou.lower() != selected_div.lower():
            continue
        c_qty = int(cr.req_ser or 0) + int(cr.req_pws or 0)
        c_agg = cond_req_by_item.setdefault(cr.item_id, {"pending": 0, "approved": 0, "rejected": 0})
        st_raw = (cr.status or "pending_dou").lower()
        if st_raw == "approved":
            c_agg["approved"] += c_qty
        elif st_raw == "rejected":
            c_agg["rejected"] += c_qty
        else:
            c_agg["pending"] += c_qty
        condemnation_list.append(cr.to_dict())

    # ── 5. Explicit Unit Demands (ItemRequestTable) ──
    req_rows = ItemRequestTable.query.order_by(ItemRequestTable.created_at.desc(), ItemRequestTable.id.desc()).all()
    demand_by_item_name = {}
    demand_requests = []
    users_by_id = {u.id: u.username for u in LoginUser.query.all()}
    our_items_by_id = {oi.id: oi.item_name for oi in OurItems.query.all()}
    for rq in req_rows:
        req_user = users_by_id.get(rq.requested_by, f"User #{rq.requested_by}")
        if selected_div:
            parent_d = unit_to_dou.get(req_user.lower(), "")
            if req_user.lower() != selected_div.lower() and parent_d.lower() != selected_div.lower():
                continue
        i_name = our_items_by_id.get(rq.item_id, f"Item #{rq.item_id}")
        demand_by_item_name[i_name.strip().lower()] = demand_by_item_name.get(i_name.strip().lower(), 0) + int(rq.quantity or 0)
        demand_requests.append({
            "id": rq.id,
            "requested_by": req_user.replace("_", " "),
            "item_name": i_name,
            "quantity": int(rq.quantity or 0),
            "reason": rq.reason or "—",
            "priority": (rq.priority or "normal").upper(),
            "status": (rq.status or "pending").upper(),
            "remarks": rq.remarks or "",
            "created_at": rq.created_at.strftime("%d %b %Y, %H:%M") if rq.created_at else "—",
        })

    # ── 6. Combine Master Per-Item Summary for ALL items (ECC + SCME) ──
    # Use DOU-level rows for ECC when available to avoid double-counting DOU reserve + Unit held
    item_summary = []
    tot_issued = 0
    tot_condemned = 0
    tot_cond_pending = 0
    tot_auth = 0
    tot_held = 0
    tot_defi = 0
    tot_demand = 0

    for idx, it in enumerate(all_items, start=1):
        iid = it.id
        i_type = (it.type or "ecc").strip().upper()
        i_name = (it.item_name or "").strip()
        cat = (it.category or "General").strip()

        if i_type == "ECC":
            # Aggregate DOU-level TrackUnitItems rows (avoid summing both DOU + child units)
            dou_entries = [v for (eid, _), v in item_unit_stats.items() if eid == iid and v["is_dou"]]
            unit_entries = [v for (eid, _), v in item_unit_stats.items() if eid == iid and not v["is_dou"]]
            source_entries = dou_entries if dou_entries else unit_entries

            auth_qty = sum(e["auth"] for e in source_entries)
            held_qty = sum(e["held"] for e in source_entries)
            # Condemnation applies at unit/DOU level: take max of DOU/unit sum
            cond_approved = sum(e["cond_ser"] + e["cond_pws"] for e in unit_entries) or sum(e["cond_ser"] + e["cond_pws"] for e in dou_entries)

            iss_info = ecc_issue_by_item.get(iid, {"ser": 0, "pws": 0, "total": 0})
            issued_qty = iss_info["total"] or held_qty
            issued_ser = iss_info["ser"]
            issued_pws = iss_info["pws"]
        else:
            sc_info = scme_by_item.get(iid, {"auth": 0, "held": 0, "defi": 0})
            auth_qty = sc_info["auth"]
            held_qty = sc_info["held"]
            issued_qty = held_qty
            issued_ser = held_qty
            issued_pws = 0
            cond_approved = 0

        cond_req = cond_req_by_item.get(iid, {"pending": 0, "approved": 0, "rejected": 0})
        if cond_approved == 0:
            cond_approved = cond_req["approved"]
        cond_pending = cond_req["pending"]
        cond_total = cond_approved + cond_pending

        defi_qty = max(0, auth_qty - held_qty)
        surplus_qty = max(0, held_qty - auth_qty)

        # Demand = explicit open request + shortfall replenishment (Defi + Approved Condemnation)
        explicit_req_qty = demand_by_item_name.get(i_name.lower(), 0)
        replenish_demand = defi_qty + cond_approved
        total_item_demand = max(explicit_req_qty, replenish_demand) if replenish_demand > 0 else explicit_req_qty

        tot_issued += issued_qty
        tot_condemned += cond_approved
        tot_cond_pending += cond_pending
        tot_auth += auth_qty
        tot_held += held_qty
        tot_defi += defi_qty
        tot_demand += total_item_demand

        item_summary.append({
            "sno": idx,
            "item_id": iid,
            "item_name": i_name,
            "category": cat,
            "item_type": i_type,
            "auth": auth_qty,
            "held": held_qty,
            "issued": issued_qty,
            "issued_ser": issued_ser,
            "issued_pws": issued_pws,
            "cond_approved": cond_approved,
            "cond_pending": cond_pending,
            "cond_total": cond_total,
            "defi": defi_qty,
            "surplus": surplus_qty,
            "explicit_demand": explicit_req_qty,
            "replenish_demand": replenish_demand,
            "demand": total_item_demand,
        })

    # Recent Read-only Issue Vouchers
    vouchers_q = IssueVoucher.query.order_by(IssueVoucher.issued_at.desc(), IssueVoucher.id.desc())
    if selected_div:
        vouchers_all = [
            v.to_dict() for v in vouchers_q.all()
            if (v.received_by or "").strip().lower() == selected_div.lower()
            or unit_to_dou.get((v.received_by or "").strip().lower(), "").lower() == selected_div.lower()
            or (v.issued_by or "").strip().lower() == selected_div.lower()
        ][:150]
    else:
        vouchers_all = [v.to_dict() for v in vouchers_q.limit(150).all()]

    # Charts payload (Highcharts)
    top_defi_pie = sorted(
        [{"name": x["item_name"], "y": x["defi"]} for x in item_summary if x["defi"] > 0],
        key=lambda p: p["y"],
        reverse=True,
    )[:8]
    top_demand_pie = sorted(
        [{"name": x["item_name"], "y": x["demand"]} for x in item_summary if x["demand"] > 0],
        key=lambda p: p["y"],
        reverse=True,
    )[:8]
    top_issue_pie = sorted(
        [{"name": x["item_name"], "y": x["issued"]} for x in item_summary if x["issued"] > 0],
        key=lambda p: p["y"],
        reverse=True,
    )[:8]

    return render_template(
        "corps_15c/dashboard_15c.html",
        username=username,
        selected_div=selected_div,
        all_divs=all_divs,
        item_summary=item_summary,
        issue_ledger=issue_ledger,
        vouchers=vouchers_all,
        condemnation_list=condemnation_list,
        demand_requests=demand_requests,
        kpis={
            "total_items": len(item_summary),
            "total_issued": tot_issued,
            "total_condemned": tot_condemned,
            "total_cond_pending": tot_cond_pending,
            "total_defi": tot_defi,
            "total_demand": tot_demand,
            "total_auth": tot_auth,
            "total_held": tot_held,
            "voucher_count": len(vouchers_all),
            "cond_req_count": len(condemnation_list),
            "demand_req_count": len(demand_requests),
        },
        chart_payload={
            "defi_pie": top_defi_pie,
            "demand_pie": top_demand_pie,
            "issue_pie": top_issue_pie,
        },
    )
