from odoo.tools import mute_logger
from datetime import datetime, timedelta
from odoo.tests.common import TransactionCase, new_test_user
from odoo.exceptions import ValidationError, AccessError
from ..clinic import today


class ClinicCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.desk = new_test_user(cls.env,login='pm.desk',groups='base.group_user,pashumitra.desk')
        cls.pets = cls.env['pm.pet'].with_user(cls.desk).create([
            dict(name=name,owner_id=cls.desk.partner_id.id, species='dog',breed='Indie',born=today(),
                 weight=4,temperament='anxious') for name in ('Bruno','Milo')])
        cls.book = cls.env['pm.booking'].with_user(cls.desk)
        cls.bill = cls.env['pm.bill'].with_user(cls.desk)
        cls.start = datetime.combine(today()+timedelta(days=1),datetime.min.time())+timedelta(hours=4)

    def reserve(self, service='vet', space='room1', staff='vet1', index=0, minutes=0):
        return self.book.create(dict(pet_id=self.pets[index].id, service=service, nights=3,
            start_at=self.start+timedelta(minutes=minutes),space_id=self.env.ref('pashumitra.'+space).id,
            staff_id=staff and self.env.ref('pashumitra.'+staff).id))

    @mute_logger("odoo.sql_db")
    def test_overlap(self):
        self.reserve()
        for staff,space in [('vet1','room2'),('vet2','room1')]:
            with self.assertRaises(ValidationError):
                self.reserve(space=space,staff=staff,index=1,minutes=10)
        self.reserve(minutes=20)

    def test_hours_and_seniority(self):
        with self.assertRaises(ValidationError):
            self.reserve(minutes=-40)
        with self.assertRaises(ValidationError):
            self.reserve('groom','bay1','groom2')
        self.reserve('groom','bay1','groom1')

    @mute_logger("odoo.sql_db")
    def test_boarding(self):
        with self.assertRaises(ValidationError):
            self.reserve('stay','cat1',False)
        b = self.reserve('stay','dog1',False)
        with self.assertRaises(ValidationError):
            self.reserve('stay','dog1',False,1)
        b.action_start()
        self.assertEqual(len(b.tasks),3)
        b.action_bill()
        bill = b.bills
        bill.action_half()
        bill.action_post()
        self.assertEqual(bill.balance,1350)
        bill.action_pay()
        self.assertEqual(bill.balance,0)
        with self.assertRaises(ValidationError):
            bill.action_pay()

    def test_stock(self):
        lot = self.env['pm.batch'].create(dict(name='Test',lot='L1',kind='medicine',quantity=3,price=100,expiry=today()))
        plan = self.bill.create(dict(pet_id=self.pets[0].id,service='annual'))
        plan.action_post()
        plan.action_pay()
        sale = self.bill.create(dict(pet_id=self.pets[0].id,service='shop',batch_id=lot.id,units=2,item_gst=10))
        sale.action_post()
        self.assertEqual((sale.total,lot.quantity),(198,1))
        with self.assertRaises(ValidationError):
            sale.action_post()
        with self.assertRaises(AccessError):
            lot.with_user(self.desk).write({'quantity':50})
        with self.assertRaises(ValidationError):
            self.bill.create(dict(pet_id=self.pets[1].id,service='shop',batch_id=lot.id,units=2)).action_post()
        self.assertEqual(lot.quantity,1)

    def test_reminder(self):
        b = self.reserve()
        self.env['pm.bill']._alerts()
        self.assertTrue(b.reminded)
        with self.assertRaises(AccessError):
            self.env['pm.visit'].with_user(self.desk).create(dict(pet_id=b.pet_id.id,weight=4,symptoms='test',diagnosis='test'))
