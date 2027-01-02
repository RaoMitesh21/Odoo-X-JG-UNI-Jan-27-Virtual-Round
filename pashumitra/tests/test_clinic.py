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
            self.book.create({
                "pet_id": guest.id, "service": "stay", "start_at": self.start,
                "nights": 3, "space_id": self.env.ref(f"pashumitra.dog{number}").id,
            })
        lead = self.env["pm.enquiry"].with_user(self.desk).create({
            "pet_id": self.pets[0].id, "channel": "call", "service": "stay",
        })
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
        care = new_test_user(self.env, login="shift", groups="base.group_user,pashumitra.care")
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
