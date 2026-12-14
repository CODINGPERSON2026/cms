from flask import Blueprint, render_template, request, jsonify, session, redirect, abort
from sqlalchemy import or_, func
from extensions import db
from models import LoginUser, OrgLadder, ActionLog, Notification
from models.our_items import (
    IssueVoucher,
    Transactions,
    TrackUnitItems,
    ScmeIssuedItems,
    FodStock,
    ScmeItems,
)

vouchers_bp = Blueprint("vouchers", __name__, url_prefix="/vouchers")


def _normalize_variants(name):
    if not name:
        return set()
    s = name.strip()
    return {
        s.lower(),
        s.replace("_", " ").lower(),
        s.replace(" ", "_").lower(),
    }


def _get_user_scope_names(user):
    """Return normalized lowercase name variants the current user owns / supervises."""
    names = set()
    if not user:
        return names
    names |= _normalize_variants(user.username)
    if user.org and user.org.name:
        names |= _normalize_variants(user.org.name)

    role = (user.role or "").lower()
    if role in ("division_admin", "dou_admin") and user.org:
        # Include all descendant organizations/units in OrgLadder
        def collect(node):
            for ch in (node.children or []):
                names.update(_normalize_variants(ch.name))
                collect(ch)
        collect(user.org)

        # Also include LoginUsers whose org parent is this user's org
        all_users = LoginUser.query.all()
        for lu in all_users:
            if lu.org and lu.org.parent_id == user.org.id:
                names |= _normalize_variants(lu.username)
                names |= _normalize_variants(lu.org.name)

    return names


def _scoped_vouchers_query(user):
    role = (session.get("role") or (user.role if user else "") or "").strip()
    query = IssueVoucher.query
    if role in ("scme", "super_admin", "ORD_BR", "corps_15c"):
        return query

    scope_names = _get_user_scope_names(user)
    if not scope_names:
        return query.filter(db.literal(False))

    scope_list = list(scope_names)
    if role in ("division_admin", "dou_admin"):
        return query.filter(
            or_(
                func.lower(func.trim(IssueVoucher.issued_by)).in_(scope_list),
                func.lower(func.trim(IssueVoucher.received_by)).in_(scope_list),
            )
        )

    return query.filter(
        func.lower(func.trim(IssueVoucher.received_by)).in_(scope_list)
    )


def _can_view_voucher(user, voucher):
    role = (session.get("role") or (user.role if user else "") or "").strip()
    if role in ("scme", "super_admin", "ORD_BR", "corps_15c"):
        return True
    scope_names = _get_user_scope_names(user)
    if not scope_names:
        return False
    rec_variants = _normalize_variants(voucher.received_by)
    iss_variants = _normalize_variants(voucher.issued_by)
    if role in ("division_admin", "dou_admin"):
        return bool(scope_names & (rec_variants | iss_variants))
    return bool(scope_names & rec_variants)


def _can_delete_voucher(user, voucher):
    role = (session.get("role") or (user.role if user else "") or "").strip()
    if role in ("scme", "super_admin"):
        return True
    if role in ("division_admin", "dou_admin"):
        scope_names = _get_user_scope_names(user)
        iss_variants = _normalize_variants(voucher.issued_by)
        return bool(scope_names & iss_variants)
    return False


@vouchers_bp.route("/")
def voucher_list():
    if "user_id" not in session:
        return redirect("/auth/login")

    user = LoginUser.query.get(session["user_id"])
    vouchers = _scoped_vouchers_query(user).order_by(IssueVoucher.issued_at.desc(), IssueVoucher.id.desc()).all()
    units = sorted({v.received_by for v in vouchers if v.received_by})
    role = session.get("role", "")
    if role == "corps_15c":
        back_url = "/15c/"
    elif role in ("scme", "ORD_BR"):
        back_url = "/scme/"
    elif role in ("division_admin", "dou_admin"):
        back_url = "/division_admin/"
    elif role == "unit":
        back_url = "/unit/"
    else:
        back_url = "/"
    can_delete = role in ("scme", "super_admin", "division_admin", "dou_admin")

    return render_template(
        "vouchers/voucher_list.html",
        vouchers=vouchers,
        units=units,
        back_url=back_url,
        user_role=role,
        can_delete=can_delete,
    )


@vouchers_bp.route("/view/<int:voucher_id>")
def view_voucher(voucher_id):
    if "user_id" not in session:
        return redirect("/auth/login")

    user = LoginUser.query.get(session["user_id"])
    voucher = IssueVoucher.query.get_or_404(voucher_id)
    if not _can_view_voucher(user, voucher):
        abort(403)

    return render_template("vouchers/voucher_print.html", voucher=voucher)


