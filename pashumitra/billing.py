from datetime import timedelta
from odoo import api, fields, models
from odoo.exceptions import ValidationError
from .clinic import SERVICES, PACKS, today

PRICES = {"puppy": 4500, "annual": 8000, "groom": 1500, "stay": 900}
METHODS = [("cash", "Cash"), ("card", "Card"), ("upi", "UPI")]


class Batch(models.Model):
    _name = "pm.batch"
    _description = "Pharmacy and food batch"
    name = fields.Char(required=True, string="Product")
    lot = fields.Char(required=True)
    kind = fields.Selection(
        [("medicine", "Pharmacy"), ("food", "Pet food")], required=True
    )
    expiry = fields.Date(required=True)
    quantity = fields.Integer(required=True)
    minimum = fields.Integer(default=5, required=True)
    price = fields.Float(required=True)
    alerted = fields.Boolean()
    _unique = models.Constraint("UNIQUE(name, lot)", "Batch already registered.")
    _limits = models.Constraint(
        "CHECK(quantity >= 0 AND minimum >= 0 AND price > 0)",
        "Check stock and unit price.",
    )

    @api.depends("name", "lot")
    def _compute_display_name(self):
        for b in self:
            b.display_name = f"{b.name} • {b.lot}"

    def write(self, vals):
        if {"expiry", "quantity", "minimum"} & vals.keys():
            vals["alerted"] = False
        return super().write(vals)


