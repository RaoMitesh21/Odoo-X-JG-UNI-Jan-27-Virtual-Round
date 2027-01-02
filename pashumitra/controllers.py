from collections import Counter
from datetime import datetime, timedelta, time, date
from odoo import http
from odoo.http import request
from odoo.exceptions import ValidationError
from werkzeug.exceptions import Forbidden
from .clinic import IST, today, SERVICES, PACKS


def slots(pet, service, day, moving):
    """Choose one available staff/space pair for each start time in IST."""
    start = datetime.combine(day, time(9)) - IST
    duration = 20 if service == "vet" else 60
    resources = (
        request.env["pm.resource"]
        .sudo()
        .search([("unavailable", "=", False)], order="id")
    )
    resources = resources.filtered(
        lambda r: not r._closed(start, start + timedelta(hours=11))
    )
    staff = resources.filtered(
        lambda r: r.kind == service
        and (service == "vet" or pet.temperament == "calm" or r.senior)
    )
    rooms = resources.filtered(
        lambda r: r.kind == ("room" if service == "vet" else "bay")
    )
    bookings = (
        request.env["pm.booking"]
        .sudo()
        .search(
            [
                ("state", "!=", "cancelled"),
                ("start_at", "<", start + timedelta(hours=11)),
                ("end_at", ">", start),
                ("id", "!=", moving.id or 0),
            ]
        )
    )
    result = {}
    for minute in range(0, 661 - duration, duration):
        at = start + timedelta(minutes=minute)
        if at <= datetime.utcnow():
            continue
        busy = bookings.filtered(
            lambda b: b.start_at < at + timedelta(minutes=duration) and b.end_at > at
        )
        people, spaces = staff - busy.staff_id, rooms - busy.space_id
        if people and spaces and pet not in busy.pet_id:
            result[(at + IST).strftime("%H:%M")] = dict(
                start_at=at, staff_id=people[0].id, space_id=spaces[0].id
            )
    return result


