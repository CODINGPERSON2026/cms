from sqlalchemy import func, case
from extensions import db
from models import LoginUser, OrgLadder
from models.our_items import ScmeItems, Transactions, TrackUnitItems, UnitTpsStock


def _cat_order_expr():
    return case(
        (func.upper(ScmeItems.category).in_(["CAT-I", "CAT I", "CAT 1", "CAT1"]), 1),
        (func.upper(ScmeItems.category).in_(["CAT-II", "CAT II", "CAT 2", "CAT2"]), 2),
        else_=3,
    )


def _get_ordered_ecc_items():
    return (
        ScmeItems.query
        .filter(func.lower(ScmeItems.type) == "ecc")
        .order_by(_cat_order_expr(), ScmeItems.category.asc(), ScmeItems.item_name.asc())
        .all()
    )


def _name_variants(name):
    if not name:
        return []
    s = name.strip()
    return list({s.lower(), s.replace("_", " ").lower(), s.replace(" ", "_").lower()})


def _compute_unit_spare_for_names(unit_names_lower, ecc_items):
    """Return per-item spare/available stock dict for a unit (held minus condemned minus issued to troops)."""
    track_recs = TrackUnitItems.query.filter(
        func.lower(func.trim(TrackUnitItems.unit_name)).in_(unit_names_lower)
    ).all()

    track_map = {}
    for rec in track_recs:
        e = track_map.setdefault(rec.item_id, {
            "avail_ser": 0, "avail_pws": 0, "held_ser": 0, "held_pws": 0,
            "held": 0, "cond_ser": 0, "cond_pws": 0, "custom_held_pws": None,
        })
        e["avail_ser"] += (getattr(rec, "available_ser", 0) or 0)
        e["avail_pws"] += (getattr(rec, "available_pws", 0) or 0)
        e["held_ser"] += (getattr(rec, "ser", 0) or 0)
        e["held_pws"] += (getattr(rec, "pws", 0) or 0)
        e["held"] += rec.calc_held()
        e["cond_ser"] += (getattr(rec, "condemned_ser", 0) or 0)
        e["cond_pws"] += (getattr(rec, "condemned_pws", 0) or 0)
        if getattr(rec, "held_pws", None) is not None:
            e["custom_held_pws"] = rec.held_pws

    tx_rows = Transactions.query.filter(
        func.lower(func.trim(Transactions.received_by)).in_(unit_names_lower)
    ).all()
    tx_map = {}
    for t in tx_rows:
        e = tx_map.setdefault(t.item_id, {"ser": 0, "pws": 0})
        e["ser"] += (t.ser or 0)
        e["pws"] += (t.pws or 0)

    tps_rows = db.session.query(
        UnitTpsStock.item_id,
        func.sum(UnitTpsStock.tps_ser).label("s"),
        func.sum(UnitTpsStock.tps_pws).label("p"),
    ).filter(
        func.lower(func.trim(UnitTpsStock.unit_name)).in_(unit_names_lower)
    ).group_by(UnitTpsStock.item_id).all()
    tps_map = {r.item_id: {"ser": int(r.s or 0), "pws": int(r.p or 0)} for r in tps_rows}

    result = {}
    for item in ecc_items:
        iid = item.id
        tr = track_map.get(iid, {})
        if iid in tx_map:
            orig_ser = tx_map[iid]["ser"]
            orig_pws = tx_map[iid]["pws"]
        else:
            orig_ser = tr.get("avail_ser", 0) or tr.get("held_ser", 0)
            orig_pws = tr.get("avail_pws", 0) or tr.get("held_pws", 0)
            if orig_ser == 0 and orig_pws == 0 and tr.get("held", 0) > 0:
                orig_ser = tr["held"]

        cond_ser = tr.get("cond_ser", 0)
        cond_pws = tr.get("cond_pws", 0)
        total_cond = cond_ser + cond_pws
        orig_total = orig_ser + orig_pws
        net_total = max(0, orig_total - total_cond)

        rem_ser = max(0, orig_ser - cond_ser)
        rem_pws = max(0, orig_pws - cond_pws)
        if rem_ser + rem_pws > net_total:
            if cond_pws > orig_pws:
                rem_ser = max(0, rem_ser - (cond_pws - orig_pws))
            if cond_ser > orig_ser:
                rem_pws = max(0, rem_pws - (cond_ser - orig_ser))

        custom_hp = tr.get("custom_held_pws")
        if custom_hp is not None and net_total > 0:
            held_pws = max(0, min(net_total, int(custom_hp)))
            held_ser = net_total - held_pws
        elif orig_total > 0 and net_total > 0:
            held_ser = rem_ser
            held_pws = max(0, net_total - held_ser)
        else:
            held_ser = net_total
            held_pws = 0

        tps = tps_map.get(iid, {"ser": 0, "pws": 0})
        tps_ser = tps["ser"]
        tps_pws = tps["pws"]
        tps_total = tps_ser + tps_pws

        spare_total = max(0, net_total - tps_total)
        spare_ser = min(spare_total, max(0, held_ser - tps_ser))
        spare_pws = max(0, spare_total - spare_ser)

        result[iid] = {
            "item_id": iid,
            "item_name": item.item_name,
            "category": item.category or "General",
            "held_ser": held_ser,
            "held_pws": held_pws,
            "held_total": net_total,
            "tps_ser": tps_ser,
            "tps_pws": tps_pws,
            "tps_total": tps_total,
            "cond_total": total_cond,
            "spare_ser": spare_ser,
            "spare_pws": spare_pws,
            "spare_total": spare_total,
        }
    return result


