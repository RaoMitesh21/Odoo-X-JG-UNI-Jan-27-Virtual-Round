from datetime import timedelta
from lxml import html
from odoo.tests.common import HttpCase, new_test_user, tagged
from ..clinic import today


@tagged("post_install", "-at_install")
class PortalCase(HttpCase):
    def test_family(self):
        owner = new_test_user(self.env, login="pmfamily", groups="base.group_portal")
        pet, other = self.env["pm.pet"].create(
            [
                dict(
                    name=name,
                    owner_id=partner.id,
                    species="dog",
                    breed="Indie",
                    born=today(),
                    weight=5,
                    temperament="calm",
                )
                for name, partner in [
                    ("Bruno", owner.partner_id),
                    ("SecretPet", self.env.user.partner_id),
                ]
            ]
        )
        self.env["pm.visit"].create(
            dict(pet_id=pet.id, weight=4, diagnosis="Healthy", symptoms="Check")
        )
        self.authenticate(owner.login, owner.login)
        day = str(today() + timedelta(days=1))
        page = self.url_open("/my/pets?day=" + day)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Healthy", page.text)
        health = self.url_open(f"/my/pets/{pet.id}/health")
        self.assertEqual(health.status_code, 200)
        self.assertIn("Healthy", health.text)
        self.assertIn("@media print", health.text)
        self.assertIn("no-store", health.headers.get("Cache-Control", ""))
        self.assertEqual(self.url_open(f"/my/pets/{other.id}/health").status_code, 403)
        for response in (self.url_open("/my"), page):
            self._check_header(response)
        self.assertIn("/pashumitra/static/description/logo.svg", page.text)
        self.assertIn("/pashumitra/static/description/icon.png", page.text)
        self.assertNotIn("SecretPet", page.text)
        self.assertEqual(
            self.url_open("/my/pets?pet=" + str(other.id)).status_code, 403
        )
        self.assertEqual(self.url_open("/clinic/reminders").status_code, 403)
        self.assertEqual(self.url_open("/clinic/kennels").status_code, 403)
        self.assertEqual(self.url_open("/clinic/overview").status_code, 403)
        data = dict(
            pet=str(pet.id),
            service="vet",
            slot="09:00",
            day=day,
            csrf_token=html.fromstring(page.content).xpath(
                '//input[@name="csrf_token"]/@value'
            )[0],
        )
        page = self.url_open("/my/pets", data=data)
        self.assertIn("Reschedule", page.text)
        self.assertEqual(len(pet.bookings), 1)
        data.update(move=str(pet.bookings.id), slot="10:00")
        page = self.url_open("/my/pets", data=data)
        self.assertIn("10:00 IST", page.text)
        self.assertEqual(len(pet.bookings), 1)
        pet.bookings.action_bill()
        draft = pet.bookings.bills
        pet.bookings.action_cancel()
        self.assertEqual(self.url_open(f"/clinic/bill/{draft.id}").status_code, 403)
        self.assertNotIn(f"/clinic/bill/{draft.id}", self.url_open("/my/pets").text)
        bill = self.env["pm.bill"].create(dict(pet_id=pet.id, service="groom"))
        bill.action_post()
        self.assertIn("PM-", self.url_open("/my/pets").text)
        statement = self.url_open(f"/clinic/bill/{bill.id}")
        self.assertEqual(statement.status_code, 200)
        self.assertIn("Print / Save PDF", statement.text)
        self.assertIn("₹1,500.00", statement.text)
        self.assertIn(bill.day.strftime("%d %b %Y"), statement.text)
        self.assertIn("@media print", statement.text)
        foreign = self.env["pm.bill"].create(dict(pet_id=other.id, service="groom"))
        foreign.action_post()
        self.assertEqual(self.url_open(f"/clinic/bill/{foreign.id}").status_code, 403)
        manager = new_test_user(
            self.env, login="pmmanager", groups="base.group_user,pashumitra.manager"
        )
        self.authenticate(manager.login, manager.login)
        self.assertIn("Front desk reminders", self.url_open("/clinic/reminders").text)
        self.assertIn(
            "14:00 IST check-in", self.url_open("/clinic/kennels?arrival=14:00").text
        )
        self.assertEqual(
            self.url_open("/clinic/kennels?arrival=25:30").status_code, 400
        )
        self.assertIn("Dog kennels", self.url_open("/clinic/kennels").text)
        self.assertEqual(self.url_open("/clinic/kennels?nights=0").status_code, 400)
        report = self.url_open("/clinic/overview?period=month")
        self.assertEqual(report.status_code, 200)
        self.assertIn("Full grooming", report.text)
        self.assertIn("pm-chart", report.text)
        self.assertIn("in sales before GST", report.text)
        self._check_header(report)
        self.assertIn("/pashumitra/static/description/logo.svg", report.text)
        self.assertIn("/pashumitra/static/description/icon.png", report.text)

    def _check_header(self, response):
        doc = html.fromstring(response.content)
        self.assertEqual(
            len(doc.xpath("//header//img[contains(@class,'pm-profile')]")), 1
        )
        self.assertEqual(
            doc.xpath("//header//picture/img/@src"),
            ["/pashumitra/static/description/icon.png"],
        )
        self.assertEqual(
            len(doc.xpath("//picture[source[contains(@srcset,'pashumitra')]]")), 1
        )