class Clinic(http.Controller):
    @http.route("/my/pets", auth="user", type="http", methods=["GET", "POST"])
    def pets(self, pet="", service="vet", day="", move="", slot="", **kw):
        # Portal users have no model ACL. Scope every record to the signed-in partner.
        env = request.env
        pets = env["pm.pet"].sudo().search([("owner_id", "=", env.user.partner_id.id)])
        selected = pets.filtered(lambda p: str(p.id) == pet) if pet else pets[:1]
        if pet and not selected:
            raise Forbidden()
        moving = (
            selected.bookings.filtered(lambda b: str(b.id) == move)
            if selected
            else env["pm.booking"].sudo()
        )
        if move:
            if (
                not moving
                or moving.state != "booked"
                or moving.bills
                or moving.start_at <= datetime.utcnow()
            ):
                raise Forbidden()
            service = moving.service
        if service not in ("vet", "groom"):
            raise Forbidden()
        try:
            chosen = date.fromisoformat(day) if day else today()
        except ValueError:
            chosen = today()
        chosen = min(max(today(), chosen), today() + timedelta(days=180))
        free = slots(selected, service, chosen, moving) if selected else {}
        error = ""
        if request.httprequest.method == "POST":
            if slot not in free or not pet or day != str(chosen):
                error = "That slot is unavailable. Choose a new time."
            else:
                try:
                    with env.cr.savepoint():
                        if moving:
                            moving.write(free[slot])
                        else:
                            env["pm.booking"].sudo().create(
                                dict(free[slot], pet_id=selected.id, service=service)
                            )
                    return request.redirect(
                        f"/my/pets?pet={selected.id}&day={chosen}&service={service}"
                    )
                except ValidationError:
                    error = "Booking unavailable. Refresh and select another time."
        latest = selected.visits._latest_vaccines()
        return request.render(
            "pashumitra.family",
            dict(
                pets=pets,
                p=selected,
                latest=latest,
                due_soon=latest.filtered(
                    lambda v: v.due and v.due <= today() + timedelta(days=7)
                ),
                next_day=selected.bookings.filtered(
                    lambda b: b.state == "booked"
                    and (b.start_at + IST).date() == today() + timedelta(days=1)
                ),
                service=service,
                day=str(chosen),
                free=free,
                move=move,
                error=error,
                ist=IST,
                now=datetime.utcnow(),
                clinic_day=today(),
                last_day=today() + timedelta(days=180),
                labels=dict(SERVICES + PACKS + [("shop", "Pharmacy / food")]),
            ),
        )

    @http.route(
        "/my/pets/<int:pet_id>/health", auth="user", type="http", methods=["GET"]
    )
    def health_card(self, pet_id, **kw):
        pet = (
            request.env["pm.pet"]
            .sudo()
            .search(
                [
                    ("id", "=", pet_id),
                    ("owner_id", "=", request.env.user.partner_id.id),
                ],
                limit=1,
            )
        )
        if not pet:
            raise Forbidden()
        response = request.render(
            "pashumitra.health_print",
            {
                "p": pet,
                "latest": pet.visits._latest_vaccines(),
                "day": today(),
            },
        )
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @http.route("/clinic/reminders", auth="user", type="http", methods=["GET"])
    def reminders(self, **kw):
        env = request.env
        if not env.user.has_group("pashumitra.desk"):
            raise Forbidden()
        day = today()
        tomorrow = datetime.combine(day + timedelta(days=1), time.min) - IST
        appointments = env["pm.booking"].search(
            [
                ("state", "=", "booked"),
                ("start_at", ">=", tomorrow),
                ("start_at", "<", tomorrow + timedelta(days=1)),
            ],
            order="start_at, id",
        )
        vaccines = (
            env["pm.visit"]
            .search(
                [
                    ("due", "!=", False),
                    ("due", "<=", day + timedelta(days=7)),
                ],
                order="due, id",
            )
            ._latest_vaccines()
        )
        return request.render(
            "pashumitra.followups",
            dict(
                appointments=appointments,
                vaccines=vaccines,
                day=day,
                labels=dict(SERVICES),
                ist=IST,
            ),
        )

    @http.route("/clinic/kennels", auth="user", type="http", methods=["GET"])
    def kennels(self, day="", nights="1", arrival="10:00", **kw):
        env = request.env
        if not any(
            env.user.has_group("pashumitra." + role)
            for role in ("desk", "care", "manager")
        ):
            raise Forbidden()
        try:
            chosen = date.fromisoformat(day) if day else today()
            count = int(nights)
            if not 1 <= count <= 365 or not 2000 <= chosen.year <= 2100:
                raise ValueError
            checkin = datetime.strptime(arrival, "%H:%M").time()
            start = datetime.combine(chosen, checkin) - IST
            end = start + timedelta(days=count)
        except (ValueError, OverflowError):
            return request.make_response(
                "Choose a valid date, time and 1–365 nights.", status=400
            )
        spaces = env["pm.resource"].search(
            [("kind", "in", ["dog", "cat"])], order="name"
        )
        busy = (
            env["pm.booking"]
            .search(
                [
                    ("space_id", "in", spaces.ids),
                    ("state", "!=", "cancelled"),
                    ("start_at", "<", end),
                    ("end_at", ">", start),
                ]
            )
            .space_id
        )
        groups = []
        for species in ("dog", "cat"):
            cards = [
                (
                    r.name,
                    (
                        "Closed"
                        if r._closed(start, end)
                        else "Reserved" if r in busy else "Free"
                    ),
                )
                for r in spaces
                if r.kind == species
            ]
            groups.append(
                (species.title(), cards, sum(status == "Free" for _, status in cards))
            )
        return request.render(
            "pashumitra.kennels",
            dict(
                day=str(chosen),
                nights=count,
                arrival=checkin.strftime("%H:%M"),
                checkout=chosen + timedelta(days=count),
                boards=groups,
            ),
        )

    @http.route("/clinic/overview", auth="user", type="http", methods=["GET"])
    def overview(self, period="today", **kw):
        env = request.env
        if not env.user.has_group("pashumitra.manager"):
            raise Forbidden()
        end = today()
        start = {
            "week": end - timedelta(days=end.weekday()),
            "month": end.replace(day=1),
        }.get(period, end)
        lo, hi = (
            datetime.combine(start, time.min) - IST,
            datetime.combine(end + timedelta(days=1), time.min) - IST,
        )
        bills = env["pm.bill"].search(
            [
                ("state", "in", ["posted", "paid"]),
                ("day", ">=", start),
                ("day", "<=", end),
            ]
        )
        income, products = Counter(), Counter()
        for b in bills:
            if b.fee:
                income[dict(SERVICES + PACKS)[b.service]] += b.fee
            for line in b.lines:
                medicine = line.batch_id.kind == "medicine"
                income["Pharmacy" if medicine else "Food"] += line.net
                if medicine:
                    products[line.batch_id.name] += line.units
            if b.batch_id:
                income[
                    "Pharmacy" if b.batch_id.kind == "medicine" else "Food"
                ] += b.goods - sum(b.lines.mapped("net"))
                if b.batch_id.kind == "medicine":
                    products[b.batch_id.name] += b.units
        enquiries = env["pm.enquiry"].search(
            [("create_date", ">=", lo), ("create_date", "<", hi)]
        )
        paid = enquiries.filtered(
            lambda e: any(
                b.state == "paid" and b.total or b.state == "posted" and b.advance
                for b in e.bookings.bills
            )
        )
        stays = env["pm.booking"].search(
            [
                ("service", "=", "stay"),
                ("state", "!=", "cancelled"),
                ("start_at", "<", hi),
                ("end_at", ">", lo),
            ]
        )
        nights = sum(
            max(
                0,
                (
                    min(end + timedelta(days=1), (s.end_at + IST).date())
                    - max(start, (s.start_at + IST).date())
                ).days,
            )
            for s in stays
        )
        capacity = env["pm.resource"].search_count([("kind", "in", ["cat", "dog"])]) * (
            (end - start).days + 1
        )
        dues = env["pm.bill"].search([("state", "=", "posted")])
        batches = (
            env["pm.batch"]
            .search([])
            .filtered(
                lambda b: b.quantity <= b.minimum
                or b.expiry <= end + timedelta(days=14)
            )
        )
        return request.render(
            "pashumitra.summary",
            dict(
                period=period,
                due_soon=env["pm.visit"]
                .search(
                    [("due", "!=", False), ("due", "<=", end + timedelta(days=7))],
                    order="due",
                )
                ._latest_vaccines(),
                income=income.most_common(),
                products=products.most_common(),
                total=sum(income.values()),
                dues=dues,
                owing=sum(dues.mapped("balance")),
                batches=batches,
                start=start,
                end=end,
                occupancy=round(100 * nights / max(1, capacity)),
                converted=len(paid),
                leads=len(enquiries),
            ),
        )

    @http.route("/clinic/bill/<int:bill_id>", auth="user", type="http", methods=["GET"])
    def statement(self, bill_id, **kw):
        env = request.env
        domain = [("id", "=", bill_id), ("state", "in", ["posted", "paid"])]
        if not env.user.has_group("pashumitra.desk"):
            domain.append(("pet_id.owner_id", "=", env.user.partner_id.id))
        bill = env["pm.bill"].sudo().search(domain, limit=1)
        if not bill:
            raise Forbidden()
        return request.render("pashumitra.statement", {"b": bill})