def build_fod_available_stock_context(user_role):
    """Build Available/Spare Stock table + chart payload for 2 FOD (SCME)."""
    items = _get_ordered_ecc_items()
    categories = sorted(list({i.category for i in items if i.category})) or ["CAT-I", "CAT-II"]

    inward_rows = db.session.query(
        Transactions.item_id,
        func.sum(Transactions.ser).label("in_ser"),
        func.sum(Transactions.pws).label("in_pws"),
        func.max(Transactions.timestamp).label("last_in"),
    ).filter(
        func.lower(func.trim(Transactions.received_by)).in_(["2 fod", "2_fod"])
    ).group_by(Transactions.item_id).all()

    outward_rows = db.session.query(
        Transactions.item_id,
        func.sum(Transactions.ser).label("out_ser"),
        func.sum(Transactions.pws).label("out_pws"),
        func.max(Transactions.timestamp).label("last_out"),
    ).filter(
        func.lower(func.trim(Transactions.issued_by)).in_(["2 fod", "2_fod", "scme", "admin", "super_admin"]),
        ~func.lower(func.trim(Transactions.received_by)).in_(["2 fod", "2_fod"]),
    ).group_by(Transactions.item_id).all()

    inward_map = {r.item_id: (int(r.in_ser or 0), int(r.in_pws or 0), r.last_in) for r in inward_rows}
    outward_map = {r.item_id: (int(r.out_ser or 0), int(r.out_pws or 0), r.last_out) for r in outward_rows}

    current_stock_list = []
    fod_bar_items = []
    total_fod_qty = total_fod_ser = total_fod_pws = items_with_stock_count = 0

    for item in items:
        in_s, in_p, last_in = inward_map.get(item.id, (0, 0, None))
        out_s, out_p, last_out = outward_map.get(item.id, (0, 0, None))
        ser_qty = max(0, in_s - out_s)
        pws_qty = max(0, in_p - out_p)
        total_qty = ser_qty + pws_qty
        last_dt = max(last_in, last_out) if (last_in and last_out) else (last_in or last_out)

        if ser_qty > 0 or pws_qty > 0:
            items_with_stock_count += 1

        total_fod_qty += total_qty
        total_fod_ser += ser_qty
        total_fod_pws += pws_qty

        current_stock_list.append({
            "item_id": item.id,
            "item_name": item.item_name,
            "category": item.category or "General",
            "total_qty": total_qty,
            "total_ser": ser_qty,
            "total_pws": pws_qty,
            "last_updated": last_dt.strftime("%d %b %Y, %H:%M") if last_dt else "N/A",
        })
        fod_bar_items.append({
            "item_name": item.item_name,
            "category": item.category or "General",
            "ser": ser_qty,
            "pws": pws_qty,
            "total": total_qty,
        })

    # Also gather DOUs' spare stock (recd - issued) for Pie breakdown & Bar scope selector
    div_users = LoginUser.query.filter(LoginUser.role.in_(["division_admin", "dou_admin"])).all()
    dou_names = []
    seen_dou = set()
    for du in div_users:
        n = (du.org.name if du.org else None) or du.username or ""
        n = n.strip()
        if n and n.upper() not in ("2 FOD", "2_FOD", "ORD") and n.lower().replace("_", " ") not in seen_dou:
            seen_dou.add(n.lower().replace("_", " "))
            dou_names.append(n)
    dou_names.sort()

    bar_scopes = [{"key": "2_FOD", "label": "2 FOD (Spare Stock)", "items": fod_bar_items}]
    pie_by_item = {}
    all_items_pie = [{"name": "2 FOD", "y": total_fod_qty}]

    # Precompute DOU spare stock per DOU
    dou_item_map = {}
    for d_name in dou_names:
        d_vars = _name_variants(d_name)
        recd_d = db.session.query(
            Transactions.item_id,
            func.sum(Transactions.ser).label("s"),
            func.sum(Transactions.pws).label("p"),
        ).filter(func.lower(func.trim(Transactions.received_by)).in_(d_vars)).group_by(Transactions.item_id).all()
        issd_d = db.session.query(
            Transactions.item_id,
            func.sum(Transactions.ser).label("s"),
            func.sum(Transactions.pws).label("p"),
        ).filter(func.lower(func.trim(Transactions.issued_by)).in_(d_vars)).group_by(Transactions.item_id).all()

        r_map = {r.item_id: (int(r.s or 0), int(r.p or 0)) for r in recd_d}
        i_map = {r.item_id: (int(r.s or 0), int(r.p or 0)) for r in issd_d}

        d_items = []
        d_total_all = 0
        for item in items:
            rs, rp = r_map.get(item.id, (0, 0))
            is_, ip = i_map.get(item.id, (0, 0))
            sp_s = max(0, rs - is_)
            sp_p = max(0, rp - ip)
            sp_t = sp_s + sp_p
            d_total_all += sp_t
            dou_item_map[(d_name, item.id)] = sp_t
            d_items.append({
                "item_name": item.item_name,
                "category": item.category or "General",
                "ser": sp_s,
                "pws": sp_p,
                "total": sp_t,
            })

        bar_scopes.append({"key": d_name, "label": d_name.replace("_", " ").upper(), "items": d_items})
        if d_total_all > 0:
            all_items_pie.append({"name": d_name.replace("_", " ").upper(), "y": d_total_all})

    # Also expose subordinate Units in the SER vs PWS Spare Stock scope selector
    unit_users = LoginUser.query.filter_by(role="unit").all()
    unit_names = []
    seen_units = set()
    for uu in unit_users:
        un = ((uu.org.name if uu.org else None) or uu.username or "").strip()
        uk = un.lower().replace("_", " ")
        if un and uk not in seen_units:
            seen_units.add(uk)
            unit_names.append(un)
    unit_names.sort()

    for u_name in unit_names:
        u_spare = _compute_unit_spare_for_names(_name_variants(u_name), items)
        u_items = [
            {
                "item_name": it.item_name,
                "category": it.category or "General",
                "ser": u_spare[it.id]["spare_ser"],
                "pws": u_spare[it.id]["spare_pws"],
                "total": u_spare[it.id]["spare_total"],
            }
            for it in items
        ]
        bar_scopes.append({
            "key": f"UNIT::{u_name}",
            "label": f"{u_name.replace('_', ' ').upper()} (Unit)",
            "items": u_items,
        })

    pie_options = [{"key": "__ALL__", "label": "All Spare Items"}]
    pie_by_item["__ALL__"] = [pt for pt in all_items_pie if pt["y"] > 0]

    for row in current_stock_list:
        iid = row["item_id"]
        iname = row["item_name"]
        pts = []
        if row["total_qty"] > 0:
            pts.append({"name": "2 FOD", "y": row["total_qty"]})
        for d_name in dou_names:
            val = dou_item_map.get((d_name, iid), 0)
            if val > 0:
                pts.append({"name": d_name.replace("_", " ").upper(), "y": val})
        pie_options.append({"key": iname, "label": iname})
        pie_by_item[iname] = pts

    return {
        "page_scope": "scme",
        "owner_label": "2 FOD",
        "back_url": "/scme/",
        "items": items,
        "categories": categories,
        "current_stock_list": current_stock_list,
        "total_fod_qty": total_fod_qty,
        "total_fod_ser": total_fod_ser,
        "total_fod_pws": total_fod_pws,
        "items_with_stock_count": items_with_stock_count,
        "is_read_only": (user_role == "ORD_BR"),
        "chart_payload": {
            "pie_title": "SPARE STOCK SHARE",
            "pie_tooltip": "Visualizes spare/available stock share across 2 FOD and DOUs.",
            "pie_series_name": "Spare Stock",
            "pie_options": pie_options,
            "pie_data_map": pie_by_item,
            "bar_title": "SER vs PWS Spare Stock",
            "bar_tooltip": "Compares available SER vs PWS spare stock levels.",
            "bar_scopes": bar_scopes,
        },
    }


