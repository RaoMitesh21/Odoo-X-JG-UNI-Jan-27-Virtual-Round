from odoo.tools import mute_logger
from datetime import datetime, timedelta
from odoo.tests.common import TransactionCase, new_test_user
from odoo.exceptions import ValidationError, AccessError
from ..clinic import today


class ClinicCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.desk = new_test_user(
            cls.env, login="pm.desk", groups="base.group_user,pashumitra.desk"
        )
        cls.pets = (
            cls.env["pm.pet"]
            .with_user(cls.desk)
            .create(
                [
                    dict(
                        name=name,
                        owner_id=cls.desk.partner_id.id,
                        species="dog",
                        breed="Indie",
                        born=today(),
                        weight=4,
                        temperament="anxious",
                    )
                    for name in ("Bruno", "Milo")
                ]
            )
        )
        cls.book = cls.env["pm.booking"].with_user(cls.desk)
        cls.bill = cls.env["pm.bill"].with_user(cls.desk)
        cls.start = datetime.combine(
            today() + timedelta(days=1), datetime.min.time()
        ) + timedelta(hours=4)

    def reserve(self, service="vet", space="room1", staff="vet1", index=0, minutes=0):
        return self.book.create(
            dict(
                pet_id=self.pets[index].id,
                service=service,
                nights=3,
                start_at=self.start + timedelta(minutes=minutes),
                space_id=self.env.ref("pashumitra." + space).id,
                staff_id=staff and self.env.ref("pashumitra." + staff).id,
            )
        )

    @mute_logger("odoo.sql_db")
    def test_overlap(self):
        self.reserve()
        for staff, space in [("vet1", "room2"), ("vet2", "room1")]:
            with self.assertRaises(ValidationError):
                self.reserve(space=space, staff=staff, index=1, minutes=10)
        self.reserve(minutes=20)

    def test_hours_and_seniority(self):
        with self.assertRaises(ValidationError):
            self.reserve(minutes=-40)
        with self.assertRaises(ValidationError):
            self.reserve("groom", "bay1", "groom2")
        self.reserve("groom", "bay1", "groom1")

    @mute_logger("odoo.sql_db")
    def test_boarding(self):
        with self.assertRaises(ValidationError):
            self.reserve("stay", "cat1", False)
        b = self.reserve("stay", "dog1", False)
        with self.assertRaises(ValidationError):
            self.reserve("stay", "dog1", False, 1)
        b.action_start()
        self.assertEqual(len(b.tasks), 3)
        b.action_bill()
        bill = b.bills
        bill.action_half()
        bill.action_post()
        self.assertEqual(bill.balance, 1350)
        bill.action_pay()
        self.assertEqual(bill.balance, 0)
        with self.assertRaises(ValidationError):
            bill.action_pay()

    def test_stock(self):
        lot = self.env["pm.batch"].create(
            dict(
                name="Test",
                lot="L1",
                kind="medicine",
                quantity=3,
                price=100,
                expiry=today(),
            )
        )
        plan = self.bill.create(dict(pet_id=self.pets[0].id, service="annual"))
        plan.action_post()
        plan.action_pay()
        sale = self.bill.create(
            dict(
                pet_id=self.pets[0].id,
                service="shop",
                batch_id=lot.id,
                units=2,
                item_gst=10,
            )
        )
        sale.action_post()
        self.assertEqual((sale.total, lot.quantity), (198, 1))
        with self.assertRaises(ValidationError):
            sale.action_post()
        with self.assertRaises(AccessError):
            lot.with_user(self.desk).write({"quantity": 50})
        with self.assertRaises(ValidationError):
            self.bill.create(
                dict(pet_id=self.pets[1].id, service="shop", batch_id=lot.id, units=2)
            ).action_post()
        self.assertEqual(lot.quantity, 1)

    def test_reminder(self):
        b = self.reserve()
        self.env["pm.bill"]._alerts()
        self.assertTrue(b.reminded)
        with self.assertRaises(AccessError):
            self.env["pm.visit"].with_user(self.desk).create(
                dict(pet_id=b.pet_id.id, weight=4, symptoms="test", diagnosis="test")
            )

    def test_last_kennel(self):
        self.reserve("stay", "dog1", False)
        draft = self.book.new(
            dict(pet_id=self.pets[1].id, service="stay", start_at=self.start, nights=1)
        )
        self.assertEqual(len(draft.available_spaces), 7)
        self.assertTrue(all(r.kind == "dog" for r in draft.available_spaces))

    def test_package(self):
        plan = self.bill.create(dict(pet_id=self.pets[0].id, service="puppy"))
        plan.action_post()
        plan.action_pay()
        for i in range(2):
            bill = self.bill.create(
                dict(
                    pet_id=self.pets[0].id,
                    service="vet",
                    coverage="check",
                    consultation=400,
                )
            )
            bill.action_post()
            self.assertEqual(bill.total, 0)
        with self.assertRaises(ValidationError):
            self.bill.create(
                dict(
                    pet_id=self.pets[0].id,
                    service="vet",
                    coverage="check",
                    consultation=400,
                )
            ).action_post()

    def test_enquiry_form(self):
        from odoo.tests import Form

        lead = (
            self.env["pm.enquiry"]
            .with_user(self.desk)
            .create(dict(pet_id=self.pets[0].id, channel="call", service="stay"))
        )
        with Form(self.book.with_context(**lead.action_book()["context"])) as form:
            form.start_at = self.start
            form.nights = 3
            form.space_id = self.env.ref("pashumitra.dog2")
        self.assertEqual(lead.bookings.pet_id, self.pets[0])
        lead.bookings.action_cancel()
        self.assertEqual(lead.bookings.state, "cancelled")
        self.reserve("stay", "dog2", False)

    def test_checklist_and_vaccine(self):
        vet = new_test_user(
            self.env, login="pmvet", groups="base.group_user,pashumitra.vet"
        )
        care = new_test_user(
            self.env, login="pmcare", groups="base.group_user,pashumitra.care"
        )
        b = self.reserve("stay", "dog1", False)
        b.action_start()
        b.tasks[0].with_user(care).write({"breakfast": True})
        with self.assertRaises(AccessError):
            b.with_user(care).action_done()
        v = (
            self.env["pm.visit"]
            .with_user(vet)
            .create(
                dict(
                    pet_id=b.pet_id.id,
                    weight=5,
                    symptoms="Check",
                    diagnosis="Healthy",
                    vaccine="Demo",
                    interval_days=5,
                )
            )
        )
        self.assertEqual(v.due, today() + timedelta(days=5))
        self.env["pm.bill"]._alerts()
        self.assertTrue(v.alerted)
        b.action_done()
        self.assertEqual(b.state, "done")

    @mute_logger("odoo.sql_db")
    def test_last_kennel_to_checkout(self):
        """Rehearse the solo demo with separate front desk and caretaker users."""
        from odoo.tests import Form

        for number in range(1, 8):
            guest = self.pets[0].copy({"name": f"Guest {number}"})
            self.book.create(
                {
                    "pet_id": guest.id,
                    "service": "stay",
                    "start_at": self.start,
                    "nights": 3,
                    "space_id": self.env.ref(f"pashumitra.dog{number}").id,
                }
            )
        lead = (
            self.env["pm.enquiry"]
            .with_user(self.desk)
            .create(
                {
                    "pet_id": self.pets[0].id,
                    "channel": "call",
                    "service": "stay",
                }
            )
        )
        kennel = self.env.ref("pashumitra.dog8")
        with Form(self.book.with_context(**lead.action_book()["context"])) as form:
            form.start_at = self.start
            form.nights = 3
            form.space_id = kennel
            form.diet = "No chicken"
        stay = lead.bookings
        stay.action_bill()
        bill = stay.bills
        bill.action_half()
        bill.action_post()
        self.assertEqual((bill.total, bill.advance, bill.balance), (2700, 1350, 1350))
        stay.action_start()
        self.assertEqual(len(stay.tasks), 3)
        care = new_test_user(
            self.env, login="shift", groups="base.group_user,pashumitra.care"
        )
        task = stay.tasks[0].with_user(care)
        self.assertEqual(task.diet, "No chicken")
        task.write({"breakfast": True})
        with self.assertRaises(ValidationError):
            self.reserve("stay", "dog8", False, 1)
        self.assertEqual(stay.state, "in")
        self.assertEqual(bill.balance, 1350)
        later = self.reserve("stay", "dog8", False, 1, minutes=3 * 1440)
        self.assertEqual(later.start_at, stay.end_at)
        stay.action_done()
        bill.action_pay()
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertTrue(task.breakfast)
        self.assertEqual((stay.state, bill.state, bill.balance), ("done", "paid", 0))

    def test_mixed_bill(self):
        def batch(kind):
            return self.env["pm.batch"].create(
                dict(
                    name=kind,
                    lot="Test",
                    kind=kind,
                    quantity=3,
                    price=100,
                    expiry=today(),
                )
            )

        drug, food = batch("medicine"), batch("food")
        plan = self.bill.create(dict(pet_id=self.pets[0].id, service="annual"))
        plan.action_post()
        plan.action_pay()
        sale = self.bill.create(
            dict(
                pet_id=self.pets[0].id,
                service="shop",
                lines=[
                    (0, 0, dict(batch_id=drug.id, units=2, rate=10)),
                    (0, 0, dict(batch_id=food.id, units=4, rate=5)),
                ],
            )
        )
        with self.assertRaisesRegex(ValidationError, "4 requested, 3 available"):
            sale.action_post()
        self.assertEqual((drug.quantity, food.quantity), (3, 3))
        sale.lines[1].units = 1
        sale.action_post()
        self.assertEqual((drug.quantity, food.quantity), (1, 2))
        self.assertEqual((sale.total, sale.discount, sale.tax), (303, 20, 23))
        drug.price = 500
        self.assertEqual(sale.lines[0].net, 180)
        with self.assertRaises(ValidationError):
            sale.lines[0].unlink()
        with self.assertRaises(ValidationError):
            sale.lines[1].write({"units": 3})

    def test_alert_recipients(self):
        b = self.reserve()
        parent = self.env["res.partner"].create(
            {"name": "Test parent", "email": "parent@example.invalid"}
        )
        self.pets[1].owner_id = parent
        visit = self.env["pm.visit"].create(
            dict(
                pet_id=self.pets[1].id,
                weight=5,
                symptoms="Check",
                diagnosis="OK",
                vaccine="DemoShot",
                interval_days=4,
            )
        )
        self.env["pm.bill"]._alerts()
        domain = [
            ("subject", "=", "PashuMitra reminder"),
            ("body_html", "ilike", "DemoShot"),
        ]
        recipients = self.env["mail.mail"].search(domain).mapped("email_to")
        self.assertIn(parent.email, recipients)
        self.assertIn(self.desk.email, recipients)
        self.env["pm.bill"]._alerts()
        self.assertEqual(self.env["mail.mail"].search_count(domain), len(recipients))
        self.assertTrue(visit.alerted and b.reminded)

    def test_product_form_and_stock_warning(self):
        from odoo.tests import Form

        manager = new_test_user(
            self.env,
            login="stockmanager",
            groups="base.group_user,pashumitra.manager",
            email="manager@example.invalid",
        )
        batch = self.env["pm.batch"].create(
            dict(
                name="Kibble",
                kind="food",
                lot="F20",
                quantity=6,
                minimum=5,
                expiry=today() + timedelta(days=90),
                price=200,
            )
        )
        with Form(self.bill) as form:
            form.pet_id = self.pets[0]
            form.service = "shop"
            with form.lines.new() as line:
                line.batch_id = batch
                line.units = 2
                line.rate = 5
        bill = form.record
        bill.action_post()
        self.assertEqual(bill.total, 420)
        self.bill.sudo()._alerts()
        self.assertTrue(batch.alerted)
        self.assertTrue(
            self.env["mail.mail"].search_count(
                [("body_html", "ilike", "Kibble"), ("email_to", "=", manager.email)]
            )
        )
        batch.expiry = today() + timedelta(days=10)
        self.bill.sudo()._alerts()
        self.assertTrue(batch.expiry_alerted)
        self.assertEqual(
            self.env["mail.mail"].search_count(
                [("body_html", "ilike", "Kibble"), ("email_to", "=", manager.email)]
            ),
            2,
        )

    def test_expired_batch_rejected(self):
        lot = self.env["pm.batch"].create(
            dict(
                name="Expired sample",
                lot="EX-1",
                kind="medicine",
                expiry=today() - timedelta(days=1),
                price=100,
                quantity=4,
            )
        )
        sale = self.bill.create(
            dict(
                pet_id=self.pets[0].id,
                service="shop",
                lines=[(0, 0, dict(batch_id=lot.id, units=1))],
            )
        )
        with self.assertRaisesRegex(ValidationError, "expired on"):
            sale.action_post()
        self.assertEqual((sale.state, lot.quantity), ("draft", 4))

    def test_dated_resource_closure(self):
        day = self.start.date()
        self.env.ref("pashumitra.vet1").write(dict(leave_from=day, leave_until=day))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.reserve()
        self.reserve(minutes=1440)
        middle = day + timedelta(days=1)
        self.env.ref("pashumitra.dog1").write(
            dict(leave_from=middle, leave_until=middle)
        )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.reserve("stay", "dog1", False, 1)

    def test_renewed_vaccine(self):
        vals = dict(
            pet_id=self.pets[0].id, symptoms="Routine", diagnosis="OK", weight=4
        )
        old = self.env["pm.visit"].create(
            dict(vals, vaccine="Booster", day=today() - timedelta(days=365))
        )
        new = self.env["pm.visit"].create(dict(vals, vaccine="booster"))
        self.assertFalse(old._latest_vaccines())
        self.assertEqual((old | new)._latest_vaccines(), new)

    def test_parent_registration(self):
        from unittest.mock import patch

        registration = (
            self.env["pm.register.family"]
            .with_user(self.desk)
            .create(
                dict(name="New parent", phone="1234567890", email="family@example.com")
            )
        )
        parent_id = registration.action_register()["context"]["default_owner_id"]
        with self.assertRaises(ValidationError):
            registration.action_register()
        pet = self.pets[0]
        pet.owner_id = parent_id
        with self.assertRaises(AccessError):
            pet.with_user(
                new_test_user(
                    self.env, login="clinicvet", groups="base.group_user,pashumitra.vet"
                )
            ).action_invite_parent()
        with patch.object(type(self.env["portal.wizard.user"]), "_send_email") as send:
            pet.action_invite_parent()
            send.assert_called_once()
            with self.assertRaises(ValidationError):
                pet.action_invite_parent()
        account = self.env["res.users"].search([("partner_id", "=", parent_id)])
        self.assertTrue(account.has_group("base.group_portal"))
        self.assertFalse(account.has_group("base.group_user"))
        self.assertFalse(
            self.env["res.users"].with_user(self.desk).has_access("create")
        )

    def test_archived_space_is_not_bookable(self):
        space = self.env["pm.resource"].create(
            dict(name="Archive test kennel", kind="dog")
        )
        values = dict(
            pet_id=self.pets[0].id,
            service="stay",
            space_id=space.id,
            start_at=self.start,
            nights=1,
        )
        space.action_archive()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.book.create(values)
        space.action_unarchive()
        self.book.create(values)
        with self.assertRaises(ValidationError):
            space.action_archive()

    def test_closure_protects_existing_reservation(self):
        booking = self.reserve()
        day = self.start.date()
        for resource in (booking.staff_id, booking.space_id):
            with self.assertRaisesRegex(
                ValidationError, "Bruno"
            ), self.env.cr.savepoint():
                resource.sudo().write(dict(leave_from=day, leave_until=day))
            self.assertFalse(resource.leave_from)
        booking.action_cancel()
        booking.staff_id.sudo().write(dict(leave_from=day, leave_until=day))

    def test_cancel_with_draft(self):
        booking = self.reserve("stay", "dog1", False)
        booking.action_bill()
        bill = booking.bills
        booking.action_cancel()
        self.assertEqual(
            (booking.state, bill.state, bill.balance), ("cancelled", "void", 0)
        )
        with self.assertRaises(ValidationError):
            bill.action_post()
        with self.assertRaises(ValidationError):
            bill.write({"balance_method": "cash"})
        self.reserve("stay", "dog1", False)

    def test_protect_advance_and_issued_bill(self):
        booking = self.reserve("stay", "dog1", False)
        booking.action_bill()
        bill = booking.bills
        bill.action_half()
        with self.assertRaises(ValidationError):
            booking.action_cancel()
        bill.action_post()
        with self.assertRaises(ValidationError):
            booking.action_cancel()
        self.assertEqual(
            (booking.state, bill.state, bill.balance), ("booked", "posted", 1350)
        )

    def test_reassign_without_changing_issued_bill(self):
        booking = self.reserve()
        booking.action_bill()
        booking.bills.consultation = 500
        booking.bills.action_post()
        original = booking.staff_id
        booking.staff_id = self.env.ref("pashumitra.vet2")
        original.sudo().unavailable = True
        self.assertEqual(booking.bills.total, 500)
        with self.assertRaises(ValidationError):
            booking.start_at = self.start + timedelta(hours=1)

    def test_care_stays_with_original_pet(self):
        booking = self.reserve("stay", "dog1", False)
        booking.action_start()
        with self.assertRaises(ValidationError):
            booking.tasks[0].sudo().day = today()
        with self.assertRaises(ValidationError):
            booking.tasks[0].sudo().booking_id = self.reserve("stay", "dog2", False, 1)
