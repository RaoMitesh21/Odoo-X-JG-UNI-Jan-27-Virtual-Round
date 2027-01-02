from datetime import datetime, timedelta
from psycopg2.errors import ExclusionViolation
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import email_normalize

IST = timedelta(hours=5, minutes=30)
SPECIES = [("dog", "Dog"), ("cat", "Cat")]
SERVICES = [("vet", "Consultation"), ("groom", "Full grooming"), ("stay", "Boarding")]
PACKS = [("puppy", "Puppy Starter Pack"), ("annual", "Annual Wellness Plan")]


def today():
    return (datetime.utcnow() + IST).date()


class Pet(models.Model):
    _name = "pm.pet"
    _description = "Pet"
    _rec_names_search = ["name", "owner_id", "breed"]

    name = fields.Char(required=True)
    owner_id = fields.Many2one("res.partner", required=True, ondelete="restrict")
    phone = fields.Char(related="owner_id.phone")
    species = fields.Selection(SPECIES, required=True)
    breed = fields.Char(required=True)
    born = fields.Date(required=True, string="Date of birth")
    age = fields.Char(compute="_age")
    weight = fields.Float(string="Intake weight (kg)", required=True)
    allergies = fields.Text()
    temperament = fields.Selection(
        [("calm", "Calm"), ("anxious", "Anxious"), ("reactive", "Reactive")],
        required=True,
    )
    photo = fields.Image(max_width=1024, max_height=1024)
    certificate = fields.Binary(attachment=True)
    bookings = fields.One2many("pm.booking", "pet_id")
    visits = fields.One2many("pm.visit", "pet_id")
    bills = fields.One2many("pm.bill", "pet_id")

    owner_email = fields.Char(related="owner_id.email")

    def action_invite_parent(self):
        self.ensure_one()
        if not self.env.user.has_group("pashumitra.desk"):
            raise AccessError("Only the front desk can invite parents.")
        self.check_access("write")
        parent = self.owner_id
        parent.check_access("read")
        email = email_normalize(parent.email)
        if not email or parent.is_company or not parent.active:
            raise ValidationError("Select an active individual with a valid email.")
        users = self.env["res.users"].with_context(active_test=False).sudo()
        if users.search_count(
            ["|", ("partner_id", "=", parent.id), ("login", "=ilike", email)]
        ):
            raise ValidationError(
                "An account already exists. Ask an administrator to review access."
            )
        wizard = (
            self.env["portal.wizard"]
            .with_context({})
            .sudo()
            .create({"partner_ids": [fields.Command.set([parent.id])]})
        )
        wizard.user_ids.ensure_one().action_grant_access()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Parent portal access granted",
                "message": email,
                "type": "success",
                "sticky": False,
            },
        }

    @api.depends("born")
    def _age(self):
        for pet in self:
            months = (
                (today().year - pet.born.year) * 12
                + today().month
                - pet.born.month
                - (today().day < pet.born.day)
                if pet.born
                else 0
            )
            pet.age = f"{months//12} yr {months%12} mo"

    @api.constrains("born", "weight")
    def _validate(self):
        if any(p.born > today() or p.weight <= 0 for p in self):
            raise ValidationError(
                "Provide a past or current birth date and positive weight."
            )

    def write(self, vals):
        if {"species", "owner_id"} & vals.keys() and (
            self.mapped("bookings")
            or self.mapped("visits")
            or self.sudo().mapped("bills")
        ):
            raise ValidationError(
                "Keep the species and owner consistent with booking history."
            )
        result = super().write(vals)
        if "temperament" in vals:
            self.mapped("bookings").filtered(lambda b: b.state == "booked")._validate()
        return result


class Enquiry(models.Model):
    _name = "pm.enquiry"
    _description = "Enquiry"
    _rec_name = "pet_id"
    pet_id = fields.Many2one("pm.pet", required=True)
    owner_id = fields.Many2one(related="pet_id.owner_id")
    channel = fields.Selection(
        [("call", "Phone"), ("walk", "Walk-in"), ("wa", "WhatsApp")], required=True
    )
    service = fields.Selection(SERVICES, required=True)
    notes = fields.Text()
    bookings = fields.One2many("pm.booking", "enquiry_id")

    def action_book(self):
        self.ensure_one()
        return dict(
            type="ir.actions.act_window",
            res_model="pm.booking",
            views=[(False, "form")],
            context=dict(
                default_pet_id=self.pet_id.id,
                default_service=self.service,
                default_enquiry_id=self.id,
            ),
        )