def build_dou_available_stock_context(user):
    """Build Available/Spare Stock table + chart payload for a DOU (Division Admin)."""
    items = _get_ordered_ecc_items()
    categories = sorted(list({i.category for i in items if i.category})) or ["CAT-I", "CAT-II"]

    dou_name = (user.org.name if (user and user.org) else None) or (user.username if user else "DOU")
    dou_name = dou_name.strip()
    dou_vars = _name_variants(dou_name)

    recd_d = db.session.query(
        Transactions.item_id,
        func.sum(Transactions.ser).label("s"),
        func.sum(Transactions.pws).label("p"),
        func.max(Transactions.timestamp).label("last_dt"),
    ).filter(func.lower(func.trim(Transactions.received_by)).in_(dou_vars)).group_by(Transactions.item_id).all()

    issd_d = db.session.query(
        Transactions.item_id,
        func.sum(Transactions.ser).label("s"),
        func.sum(Transactions.pws).label("p"),
        func.max(Transactions.timestamp).label("last_dt"),
    ).filter(func.lower(func.trim(Transactions.issued_by)).in_(dou_vars)).group_by(Transactions.item_id).all()

    r_map = {r.item_id: (int(r.s or 0), int(r.p or 0), r.last_dt) for r in recd_d}
    i_map = {r.item_id: (int(r.s or 0), int(r.p or 0), r.last_dt) for r in issd_d}

    # Fallback to DOU TrackUnitItems available_ser / available_pws when no tx exists
    dou_track_rows = TrackUnitItems.query.filter(
        func.lower(func.trim(TrackUnitItems.unit_name)).in_(dou_vars)
    ).all()
    dou_track_avail = {}
    for tr in dou_track_rows:
        e = dou_track_avail.setdefault(tr.item_id, {"ser": 0, "pws": 0})
        e["ser"] += (getattr(tr, "available_ser", 0) or 0)
        e["pws"] += (getattr(tr, "available_pws", 0) or 0)

    # Collect subordinate units
    child_units = []
    seen_cu = set()
    if user and user.org:
        def collect_cu(node):
            for ch in (node.children or []):
                if (ch.type or "").lower() == "unit" or not ch.children:
                    if ch.name and ch.name.strip():
                        k = ch.name.strip().lower().replace("_", " ")
                        if k not in seen_cu:
                            seen_cu.add(k)
                            child_units.append(ch.name.strip())
                else:
                    collect_cu(ch)
        collect_cu(user.org)

    for lu in LoginUser.query.filter_by(role="unit").all():
        if lu.org and lu.org.parent_id == (user.org.id if user and user.org else -1):
            cn = (lu.org.name or lu.username or "").strip()
            k = cn.lower().replace("_", " ")
            if cn and k not in seen_cu:
                seen_cu.add(k)
                child_units.append(cn)
    child_units.sort()

    unit_spare_by_unit = {}
    for cu in child_units:
        unit_spare_by_unit[cu] = _compute_unit_spare_for_names(_name_variants(cu), items)

    current_stock_list = []
    dou_bar_items = []
    all_combined_bar_items = []
    total_qty_all = total_ser_all = total_pws_all = items_with_stock_count = 0

    for item in items:
        iid = item.id
        if iid in r_map or iid in i_map:
            rs, rp, dt_in = r_map.get(iid, (0, 0, None))
            is_, ip, dt_out = i_map.get(iid, (0, 0, None))
            ser_qty = max(0, rs - is_)
            pws_qty = max(0, rp - ip)
            last_dt = max(dt_in, dt_out) if (dt_in and dt_out) else (dt_in or dt_out)
        else:
            av = dou_track_avail.get(iid, {"ser": 0, "pws": 0})
            ser_qty = av["ser"]
            pws_qty = av["pws"]
            last_dt = None

        total_qty = ser_qty + pws_qty
        if total_qty > 0:
            items_with_stock_count += 1

        units_spare_ser = sum(unit_spare_by_unit[cu][iid]["spare_ser"] for cu in child_units)
        units_spare_pws = sum(unit_spare_by_unit[cu][iid]["spare_pws"] for cu in child_units)
        units_spare_tot = units_spare_ser + units_spare_pws

        total_qty_all += total_qty
        total_ser_all += ser_qty
        total_pws_all += pws_qty

        current_stock_list.append({
            "item_id": iid,
            "item_name": item.item_name,
            "category": item.category or "General",
            "total_ser": ser_qty,
            "total_pws": pws_qty,
            "total_qty": total_qty,
            "units_spare_qty": units_spare_tot,
            "last_updated": last_dt.strftime("%d %b %Y, %H:%M") if last_dt else "N/A",
        })
        dou_bar_items.append({
            "item_name": item.item_name,
            "category": item.category or "General",
            "ser": ser_qty,
            "pws": pws_qty,
            "total": total_qty,
        })
        all_combined_bar_items.append({
            "item_name": item.item_name,
            "category": item.category or "General",
            "ser": ser_qty + units_spare_ser,
            "pws": pws_qty + units_spare_pws,
            "total": total_qty + units_spare_tot,
        })

    dou_label = dou_name.replace("_", " ").upper()
    bar_scopes = [
        {"key": "DOU_RESERVE", "label": f"{dou_label} (Spare)", "items": dou_bar_items},
        {"key": "ALL_COMBINED", "label": f"All ({dou_label} + Units)", "items": all_combined_bar_items},
    ]

    all_pie_pts = [{"name": dou_label, "y": total_qty_all}]
    for cu in child_units:
        cu_map = unit_spare_by_unit[cu]
        cu_items = [
            {
                "item_name": it.item_name,
                "category": it.category or "General",
                "ser": cu_map[it.id]["spare_ser"],
                "pws": cu_map[it.id]["spare_pws"],
                "total": cu_map[it.id]["spare_total"],
            }
            for it in items
        ]
        bar_scopes.append({"key": cu, "label": cu.replace("_", " ").upper(), "items": cu_items})
        cu_tot = sum(x["total"] for x in cu_items)
        if cu_tot > 0:
            all_pie_pts.append({"name": cu.replace("_", " ").upper(), "y": cu_tot})

    pie_options = [{"key": "__ALL__", "label": "All Spare Items"}]
    pie_by_item = {"__ALL__": [pt for pt in all_pie_pts if pt["y"] > 0]}
    for row in current_stock_list:
        iid = row["item_id"]
        iname = row["item_name"]
        pts = []
        if row["total_qty"] > 0:
            pts.append({"name": dou_label, "y": row["total_qty"]})
        for cu in child_units:
            u_val = unit_spare_by_unit[cu][iid]["spare_total"]
            if u_val > 0:
                pts.append({"name": cu.replace("_", " ").upper(), "y": u_val})
        pie_options.append({"key": iname, "label": iname})
        pie_by_item[iname] = pts

    return {
        "page_scope": "dou",
        "owner_label": dou_label,
        "back_url": "/division_admin/",
        "items": items,
        "categories": categories,
        "current_stock_list": current_stock_list,
        "total_fod_qty": total_qty_all,
        "total_fod_ser": total_ser_all,
        "total_fod_pws": total_pws_all,
        "items_with_stock_count": items_with_stock_count,
        "is_read_only": False,
        "chart_payload": {
            "pie_title": "SPARE STOCK SHARE",
            "pie_tooltip": "Visualizes spare stock share across DOU reserve and subordinate units.",
            "pie_series_name": "Spare Stock",
            "pie_options": pie_options,
            "pie_data_map": pie_by_item,
            "bar_title": "SER vs PWS Spare Stock",
            "bar_tooltip": "Compares available SER vs PWS spare stock levels.",
            "bar_scopes": bar_scopes,
        },
    }