@vouchers_bp.route("/api/list", methods=["GET"])
def api_list_vouchers():
    if "user_id" not in session:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    user = LoginUser.query.get(session["user_id"])
    query = _scoped_vouchers_query(user)

    unit_filter = (request.args.get("unit") or "").strip()
    channel_filter = (request.args.get("channel") or "").strip()
    q = (request.args.get("q") or "").strip()

    if unit_filter:
        query = query.filter(func.lower(func.trim(IssueVoucher.received_by)) == unit_filter.lower())
    if channel_filter:
        query = query.filter(IssueVoucher.issue_channel == channel_filter)
    if q:
        like_q = f"%{q}%"
        query = query.filter(
            or_(
                IssueVoucher.voucher_no.ilike(like_q),
                IssueVoucher.item_name.ilike(like_q),
                IssueVoucher.received_by.ilike(like_q),
                IssueVoucher.issued_by.ilike(like_q),
            )
        )

    vouchers = query.order_by(IssueVoucher.issued_at.desc(), IssueVoucher.id.desc()).all()
    return jsonify({"success": True, "vouchers": [v.to_dict() for v in vouchers]})


@vouchers_bp.route("/api/<int:voucher_id>", methods=["GET"])
def api_get_voucher(voucher_id):
    if "user_id" not in session:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    user = LoginUser.query.get(session["user_id"])
    voucher = IssueVoucher.query.get_or_404(voucher_id)
    if not _can_view_voucher(user, voucher):
        return jsonify({"success": False, "message": "Forbidden"}), 403

    return jsonify({"success": True, "voucher": voucher.to_dict()})