class Resource(models.Model):
    _name = "pm.resource"
    _description = "Clinic resource"
    name = fields.Char(required=True)
    kind = fields.Selection(
        [
            ("vet", "Vet"),
            ("groom", "Groomer"),
            ("room", "Consultation room"),
            ("bay", "Grooming bay"),
        ]
        + SPECIES,
        required=True,
    )
    senior = fields.Boolean()
    active = fields.Boolean(default=True)
    unavailable = fields.Boolean(string="Off duty / closed")
    leave_from = fields.Date()
    leave_until = fields.Date()
    _leave_range = models.Constraint(
        "CHECK ((leave_from IS NULL AND leave_until IS NULL) OR (leave_from IS NOT NULL AND leave_until IS NOT NULL AND leave_from <= leave_until))",
        "Enter both closure dates in chronological order.",
    )

    def _closed(self, start, end):
        if not self.active:
            return True
        if self.unavailable or not (start and end and self.leave_from):
            return self.unavailable
        return (start + IST).date() <= self.leave_until and (
            end + IST - timedelta(seconds=1)
        ).date() >= self.leave_from

    @api.constrains("unavailable", "leave_from", "leave_until")
    def _check_existing_bookings(self):
        for resource in self:
            if not (resource.unavailable or resource.leave_from):
                continue
            upcoming = self.env["pm.booking"].search(
                [
                    ("state", "in", ["booked", "in"]),
                    ("end_at", ">", datetime.utcnow()),
                    "|",
                    ("staff_id", "=", resource.id),
                    ("space_id", "=", resource.id),
                ],
                order="start_at",
            )
            for booking in upcoming:
                if resource._closed(booking.start_at, booking.end_at):
                    when = (booking.start_at + IST).strftime("%d %b %Y at %H:%M IST")
                    raise ValidationError(
                        f"{resource.name} is assigned to {booking.pet_id.name} on {when}. "
                        "Resolve the booking or change the closure dates first."
                    )

    _unique = models.Constraint("UNIQUE(name)", "This resource already exists.")

    def write(self, vals):
        if (
            "active" in vals
            and not vals["active"]
            and self.env["pm.booking"].search_count(
                ["|", ("staff_id", "in", self.ids), ("space_id", "in", self.ids)]
            )
        ):
            raise ValidationError(
                "Only unused resources can be archived. Use closure dates for existing resources."
            )
        if {"kind", "senior"} & vals.keys() and self.env["pm.booking"].search_count(
            ["|", ("staff_id", "in", self.ids), ("space_id", "in", self.ids)]
        ):
            raise ValidationError(
                "Resource type and qualifications are locked after use."
            )
        return super().write(vals)


def exclusion(column):
    # Built-in range operators keep simultaneous reservations safe without btree_gist.
    return models.Constraint(
        f"EXCLUDE USING gist (int8range({column}, {column}, '[]') WITH &&, "
        f"tsrange(start_at, end_at, '[)') WITH &&) WHERE (state != 'cancelled' AND {column} IS NOT NULL)",
        "Overlapping reservation. Choose another time or resource.",
    )