class Bill(models.Model):
    _name = "pm.bill"
    _description = "Clinic bill"
    _order = "id desc"
    _rec_name = "pet_id"
    pet_id = fields.Many2one("pm.pet", required=True)
    owner_id = fields.Many2one(related="pet_id.owner_id")
    booking_id = fields.Many2one("pm.booking", copy=False)
    day = fields.Date(default=lambda self: today(), required=True)
    service = fields.Selection(
        SERVICES + PACKS + [("shop", "Pharmacy / food")], required=True
    )
    batch_id = fields.Many2one("pm.batch")
    units = fields.Integer(default=1, required=True)
    consultation = fields.Float(string="Consultation fee")
    coverage = fields.Selection(
        [
            ("general", "General consultation"),
            ("booster", "Annual booster"),
            ("check", "Puppy check-up"),
            ("core", "Core vaccination"),
            ("worm", "Deworming"),
            ("bath", "Beginner bath"),
        ]
    )
    plan_id = fields.Many2one("pm.bill", readonly=True, copy=False)
    gst = fields.Float(string="Service GST %")
    item_gst = fields.Float(string="Item GST %")
    fee = fields.Float(compute="_amounts", store=True, string="Service ₹")
    goods = fields.Float(compute="_amounts", store=True, string="Pharmacy / food ₹")
    discount = fields.Float(compute="_amounts", store=True)
    tax = fields.Float(compute="_amounts", store=True, string="GST ₹")
    total = fields.Float(compute="_amounts", store=True, string="Total ₹")
    advance = fields.Float(string="Advance ₹")
    method = fields.Selection(
        METHODS, default="upi", required=True, string="Advance method"
    )
    balance_method = fields.Selection(
        METHODS, default="upi", required=True, string="Final method"
    )
    state = fields.Selection(
        [("draft", "Draft"), ("posted", "Billed"), ("paid", "Paid")],
        default="draft",
        required=True,
    )
    balance = fields.Float(compute="_balance", store=True, string="Due ₹")
    _booking = models.Constraint(
        "UNIQUE(booking_id)", "This booking already has a bill."
    )

    @api.depends(
        "service",
        "booking_id",
        "consultation",
        "batch_id",
        "units",
        "gst",
        "item_gst",
        "pet_id",
        "day",
        "coverage",
    )
    def _amounts(self):
        for b in self:
            if b.state in ("paid", "posted") and b._origin.id:
                continue
            plan = b._plan()
            fee = PRICES.get(b.service, b.consultation if b.service == "vet" else 0)
            if b.service == "stay":
                fee *= b.booking_id.nights or 1
            goods = b.batch_id.price * b.units
            off = (
                round(goods * 0.1, 2)
                if plan.service == "annual" and b.batch_id.kind == "medicine"
                else 0
            )
            b.fee = 0 if plan and b.coverage else fee
            b.discount = off
            b.goods = goods - off
            b.tax = round((b.goods * b.item_gst + b.fee * b.gst) / 100, 2)
            b.total = round(b.fee + b.goods + b.tax, 2)

    def _plan(self):
        if not self.day or not self.pet_id._origin.id:
            return self.browse()
        kind = (
            "puppy" if self.coverage in ("check", "core", "worm", "bath") else "annual"
        )
        domain = [
            ("state", "=", "paid"),
            ("pet_id", "=", self.pet_id._origin.id),
            ("service", "=", kind),
            ("day", "<=", self.day),
        ]
        if kind == "annual":
            domain.append(("day", ">", self.day - timedelta(days=365)))
        return self.search(domain, order="day desc,id desc", limit=1)

    @api.depends("state", "total", "advance")
    def _balance(self):
        for b in self:
            b.balance = 0 if b.state == "paid" else round(b.total - b.advance, 2)

    @api.constrains("booking_id", "pet_id", "service")
    def _match_booking(self):
        for b in self:
            if b.booking_id and (
                b.booking_id.state == "cancelled"
                or b.booking_id.pet_id != b.pet_id
                or b.booking_id.service != b.service
            ):
                raise ValidationError("Choose a matching, active booking.")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for key in ("fee", "goods", "total", "tax", "discount", "balance"):
                vals.pop(key, None)
            vals.update(state="draft", plan_id=False)
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) & {
            "state",
            "plan_id",
            "fee",
            "goods",
            "total",
            "tax",
            "discount",
            "balance",
        } or any(b.state != "draft" for b in self):
            if set(vals) != {"balance_method"} or any(b.state == "paid" for b in self):
                raise ValidationError(
                    "Issued bills are locked. Use the payment action."
                )
        return super().write(vals)

    def action_half(self):
        self.ensure_one()
        self.advance = round(self.total / 2, 2)

    def action_post(self):
        self.ensure_one()
        self.check_access("write")
        if self.state != "draft":
            raise ValidationError("Already billed.")
        if self.service not in ("vet", "groom") and self.coverage:
            raise ValidationError(
                "Only visits and grooming can redeem package benefits."
            )
        if self.booking_id and (
            self.booking_id.state == "cancelled"
            or self.booking_id.pet_id != self.pet_id
            or self.service != self.booking_id.service
        ):
            raise ValidationError("Match the active booking, pet and service.")
        if self.service == "stay" and not self.booking_id:
            raise ValidationError("Select the boarding reservation.")
        if self.service == "shop" and not self.batch_id:
            raise ValidationError("Choose the product batch.")
        if (
            self.units <= 0
            or self.consultation < 0
            or not all(0 <= g <= 100 for g in (self.gst, self.item_gst))
        ):
            raise ValidationError("Check quantities, consultation fee and GST rates.")
        self.modified(["service", "advance"])
        self.flush_recordset(["total", "balance"])
        plan = self._plan()
        if self.coverage:
            if not plan or self.service != (
                "groom" if self.coverage == "bath" else "vet"
            ):
                raise ValidationError(
                    "Choose a benefit covered by a paid plan for this service."
                )
            limit = {"core": 3, "check": 2, "bath": 1, "worm": 1, "booster": 1}.get(
                self.coverage
            )
            if limit:
                # Serialize claims against the same plan under repeatable read.
                self.env.cr.execute(
                    "UPDATE pm_bill SET write_date=now() WHERE id=%s", [plan.id]
                )
                if (
                    self.search_count(
                        [("plan_id", "=", plan.id), ("coverage", "=", self.coverage)]
                    )
                    >= limit
                ):
                    raise ValidationError("This package benefit is exhausted.")
        if not 0 <= self.advance <= self.total or (
            not self.fee and not self.coverage and self.service == "vet"
        ):
            raise ValidationError("Check the consultation charge and advance amount.")
        batch = self.batch_id
        if batch:
            if batch.expiry < today() or batch.quantity < self.units:
                raise ValidationError("Select an unexpired batch with enough stock.")
            # Only a validated bill may decrement stock for the front desk.
            batch.sudo().write({"quantity": batch.quantity - self.units})
        super().write(dict(state="posted" if self.balance else "paid", plan_id=plan.id))

    def action_pay(self):
        self.ensure_one()
        if self.state != "posted":
            raise ValidationError("Only outstanding bills accept payment.")
        super().write({"state": "paid"})

    @api.model
    def _alerts(self):
        def notify(record, recipients, message, flag):
            emails = set(filter(None, recipients.mapped("email")))
            if emails:
                for email in emails:
                    self.env["mail.mail"].create(
                        {
                            "subject": "PashuMitra reminder",
                            "body_html": message,
                            "email_to": email,
                        }
                    )
                record[flag] = True

        from markupsafe import escape

        desk = self.env.ref("pashumitra.desk").all_user_ids.partner_id
        manager = self.env.ref("pashumitra.manager").all_user_ids.partner_id
        from .clinic import IST
        from datetime import datetime, time

        tomorrow = datetime.combine(today() + timedelta(days=1), time.min) - IST
        for b in self.env["pm.booking"].search(
            [
                ("state", "=", "booked"),
                ("reminded", "=", False),
                ("start_at", ">=", tomorrow),
                ("start_at", "<", tomorrow + timedelta(days=1)),
            ]
        ):
            notify(
                b,
                b.owner_id,
                escape(
                    f"{b.pet_id.name}: appointment tomorrow at {(b.start_at+IST):%H:%M} IST."
                ),
                "reminded",
            )
        for v in self.env["pm.visit"].search(
            [
                ("due", "!=", False),
                ("due", "<=", today() + timedelta(days=7)),
                ("alerted", "=", False),
            ]
        ):
            notify(
                v,
                v.pet_id.owner_id | desk,
                escape(f"{v.pet_id.name}: {v.vaccine} due {v.due}."),
                "alerted",
            )
        for batch in self.env["pm.batch"].search([("alerted", "=", False)]):
            if batch.quantity <= batch.minimum or batch.expiry <= today() + timedelta(
                days=14
            ):
                notify(
                    batch,
                    manager,
                    escape(
                        f"{batch.display_name}: {batch.quantity} left, expires {batch.expiry}."
                    ),
                    "alerted",
                )