def build_unit_available_stock_context(user):
    """Build Available/Spare Stock table + chart payload for a Unit."""
    items = _get_ordered_ecc_items()
    categories = sorted(list({i.category for i in items if i.category})) or ["CAT-I", "CAT-II"]

    unit_name = (user.org.name if (user and user.org) else None) or (user.username if user else "Unit")
    unit_name = unit_name.strip()
    unit_vars = _name_variants(unit_name)

    spare_map = _compute_unit_spare_for_names(unit_vars, items)

    current_stock_list = []
    all_bar_items = []
    cat_bar_items = {}
    total_qty_all = total_ser_all = total_pws_all = items_with_stock_count = 0

    pie_options = [{"key": "__ALL__", "label": "All Spare Items"}]
    all_spare_pie = []
    pie_by_item = {}

    for item in items:
        s = spare_map[item.id]
        ser_qty = s["spare_ser"]
        pws_qty = s["spare_pws"]
        total_qty = s["spare_total"]
        if total_qty > 0:
            items_with_stock_count += 1
            all_spare_pie.append({"name": item.item_name, "y": total_qty})

        total_qty_all += total_qty
        total_ser_all += ser_qty
        total_pws_all += pws_qty

        current_stock_list.append({
            "item_id": item.id,
            "item_name": item.item_name,
            "category": s["category"],
            "held_total": s["held_total"],
            "tps_total": s["tps_total"],
            "total_ser": ser_qty,
            "total_pws": pws_qty,
            "total_qty": total_qty,
        })

        bar_pt = {
            "item_name": item.item_name,
            "category": s["category"],
            "ser": ser_qty,
            "pws": pws_qty,
            "total": total_qty,
        }
        all_bar_items.append(bar_pt)
        cat_bar_items.setdefault(s["category"], []).append(bar_pt)

        item_pts = [
            {"name": "Spare (Available)", "y": total_qty},
            {"name": "Issued to Troops", "y": s["tps_total"]},
            {"name": "Condemned", "y": s["cond_total"]},
        ]
        pie_options.append({"key": item.item_name, "label": item.item_name})
        pie_by_item[item.item_name] = [pt for pt in item_pts if pt["y"] > 0]

    pie_by_item["__ALL__"] = all_spare_pie
    bar_scopes = [{"key": "ALL", "label": "All Categories", "items": all_bar_items}]
    for c in categories:
        bar_scopes.append({"key": c, "label": c, "items": cat_bar_items.get(c, [])})

    return {
        "page_scope": "unit",
        "owner_label": unit_name.replace("_", " ").upper(),
        "back_url": "/unit/",
        "items": items,
        "categories": categories,
        "current_stock_list": current_stock_list,
        "total_fod_qty": total_qty_all,
        "total_fod_ser": total_ser_all,
        "total_fod_pws": total_pws_all,
        "items_with_stock_count": items_with_stock_count,
        "is_read_only": False,
        "chart_payload": {
            "pie_title": "SPARE ITEM SHARE",
            "pie_tooltip": "Visualizes spare (unissued) item share in unit store.",
            "pie_series_name": "Spare Stock",
            "pie_options": pie_options,
            "pie_data_map": pie_by_item,
            "bar_title": "SER vs PWS Spare Stock",
            "bar_tooltip": "Compares unit spare SER vs PWS stock available in store.",
            "bar_scopes": bar_scopes,
        },
    }
