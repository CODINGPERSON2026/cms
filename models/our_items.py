from extensions import db
from datetime import datetime

class OurItems(db.Model):
    __tablename__ = "our_items"

    id = db.Column(
        db.Integer,
        primary_key=True,
        autoincrement=True
    )
    item_name = db.Column(
        db.String(255),
        nullable=False
    )


class ItemRequestTable(db.Model):
    __tablename__ = "item_request_table"

    id = db.Column(db.Integer, primary_key=True)

    item_id = db.Column(
        db.Integer,
        db.ForeignKey("our_items.id"),
        nullable=False
    )

    requested_by = db.Column(
        db.Integer,
        nullable=False
    )

    admin_id = db.Column(
        db.Integer,
        nullable=False
    )

    quantity = db.Column(
        db.Integer,
        nullable=False
    )

    

    reason = db.Column(
        db.String(100)
    )

    priority = db.Column(
        db.String(20),
        default="normal"
    )

    remarks = db.Column(
        db.String(255)
    )

    status = db.Column(
        db.String(20),
        default="pending"
    )

    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    def __init__(self, item_id=None, requested_by=None, admin_id=None, quantity=0, reason="", priority="normal", remarks="", status="pending", **kwargs):
        super().__init__(**kwargs)
        self.item_id = item_id
        self.requested_by = requested_by
        self.admin_id = admin_id
        self.quantity = quantity
        self.reason = reason
        self.priority = priority
        self.remarks = remarks
        self.status = status


class ScmeItems(db.Model):
    __tablename__ = "ecc_scme_items"

    id = db.Column(
        db.Integer,
        primary_key=True,
        autoincrement=True
    )
    item_name = db.Column(
        db.String(255),
        nullable=False
    )
    category = db.Column(
        db.String(50),
        nullable=False
    )
    type = db.Column(
        db.String(50),
        nullable=True
    )

    def __init__(self, item_name, category="CAT-II", type=None):
        self.item_name = item_name
        self.category = category
        self.type = type


class Divs(db.Model):
    __tablename__ = "divs"

    id = db.Column(
        db.Integer,
        primary_key=True,
        autoincrement=True
    )
    name = db.Column(
        db.String(255),
        nullable=False
    )
    authorized_strength = db.Column(
        db.Integer,
        nullable=True,
        default=0
    )
    posted_strength = db.Column(
        db.Integer,
        nullable=True,
        default=0
    )

    def __init__(self, name, authorized_strength=0, posted_strength=0):
        self.name = name
        self.authorized_strength = authorized_strength
        self.posted_strength = posted_strength

# Backward compatibility alias for existing imports
Units = Divs

class Strength(db.Model):
    __tablename__ = "unit_strength"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    unit_name = db.Column(db.String(255), nullable=False)
    posted_strength = db.Column(db.Integer, default=0, nullable=True)
    authorized_strength = db.Column(db.Integer, default=0, nullable=True)

    def __init__(self, unit_name, posted_strength=0, authorized_strength=0):
        self.unit_name = unit_name
        self.posted_strength = posted_strength
        self.authorized_strength = authorized_strength