class Booking(models.Model):
    _name = "pm.booking"
    _description = "Booking"
    _order = "start_at desc"
    _rec_name = "pet_id"
    pet_id = fields.Many2one("pm.pet", required=True)
    owner_id = fields.Many2one(related="pet_id.owner_id")
    temperament = fields.Selection(related="pet_id.temperament")
    enquiry_id = fields.Many2one("pm.enquiry")
    service = fields.Selection(SERVICES, required=True, default="vet")
    emergency = fields.Boolean(string="Emergency walk-in")
    staff_id = fields.Many2one("pm.resource", string="Practitioner")
    space_id = fields.Many2one(
        "pm.resource", required=True, string="Room, bay or kennel"
    )
    start_at = fields.Datetime(required=True)
    nights = fields.Integer(default=1)
    end_at = fields.Datetime(compute="_end", store=True, precompute=True)
    state = fields.Selection(
        [
            ("booked", "Booked"),
            ("in", "Checked in"),
            ("done", "Completed"),
            ("cancelled", "Cancelled"),
        ],
        required=True,
        default="booked",
    )
    diet = fields.Text()
    medication = fields.Text()
    tasks = fields.One2many("pm.care", "booking_id")
    bills = fields.One2many("pm.bill", "booking_id")
    reminded = fields.Boolean(copy=False)
    available_spaces = fields.Many2many(
        "pm.resource", compute="_availability", string="Free spaces"
    )
    available_staff = fields.Many2many(
        "pm.resource", compute="_availability", string="Free practitioners"
    )

    @api.depends("pet_id", "service", "start_at", "end_at", "nights")
    def _availability(self):
        resources = self.env["pm.resource"].search([("unavailable", "=", False)])
        for b in self:
            kind = {"vet": "room", "groom": "bay", "stay": b.pet_id.species}.get(
                b.service
            )
            taken = self.browse()
            if b.start_at and b.end_at:
                taken = self.search(
                    [
                        ("state", "!=", "cancelled"),
                        ("id", "!=", b._origin.id or 0),
                        ("start_at", "<", b.end_at),
                        ("end_at", ">", b.start_at),
                    ]
                )
            opened = resources.filtered(lambda r: not r._closed(b.start_at, b.end_at))
            b.available_spaces = (
                opened.filtered(lambda r: r.kind == kind) - taken.space_id
            )
            b.available_staff = (
                opened.filtered(
                    lambda r: r.kind == b.service
                    and (
                        b.service != "groom"
                        or b.pet_id.temperament == "calm"
                        or r.senior
                    )
                )
                - taken.staff_id
            )

    @api.onchange("service", "pet_id", "start_at", "nights")
    def _refresh_resources(self):
        if self.staff_id and self.staff_id not in self.available_staff:
            self.staff_id = False
        if self.space_id and self.space_id not in self.available_spaces:
            self.space_id = False

    _staff_slot = exclusion("staff_id")
    _space_slot = exclusion("space_id")
    _pet_slot = exclusion("pet_id")

    @api.depends("start_at", "service", "nights")
    def _end(self):
        for b in self:
            minutes = {"vet": 20, "groom": 60, "stay": 1440 * max(1, b.nights)}.get(
                b.service, 0
            )
            b.end_at = b.start_at and b.start_at + timedelta(minutes=minutes)

    @api.constrains(
        "pet_id",
        "service",
        "enquiry_id",
        "staff_id",
        "space_id",
        "start_at",
        "nights",
        "state",
    )
    def _validate(self):
        for b in self.filtered(lambda x: x.state == "booked"):
            if b.enquiry_id and (
                b.enquiry_id.pet_id != b.pet_id or b.enquiry_id.service != b.service
            ):
                raise ValidationError("Match the pet and service on the enquiry.")
            expected = {"vet": "room", "groom": "bay", "stay": b.pet_id.species}[
                b.service
            ]
            if b.space_id.kind != expected or b.space_id._closed(b.start_at, b.end_at):
                raise ValidationError(
                    "Choose an open room, bay or species-compatible kennel."
                )
            if b.service == "stay":
                if b.staff_id or not 1 <= b.nights <= 365:
                    raise ValidationError(
                        "Leave practitioner blank and choose 1–365 nights."
                    )
            else:
                if b.staff_id.kind != b.service or b.staff_id._closed(
                    b.start_at, b.end_at
                ):
                    raise ValidationError(
                        "Choose an available practitioner for this service."
                    )
                start, end = b.start_at + IST, b.end_at + IST
                if (
                    start.hour < 9
                    or end.date() != start.date()
                    or end.time() > datetime.min.replace(hour=20).time()
                ):
                    raise ValidationError(
                        "Appointments must fit between 09:00 and 20:00 IST."
                    )
                if (
                    b.service == "groom"
                    and b.pet_id.temperament != "calm"
                    and not b.staff_id.senior
                ):
                    raise ValidationError("Choose a senior groomer for this pet.")
            overlap = [
                ("id", "!=", b.id),
                ("state", "!=", "cancelled"),
                ("start_at", "<", b.end_at),
                ("end_at", ">", b.start_at),
                "|",
                ("pet_id", "=", b.pet_id.id),
                ("space_id", "=", b.space_id.id),
            ]
            if b.staff_id:
                overlap = (
                    overlap[:-3]
                    + ["|", ("staff_id", "=", b.staff_id.id)]
                    + overlap[-3:]
                )
            if self.search_count(overlap):
                raise ValidationError(
                    "Pet, practitioner or space already booked. Choose another slot."
                )

    def _claim_slots(self, values):
        # Do not wait on a competing INSERT into the same GiST exclusion index.
        # Separate advisory lock namespaces for pets and physical resources.
        keys = {
            (ns, vals.get(key))
            for vals in values
            for ns, key in [(72101, "pet_id"), (72102, "space_id"), (72102, "staff_id")]
            if vals.get(key)
        }
        for ns, rid in sorted(keys):
            self.env.cr.execute(
                "SELECT pg_try_advisory_xact_lock(%s, %s)", [ns, int(rid)]
            )
            if not self.env.cr.fetchone()[0]:
                raise ValidationError(
                    "Another reservation is being saved. Refresh and retry."
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.pop("end_at", None)
            vals["state"] = "booked"
        try:
            with self.env.cr.savepoint():
                self._claim_slots(vals_list)
                return super().create(vals_list)
        except ExclusionViolation as exc:
            raise ValidationError(
                "Slot occupied. Choose another time, practitioner or space."
            ) from exc

    def write(self, vals):
        if "state" in vals or "end_at" in vals:
            raise ValidationError("Use the booking actions.")
        if set(vals) - {"reminded", "diet", "medication"}:
            reassignment = set(vals) <= {"space_id", "staff_id", "diet", "medication"}
            if any(
                b.state != "booked" or (not reassignment and b.sudo().bills)
                for b in self
            ):
                raise ValidationError(
                    "Only unbilled reservations can change time or service. "
                    "For a billed reservation, reassign the practitioner or space at the same time."
                )
            if "start_at" in vals or "pet_id" in vals:
                vals["reminded"] = False
        try:
            with self.env.cr.savepoint():
                if set(vals) & {
                    "start_at",
                    "nights",
                    "staff_id",
                    "space_id",
                    "pet_id",
                    "service",
                }:
                    self._claim_slots(
                        [
                            dict(
                                pet_id=vals.get("pet_id", b.pet_id.id),
                                staff_id=vals.get("staff_id", b.staff_id.id),
                                space_id=vals.get("space_id", b.space_id.id),
                            )
                            for b in self
                        ]
                    )
                return super().write(vals)
        except ExclusionViolation as exc:
            raise ValidationError("Slot occupied. Choose a free slot.") from exc

    def _move(self, before, after):
        self.ensure_one()
        self.check_access("write")
        if self.state != before:
            raise ValidationError("This booking has already changed.")
        super().write({"state": after})

    def action_cancel(self):
        self.ensure_one()
        self.check_access("write")
        with self.env.cr.savepoint():
            if self.bills:
                self.bills._void_booking_draft()
            self._move("booked", "cancelled")

    def action_start(self):
        self._validate()
        self._move("booked", "in")
        if self.service == "stay":
            self.env["pm.care"].create(
                [
                    dict(
                        booking_id=self.id,
                        day=(self.start_at + IST).date() + timedelta(days=i),
                    )
                    for i in range(self.nights)
                ]
            )

    def action_done(self):
        self._move("in", "done")

    def action_bill(self):
        self.ensure_one()
        bill = self.env["pm.bill"].create(
            dict(pet_id=self.pet_id.id, booking_id=self.id, service=self.service)
        )
        return dict(
            type="ir.actions.act_window",
            res_model="pm.bill",
            res_id=bill.id,
            views=[(False, "form")],
        )


class Care(models.Model):
    _name = "pm.care"
    _description = "Daily care"
    _rec_name = "pet_id"
    booking_id = fields.Many2one("pm.booking", required=True)
    pet_id = fields.Many2one(related="booking_id.pet_id")
    day = fields.Date(required=True)
    diet = fields.Text(related="booking_id.diet")
    medication = fields.Text(related="booking_id.medication")
    breakfast = fields.Boolean()
    dinner = fields.Boolean()
    walk = fields.Boolean()
    medicine = fields.Boolean()
    photo = fields.Image(max_width=1024, max_height=1024)
    _unique = models.Constraint(
        "UNIQUE(booking_id, day)", "Daily checklist already exists."
    )

    def write(self, vals):
        if {"booking_id", "day"} & vals.keys():
            raise ValidationError("Keep each care update on its original stay and day.")
        return super().write(vals)

    @api.constrains("booking_id", "day")
    def _check_stay(self):
        for task in self:
            stay = task.booking_id
            if (
                stay.service != "stay"
                or stay.state != "in"
                or not (
                    (stay.start_at + IST).date()
                    <= task.day
                    < (stay.end_at + IST).date()
                )
            ):
                raise ValidationError(
                    "Care tasks require a checked-in stay and a day within it."
                )


class Visit(models.Model):
    _name = "pm.visit"
    _description = "Health card entry"
    _order = "day desc"
    _rec_name = "pet_id"
    pet_id = fields.Many2one("pm.pet", required=True)
    day = fields.Date(default=lambda self: today(), required=True)
    allergies = fields.Text(related="pet_id.allergies")
    symptoms = fields.Text(required=True)
    diagnosis = fields.Text(required=True)
    weight = fields.Float(required=True)
    prescription = fields.Text()
    vaccine = fields.Char()
    interval_days = fields.Integer(default=365)
    due = fields.Date(compute="_due", store=True)
    alerted = fields.Boolean(copy=False)
    _positive = models.Constraint(
        "CHECK(weight > 0 AND interval_days > 0)", "Use positive weight and interval."
    )

    def write(self, vals):
        if {"day", "vaccine", "interval_days"} & vals.keys():
            vals["alerted"] = False
        return super().write(vals)

    def _latest_vaccines(self):
        if not self:
            return self
        latest = {}
        for visit in self.search(
            [
                ("pet_id", "in", self.pet_id.ids),
                ("vaccine", "!=", False),
                ("day", "<=", today()),
            ],
            order="day desc, id desc",
        ):
            latest.setdefault(
                (visit.pet_id.id, visit.vaccine.strip().casefold()), visit.id
            )
        return self & self.browse(list(latest.values()))

    @api.depends("day", "vaccine", "interval_days")
    def _due(self):
        for v in self:
            v.due = (
                v.day + timedelta(days=v.interval_days)
                if v.vaccine and v.day
                else False
            )


class RegisterFamily(models.TransientModel):
    _name = "pm.register.family"
    _description = "Register pet parent"

    name = fields.Char(required=True, string="Parent name")
    email = fields.Char(required=True)
    phone = fields.Char(required=True)

    def action_register(self):
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group("pashumitra.desk"):
            raise AccessError("Only the front desk can register families.")
        email = email_normalize(self.email)
        if not email or not self.name.strip() or not self.phone.strip():
            raise ValidationError("Enter a name, phone and valid email address.")
        contacts = self.env["res.partner"].with_context({}).sudo()
        if contacts.with_context(active_test=False).search_count(
            [("email_normalized", "=", email)]
        ):
            raise ValidationError(
                "This email already exists. Select the existing owner in Pets or ask an administrator."
            )
        parent = contacts.create(
            {"name": self.name.strip(), "email": email, "phone": self.phone.strip()}
        )
        return dict(
            type="ir.actions.act_window",
            name="Add pet",
            res_model="pm.pet",
            views=[(False, "form")],
            target="current",
            context={"default_owner_id": parent.id},
        )