def _reverse_voucher_issue(voucher):
    """Reverse transaction, unit held/reserve stock, and issuer stock for a deleted voucher."""
    tx_id = voucher.transaction_id
    issued_by = voucher.issued_by
    received_by = voucher.received_by
    item_id = voucher.item_id
    ser_qty = int(voucher.ser_qty or 0)
    pws_qty = int(voucher.pws_qty or 0)
    total_qty = int(voucher.total_qty or (ser_qty + pws_qty))
    channel = (voucher.issue_channel or "DIRECT_ISSUE").upper()
    v_no = voucher.voucher_no
    stock_type = (voucher.stock_type or "FREE STK").upper()

    # Delete voucher first so FK issue_vouchers.transaction_id -> transactions.id never blocks deleting tx
    db.session.delete(voucher)
    db.session.flush()

    # 1. Delete linked Transaction (removes from 'ISSUED DURING MONTH' and transaction logs)
    tx = Transactions.query.get(tx_id) if tx_id else None
    if not tx and channel != "SCME_ISSUE":
        rec_variants_tx = list(_normalize_variants(received_by))
        iss_variants_tx = list(_normalize_variants(issued_by))
        tx_q = Transactions.query.filter(
            Transactions.item_id == item_id,
            Transactions.ser == ser_qty,
            Transactions.pws == pws_qty,
        )
        if rec_variants_tx:
            tx_q = tx_q.filter(func.lower(func.trim(Transactions.received_by)).in_(rec_variants_tx))
        if iss_variants_tx:
            tx_q = tx_q.filter(func.lower(func.trim(Transactions.issued_by)).in_(iss_variants_tx))
        tx = tx_q.order_by(Transactions.timestamp.desc(), Transactions.id.desc()).first()
    if tx:
        db.session.delete(tx)

    # 1b. Clean up matching issue Notification if present
    try:
        if received_by:
            rec_vars_notif = list(_normalize_variants(received_by))
            notif = (
                Notification.query
                .filter(
                    func.lower(func.trim(Notification.target_user)).in_(rec_vars_notif),
                    Notification.item_id == item_id,
                )
                .order_by(Notification.created_at.desc(), Notification.id.desc())
                .first()
            )
            if notif:
                db.session.delete(notif)
    except Exception:
        pass

    # 2. Reverse receiver's TrackUnitItems ('STOCK HELD')
    rec_variants = list(_normalize_variants(received_by))
    if rec_variants:
        rec_tracks = (
            TrackUnitItems.query
            .filter(
                func.lower(func.trim(TrackUnitItems.unit_name)).in_(rec_variants),
                TrackUnitItems.item_id == item_id,
            )
            .order_by(TrackUnitItems.issued_at.desc(), TrackUnitItems.id.desc())
            .all()
        )
        rem_avail_s = ser_qty
        rem_held_s = ser_qty
        rem_avail_p = pws_qty
        rem_held_p = pws_qty

        for r in rec_tracks:
            if rem_avail_s > 0 and (r.available_ser or 0) > 0:
                d = min(r.available_ser, rem_avail_s)
                r.available_ser -= d
                rem_avail_s -= d
            if rem_held_s > 0 and (r.ser or 0) > 0:
                d = min(r.ser, rem_held_s)
                r.ser -= d
                rem_held_s -= d
            if rem_avail_p > 0 and (r.available_pws or 0) > 0:
                d = min(r.available_pws, rem_avail_p)
                r.available_pws -= d
                rem_avail_p -= d
            if rem_held_p > 0 and (r.pws or 0) > 0:
                d = min(r.pws, rem_held_p)
                r.pws -= d
                rem_held_p -= d

            if r.held_pws is not None:
                r.held_pws = r.pws or 0
            r.available_res = (r.available_ser or 0) + (r.available_pws or 0)
            # Reset held before calc_held() so calc_held() fallback doesn't retain stale held when components hit 0
            r.held = 0
            r.held = r.calc_held()

            is_empty = (
                (r.ser or 0) == 0
                and (r.pws or 0) == 0
                and (r.available_ser or 0) == 0
                and (r.available_pws or 0) == 0
                and (r.available_res or 0) == 0
                and (r.held or 0) == 0
                and (r.auth or 0) == 0
                and (r.condemned_ser or 0) == 0
                and (r.condemned_pws or 0) == 0
            )
            if is_empty:
                db.session.delete(r)

    # 3. Reverse ScmeIssuedItems where applicable
    if rec_variants and channel in ("DIRECT_ISSUE", "SCME_ISSUE"):
        issued_recs = (
            ScmeIssuedItems.query
            .filter(
                func.lower(func.trim(ScmeIssuedItems.unit_name)).in_(rec_variants),
                ScmeIssuedItems.item_id == item_id,
            )
            .order_by(ScmeIssuedItems.id.desc())
            .all()
        )
        rem_issued_tot = total_qty
        for ir in issued_recs:
            if rem_issued_tot <= 0:
                break
            if (ir.held or 0) > 0:
                d = min(ir.held, rem_issued_tot)
                ir.held -= d
                rem_issued_tot -= d
                ir.deficiency = max(0, (ir.unit_authorized or 0) - (ir.held or 0))
            if (ir.held or 0) == 0 and (ir.unit_authorized or 0) == 0:
                db.session.delete(ir)

    # 4. Restore stock back to issuer
    if channel in ("DIRECT_ISSUE", "ECC_ISSUE"):
        fod_rec = (
            FodStock.query
            .filter_by(item_id=item_id)
            .order_by(FodStock.created_at.desc(), FodStock.id.desc())
            .first()
        )
        if fod_rec:
            fod_rec.ser = (fod_rec.ser or 0) + ser_qty
            fod_rec.pws = (fod_rec.pws or 0) + pws_qty
            fod_rec.quantity = (fod_rec.ser or 0) + (fod_rec.pws or 0)
        else:
            item_obj = ScmeItems.query.get(item_id)
            fod_type = "CMD" if stock_type in ("COMD", "CMD") else ("IHQ" if stock_type == "IHQ" else "RES")
            db.session.add(FodStock(
                voucher_no=f"REV-{v_no}",
                category=(item_obj.category if item_obj else "CAT-II"),
                item_id=item_id,
                quantity=ser_qty + pws_qty,
                source="Depo",
                pws=pws_qty,
                ser=ser_qty,
                type=fod_type,
            ))
    elif channel == "DOU_ISSUE":
        iss_variants = list(_normalize_variants(issued_by))
        if iss_variants:
            dou_tracks = (
                TrackUnitItems.query
                .filter(
                    func.lower(func.trim(TrackUnitItems.unit_name)).in_(iss_variants),
                    TrackUnitItems.item_id == item_id,
                )
                .order_by(TrackUnitItems.issued_at.desc(), TrackUnitItems.id.desc())
                .all()
            )
            if dou_tracks:
                target_dou = dou_tracks[0]
                target_dou.available_ser = (target_dou.available_ser or 0) + ser_qty
                target_dou.available_pws = (target_dou.available_pws or 0) + pws_qty
                target_dou.available_res = (target_dou.available_ser or 0) + (target_dou.available_pws or 0)

                rem_s = ser_qty
                rem_p = pws_qty
                for dt_rec in dou_tracks:
                    if rem_s > 0 and (dt_rec.ser or 0) > 0:
                        d = min(dt_rec.ser, rem_s)
                        dt_rec.ser -= d
                        rem_s -= d
                    if rem_p > 0 and (dt_rec.pws or 0) > 0:
                        d = min(dt_rec.pws, rem_p)
                        dt_rec.pws -= d
                        rem_p -= d
                    dt_rec.held = dt_rec.calc_held()


@vouchers_bp.route("/api/<int:voucher_id>", methods=["DELETE"])
def api_delete_voucher(voucher_id):
    if "user_id" not in session:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    user = LoginUser.query.get(session["user_id"])
    voucher = IssueVoucher.query.get_or_404(voucher_id)
    if not _can_delete_voucher(user, voucher):
        return jsonify({"success": False, "message": "Forbidden: You do not have permission to delete this voucher."}), 403

    try:
        v_no = voucher.voucher_no
        item_name = voucher.item_name
        received_by = voucher.received_by
        _reverse_voucher_issue(voucher)
        try:
            db.session.add(ActionLog(
                user_id=session.get("user_id"),
                username=session.get("username", "Unknown"),
                role=session.get("role", "unknown"),
                action_type="DELETE",
                module="Issue Voucher",
                details=f"Deleted Issue Voucher {v_no} and reversed issue stock/transaction (Item: '{item_name}', Unit: {received_by})",
            ))
        except Exception:
            pass
        db.session.commit()
        return jsonify({"success": True, "message": f"Voucher {v_no} and its stock/issue records deleted successfully."})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