class TrackUnitItems(db.Model):
    __tablename__ = "track_unit_items"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    unit_name = db.Column(db.String(255), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("ecc_scme_items.id"), nullable=False)
    scale = db.Column(db.String(255), nullable=True)         # Scale of issue (e.g., '1 per indl')
    auth = db.Column(db.Integer, default=0, nullable=False)   # MAX limit of this item for unit
    held = db.Column(db.Integer, default=0, nullable=False)   # Quantity currently held
    ser = db.Column(db.Integer, default=0, nullable=False)    # Serviceable quantity held
    pws = db.Column(db.Integer, default=0, nullable=False)    # Partially working quantity held
    add_knd = db.Column(db.Integer, default=0, nullable=False)
    add_tn_model = db.Column(db.Integer, default=0, nullable=False)
    add_n_area_otg = db.Column(db.Integer, default=0, nullable=False)
    add_idt_ict = db.Column(db.Integer, default=0, nullable=False)
    available_res = db.Column(db.Integer, default=0, nullable=False)
    available_ser = db.Column(db.Integer, default=0, nullable=False)
    available_pws = db.Column(db.Integer, default=0, nullable=False)
    condemned_ser = db.Column(db.Integer, default=0, nullable=False)
    condemned_pws = db.Column(db.Integer, default=0, nullable=False)
    condemnation_date = db.Column(db.DateTime, nullable=True)
    held_pws = db.Column(db.Integer, nullable=True, default=None)
    issued_at = db.Column(db.DateTime, nullable=True, server_default=db.func.now())

    item = db.relationship("ScmeItems", backref="track_unit_records")

    def __init__(self, unit_name, item_id, scale=None, auth=0, held=0, ser=0, pws=0, issued_at=None,
                 add_knd=0, add_tn_model=0, add_n_area_otg=0, add_idt_ict=0,
                 available_res=0, available_ser=0, available_pws=0,
                 condemned_ser=0, condemned_pws=0, condemnation_date=None, held_pws=None):
        self.unit_name = unit_name
        self.item_id = item_id
        self.scale = scale
        self.auth = auth
        self.held = held
        self.ser = ser
        self.pws = pws
        self.issued_at = issued_at
        self.add_knd = add_knd
        self.add_tn_model = add_tn_model
        self.add_n_area_otg = add_n_area_otg
        self.add_idt_ict = add_idt_ict
        self.available_res = available_res
        self.available_ser = available_ser
        self.available_pws = available_pws
        self.condemned_ser = condemned_ser
        self.condemned_pws = condemned_pws
        self.condemnation_date = condemnation_date
        self.held_pws = held_pws

    def calc_held(self):
        components_sum = (self.ser or 0) + (self.pws or 0) + (self.available_ser or 0) + (self.available_pws or 0)
        cond = (self.condemned_ser or 0) + (self.condemned_pws or 0)
        if components_sum > 0:
            return max(0, components_sum - cond)
        return max(0, max(self.held or 0, self.available_res or 0) - cond)



class ItemAuth(db.Model):
    __tablename__ = "item_auth"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    unit_name = db.Column(db.String(255), nullable=True, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("ecc_scme_items.id"), nullable=False)
    auth = db.Column(db.Integer, default=0, nullable=True)
    whole_auth = db.Column(db.Integer, nullable=True)
    whole_res = db.Column(db.Integer, nullable=True)
    scale = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=True, server_default=db.func.now())

    item = db.relationship("ScmeItems", backref="item_auth_records")

    def __init__(self, unit_name=None, item_id=None, auth=None, whole_auth=None, whole_res=None, scale=None):
        self.unit_name = unit_name
        self.item_id = item_id
        self.auth = auth
        self.whole_auth = whole_auth
        self.whole_res = whole_res
        self.scale = scale

class Transactions(db.Model):
    __tablename__ = "transactions"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    issued_by = db.Column(db.String(255), nullable=False)
    received_by = db.Column(db.String(255), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("ecc_scme_items.id"), nullable=False)
    ser = db.Column(db.Integer, default=0, nullable=False)
    pws = db.Column(db.Integer, default=0, nullable=False)
    scale = db.Column(db.String(255), nullable=True)
    type = db.Column(db.String(50), nullable=True)
    remarks = db.Column(db.String(255), nullable=True)
    timestamp = db.Column(db.DateTime, nullable=True, server_default=db.func.now())

    item = db.relationship("ScmeItems", backref="transaction_records")

    def __init__(self, issued_by, received_by, item_id, ser=0, pws=0, scale=None, type=None, remarks=None, timestamp=None):
        self.issued_by = issued_by
        self.received_by = received_by
        self.item_id = item_id
        self.ser = ser
        self.pws = pws
        self.scale = scale
        self.type = type
        self.remarks = remarks
        if timestamp:
            self.timestamp = timestamp

class ScmeIssuedItems(db.Model):
    __tablename__ = "scme_issued_items"

    id = db.Column(
        db.Integer,
        primary_key=True,
        autoincrement=True
    )

    
    unit_name = db.Column(
        db.String(255),
        nullable=False
    )
    item_id = db.Column(
        db.Integer,
        db.ForeignKey("ecc_scme_items.id"),
        nullable=False
    )
    a_u = db.Column(                  # CHANGED: Integer -> String ('Nos' / 'Prs')
        db.String(10),
        nullable=False
    )
    unit_authorized = db.Column(      # NEW: max count allowed for the unit
        db.Integer,
        nullable=False
    )
    scale = db.Column(                # CHANGED: Integer -> String ('50%')
        db.String(10),
        nullable=False
    )
    held = db.Column(
        db.Integer,
        nullable=False
    )
    deficiency = db.Column(           # now = unit_authorized - held
        db.Integer,
        nullable=False
    )
    created_at = db.Column(
        db.DateTime,
        server_default=db.func.now()
    )

    item = db.relationship("ScmeItems", backref="issued_items")

    def __init__(self,unit_name, item_id, a_u,
                 unit_authorized, scale, held, deficiency):
        
        self.unit_name = unit_name
        self.item_id = item_id
        self.a_u = a_u
        self.unit_authorized = unit_authorized
        self.scale = scale
        self.held = held
        self.deficiency = deficiency





class FodStock(db.Model):
    __tablename__ = "fod_stock_table"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    voucher_no = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("ecc_scme_items.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    source = db.Column(db.String(20), nullable=False)   # Depo / LP
    pws = db.Column(db.Integer, nullable=False, default=0)
    ser = db.Column(db.Integer, nullable=False, default=0)
    type = db.Column(db.String(20), nullable=False)     # RES / IHQ / CMD
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    item = db.relationship("ScmeItems", backref="fod_stocks")

    def __init__(self, voucher_no, category, item_id, quantity, source, pws, ser, type):
        self.voucher_no = voucher_no
        self.category = category
        self.item_id = item_id
        self.quantity = quantity
        self.source = source
        self.pws = pws
        self.ser = ser
        self.type = type


class ArmyPersonnel(db.Model):
    __tablename__ = "army_personnel"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    army_number = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    rank = db.Column(db.String(50), nullable=False)
    company = db.Column(db.String(100), nullable=True)
    unit_name = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    def __init__(self, army_number, name, rank, company=None, unit_name=None):
        self.army_number = army_number
        self.name = name
        self.rank = rank
        self.company = company
        self.unit_name = unit_name


class UnitTpsStock(db.Model):
    __tablename__ = "unit_tps_stock"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    unit_name = db.Column(db.String(100), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("ecc_scme_items.id"), nullable=False)
    army_number = db.Column(db.String(50), db.ForeignKey("army_personnel.army_number"), nullable=True)
    tps_ser = db.Column(db.Integer, nullable=False, default=0)
    tps_pws = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, server_default=db.func.now(), onupdate=db.func.now())

    item = db.relationship("ScmeItems", backref="tps_stocks")
    personnel = db.relationship("ArmyPersonnel", backref="tps_stocks", foreign_keys=[army_number])

    def __init__(self, unit_name, item_id, army_number=None, tps_ser=0, tps_pws=0):
        self.unit_name = unit_name
        self.item_id = item_id
        self.army_number = army_number
        self.tps_ser = tps_ser
        self.tps_pws = tps_pws


class CondemnationRequest(db.Model):
    """
    Tracks per-item condemnation board requests raised by a unit.
    2-tier workflow: Unit submits ('pending_dou') -> DOU approves ('approved') | rejects ('rejected').
    On DOU approval, req_ser/req_pws are accumulated into TrackUnitItems.condemned_ser/pws.
    """
    __tablename__ = "condemnation_requests"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # Requesting unit
    unit_name = db.Column(db.String(255), nullable=False, index=True)

    # Parent DOU name (resolved at request time from OrgLadder)
    parent_dou_name = db.Column(db.String(255), nullable=False, index=True)

    # Item being condemned
    item_id = db.Column(db.Integer, db.ForeignKey("ecc_scme_items.id"), nullable=False)

    # Condemnation Number & Attached PDF
    condemnation_no = db.Column(db.String(100), nullable=True)
    pdf_filename = db.Column(db.String(255), nullable=True)
    pdf_original_name = db.Column(db.String(255), nullable=True)

    # Quantities requested (absolute — what the unit wants to condemn in this request)
    req_ser = db.Column(db.Integer, nullable=False, default=0)
    req_pws = db.Column(db.Integer, nullable=False, default=0)

    # Reason / remarks provided by unit
    reason = db.Column(db.String(500), nullable=True)

    # Disposal / Certificate tracking
    salvage_rv = db.Column(db.Boolean, default=False, nullable=False)
    destruction_certificate = db.Column(db.Boolean, default=False, nullable=False)

    # Status: 'pending_dou' (or legacy 'pending') | 'pending_fod' | 'approved' | 'rejected'
    status = db.Column(db.String(20), nullable=False, default='pending_dou', index=True)

    # Reviewer info (DOU -> FOD)
    dou_reviewed_by = db.Column(db.String(255), nullable=True)
    dou_reviewed_at = db.Column(db.DateTime, nullable=True)
    fod_reviewed_by = db.Column(db.String(255), nullable=True)
    fod_reviewed_at = db.Column(db.DateTime, nullable=True)
    reviewed_by = db.Column(db.String(255), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    rejection_reason = db.Column(db.String(500), nullable=True)

    # Audit timestamps
    requested_by_user_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    item = db.relationship("ScmeItems", backref="condemnation_requests")

    def __init__(self, unit_name, parent_dou_name, item_id,
                 req_ser=0, req_pws=0, condemnation_no=None,
                 pdf_filename=None, pdf_original_name=None,
                 reason=None, status='pending_dou', requested_by_user_id=None,
                 salvage_rv=False, destruction_certificate=False):
        self.unit_name = unit_name
        self.parent_dou_name = parent_dou_name
        self.item_id = item_id
        self.req_ser = req_ser
        self.req_pws = req_pws
        self.condemnation_no = condemnation_no
        self.pdf_filename = pdf_filename
        self.pdf_original_name = pdf_original_name
        self.reason = reason
        self.status = status
        self.requested_by_user_id = requested_by_user_id
        self.salvage_rv = salvage_rv
        self.destruction_certificate = destruction_certificate

    def to_dict(self):
        norm_status = "pending_dou" if self.status == "pending" else (self.status or "pending_dou")
        return {
            "id": self.id,
            "unit_name": self.unit_name,
            "parent_dou_name": self.parent_dou_name,
            "item_id": self.item_id,
            "item_name": self.item.item_name if self.item else f"Item #{self.item_id}",
            "condemnation_no": self.condemnation_no or "",
            "pdf_filename": self.pdf_filename or "",
            "pdf_original_name": self.pdf_original_name or "",
            "pdf_url": f"/condemnation/pdf/{self.pdf_filename}" if self.pdf_filename else "",
            "req_ser": self.req_ser or 0,
            "req_pws": self.req_pws or 0,
            "salvage_rv": bool(self.salvage_rv),
            "destruction_certificate": bool(self.destruction_certificate),
            "reason": self.reason or "",
            "status": norm_status,
            "dou_reviewed_by": self.dou_reviewed_by or "",
            "dou_reviewed_at": self.dou_reviewed_at.strftime("%d-%m-%Y %H:%M") if self.dou_reviewed_at else "",
            "fod_reviewed_by": self.fod_reviewed_by or "",
            "fod_reviewed_at": self.fod_reviewed_at.strftime("%d-%m-%Y %H:%M") if self.fod_reviewed_at else "",
            "rejection_reason": self.rejection_reason or "",
            "reviewed_by": self.reviewed_by or "",
            "reviewed_at": self.reviewed_at.strftime("%d-%m-%Y %H:%M") if self.reviewed_at else "",
            "created_at": self.created_at.strftime("%d-%m-%Y") if self.created_at else "",
        }


def apply_condemnation_to_track(cond_req, now_dt=None):
    """
    Accumulate approved condemnation quantities into TrackUnitItems for the unit+item
    and recalculate net held/ser/pws. Called upon final FOD approval.
    """
    dt = now_dt or datetime.now()
    u_name = (cond_req.unit_name or "").strip()
    parent_dou_name = (cond_req.parent_dou_name or "").strip()
    curr_item_id = cond_req.item_id
    curr_ser = int(cond_req.req_ser or 0)
    curr_pws = int(cond_req.req_pws or 0)

    unit_name_lowers = list({
        u_name.lower(),
        u_name.replace('_', ' ').lower(),
        u_name.replace(' ', '_').lower(),
    })

    track_rec = TrackUnitItems.query.filter(
        db.func.lower(db.func.trim(TrackUnitItems.unit_name)).in_(unit_name_lowers),
        TrackUnitItems.item_id == curr_item_id
    ).first()

    if track_rec:
        track_rec.condemned_ser = (track_rec.condemned_ser or 0) + curr_ser
        track_rec.condemned_pws = (track_rec.condemned_pws or 0) + curr_pws
        track_rec.condemnation_date = dt
        new_cond_ser = track_rec.condemned_ser
        new_cond_pws = track_rec.condemned_pws
    else:
        track_rec = TrackUnitItems(
            unit_name=u_name,
            item_id=curr_item_id,
            condemned_ser=curr_ser,
            condemned_pws=curr_pws,
            condemnation_date=dt
        )
        db.session.add(track_rec)
        new_cond_ser = curr_ser
        new_cond_pws = curr_pws

    all_rec_trans = Transactions.query.filter(
        db.func.lower(db.func.trim(Transactions.received_by)).in_(unit_name_lowers),
        Transactions.item_id == curr_item_id
    ).all()

    trans_list = all_rec_trans
    if parent_dou_name and all_rec_trans:
        p_names = {
            parent_dou_name.lower(),
            parent_dou_name.replace('_', ' ').lower(),
            parent_dou_name.replace(' ', '_').lower(),
        }
        dou_filtered = [
            t for t in all_rec_trans
            if (t.issued_by or "").strip().lower() in p_names
        ]
        if dou_filtered:
            trans_list = dou_filtered

    if trans_list:
        orig_dou_ser = sum(t.ser or 0 for t in trans_list)
        orig_dou_pws = sum(t.pws or 0 for t in trans_list)
    else:
        orig_dou_ser = (track_rec.available_ser or 0) or (track_rec.ser or 0)
        orig_dou_pws = (track_rec.available_pws or 0) or (track_rec.pws or 0)
        if orig_dou_ser == 0 and orig_dou_pws == 0 and (track_rec.held or 0) > 0:
            orig_dou_ser = track_rec.held or 0

    orig_held_total = orig_dou_ser + orig_dou_pws
    total_condemned = new_cond_ser + new_cond_pws
    new_dou_held = max(0, orig_held_total - total_condemned)

    custom_held_pws = getattr(track_rec, 'held_pws', None)
    rem_ser = max(0, orig_dou_ser - new_cond_ser)
    rem_pws = max(0, orig_dou_pws - new_cond_pws)
    if rem_ser + rem_pws > new_dou_held:
        if new_cond_pws > orig_dou_pws:
            rem_ser = max(0, rem_ser - (new_cond_pws - orig_dou_pws))
        if new_cond_ser > orig_dou_ser:
            rem_pws = max(0, rem_pws - (new_cond_ser - orig_dou_ser))

    if custom_held_pws is not None and new_dou_held > 0:
        new_dou_pws = max(0, min(new_dou_held, int(custom_held_pws)))
        new_dou_ser = new_dou_held - new_dou_pws
    elif (orig_dou_ser + orig_dou_pws) > 0 and new_dou_held > 0:
        new_dou_ser = rem_ser
        new_dou_pws = max(0, new_dou_held - new_dou_ser)
    elif new_dou_held > 0:
        new_dou_ser = new_dou_held
        new_dou_pws = 0
    else:
        new_dou_ser = 0
        new_dou_pws = 0

    track_rec.held = new_dou_held
    track_rec.held_pws = new_dou_pws
    track_rec.ser = new_dou_ser
    track_rec.pws = new_dou_pws

    return {
        "item_id": curr_item_id,
        "condemned_ser": new_cond_ser,
        "condemned_pws": new_cond_pws,
        "dou_ser": new_dou_ser,
        "dou_pws": new_dou_pws,
        "dou_held": new_dou_held,
        "total_stock": new_dou_held,
        "orig_held_total": orig_held_total,
    }


class IssueVoucher(db.Model):
    """Stores auto-generated Issue Vouchers whenever items are issued to a unit."""
    __tablename__ = "issue_vouchers"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    voucher_no = db.Column(db.String(64), unique=True, nullable=False, index=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey("transactions.id"), nullable=True)
    issued_by = db.Column(db.String(255), nullable=False)
    received_by = db.Column(db.String(255), nullable=False, index=True)
    item_id = db.Column(db.Integer, db.ForeignKey("ecc_scme_items.id"), nullable=False)
    item_name = db.Column(db.String(255), nullable=False)
    item_category = db.Column(db.String(100), nullable=True)
    a_u = db.Column(db.String(20), nullable=False, default="Nos")
    ser_qty = db.Column(db.Integer, nullable=False, default=0)
    pws_qty = db.Column(db.Integer, nullable=False, default=0)
    total_qty = db.Column(db.Integer, nullable=False, default=0)
    scale = db.Column(db.String(255), nullable=True)
    stock_type = db.Column(db.String(50), nullable=True)
    issue_channel = db.Column(db.String(50), nullable=False, default="DIRECT_ISSUE")
    remarks = db.Column(db.String(500), nullable=True)
    issued_by_user_id = db.Column(db.Integer, nullable=True)
    issued_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    item = db.relationship("ScmeItems", backref="issue_vouchers")
    transaction = db.relationship("Transactions", backref="issue_voucher")

    def __init__(self, voucher_no, issued_by, received_by, item_id, item_name,
                 item_category=None, a_u="Nos", ser_qty=0, pws_qty=0, total_qty=0,
                 scale=None, stock_type=None, issue_channel="DIRECT_ISSUE",
                 remarks=None, transaction_id=None, issued_by_user_id=None, issued_at=None):
        self.voucher_no = voucher_no
        self.transaction_id = transaction_id
        self.issued_by = issued_by
        self.received_by = received_by
        self.item_id = item_id
        self.item_name = item_name
        self.item_category = item_category
        self.a_u = a_u or "Nos"
        self.ser_qty = ser_qty or 0
        self.pws_qty = pws_qty or 0
        self.total_qty = total_qty or ((ser_qty or 0) + (pws_qty or 0))
        self.scale = scale
        self.stock_type = stock_type
        self.issue_channel = issue_channel
        self.remarks = remarks
        self.issued_by_user_id = issued_by_user_id
        self.issued_at = issued_at or datetime.now()

    def to_dict(self):
        return {
            "id": self.id,
            "voucher_no": self.voucher_no,
            "transaction_id": self.transaction_id,
            "issued_by": self.issued_by,
            "received_by": self.received_by,
            "item_id": self.item_id,
            "item_name": self.item_name,
            "item_category": self.item_category or "",
            "a_u": self.a_u or "Nos",
            "ser_qty": self.ser_qty or 0,
            "pws_qty": self.pws_qty or 0,
            "total_qty": self.total_qty or 0,
            "scale": self.scale or "",
            "stock_type": self.stock_type or "FREE STK",
            "issue_channel": self.issue_channel or "DIRECT_ISSUE",
            "remarks": self.remarks or "",
            "issued_at": self.issued_at.strftime("%d %b %Y, %H:%M") if self.issued_at else "",
            "issued_date": self.issued_at.strftime("%d %b %Y") if self.issued_at else "",
            "view_url": f"/vouchers/view/{self.id}",
        }


def generate_next_issue_voucher_no(now_dt=None):
    """Generate a unique sequential Issue Voucher number in IV-YYYY-NNNN format."""
    dt = now_dt or datetime.now()
    prefix = f"IV-{dt.year}-"
    existing = (
        IssueVoucher.query
        .filter(IssueVoucher.voucher_no.like(f"{prefix}%"))
        .order_by(IssueVoucher.id.desc())
        .all()
    )
    max_seq = 0
    for v in existing:
        tail = v.voucher_no[len(prefix):]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    seq = max_seq + 1
    candidate = f"{prefix}{seq:04d}"
    while IssueVoucher.query.filter_by(voucher_no=candidate).first() is not None:
        seq += 1
        candidate = f"{prefix}{seq:04d}"
    return candidate


def create_issue_voucher(issued_by, received_by, item, ser_qty=0, pws_qty=0,
                         total_qty=None, scale=None, stock_type=None, a_u="Nos",
                         issue_channel="DIRECT_ISSUE", remarks=None,
                         transaction_id=None, issued_by_user_id=None, issued_at=None):
    """Create and stage a new IssueVoucher record in the current SQLAlchemy session."""
    dt = issued_at or datetime.now()
    ser_val = int(ser_qty or 0)
    pws_val = int(pws_qty or 0)
    tot_val = int(total_qty) if total_qty is not None else (ser_val + pws_val)

    item_id = item.id if hasattr(item, "id") else int(item)
    item_name = item.item_name if hasattr(item, "item_name") else f"Item #{item_id}"
    item_category = getattr(item, "category", None) if hasattr(item, "category") else None

    voucher_no = generate_next_issue_voucher_no(dt)
    voucher = IssueVoucher(
        voucher_no=voucher_no,
        transaction_id=transaction_id,
        issued_by=issued_by,
        received_by=received_by,
        item_id=item_id,
        item_name=item_name,
        item_category=item_category,
        a_u=a_u or "Nos",
        ser_qty=ser_val,
        pws_qty=pws_val,
        total_qty=tot_val,
        scale=scale,
        stock_type=stock_type,
        issue_channel=issue_channel,
        remarks=remarks,
        issued_by_user_id=issued_by_user_id,
        issued_at=dt,
    )
    db.session.add(voucher)
    db.session.flush()
    return voucher
