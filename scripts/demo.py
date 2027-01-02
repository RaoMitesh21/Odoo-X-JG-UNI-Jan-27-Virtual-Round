"""Optional fictional records. Run once via Odoo shell on a fresh demo database."""

from datetime import datetime, time, timedelta
from odoo.addons.pashumitra.clinic import today, IST

if env["pm.pet"].search_count([]):
    raise RuntimeError("Demo setup requires an empty clinic.")
family = env["res.partner"].create(
    dict(name="Asha Shah", email="asha@example.invalid", tz="Asia/Kolkata")
)
other = env["res.partner"].create(dict(name="Ravi Patel", email="ravi@example.invalid"))
start = datetime.combine(today(), time(10)) - IST
pets = env["pm.pet"].create(
    [
        dict(
            name=name,
            owner_id=(family if i < 2 else other).id,
            breed="Beagle" if i == 0 else "Indie",
            species="dog",
            temperament="anxious" if i == 0 else "calm",
            weight=10 + i,
            born=today() - timedelta(days=1460),
            allergies="Chicken" if i == 0 else False,
        )
        for i, name in enumerate(
            ["Bruno", "Milo", "Coco", "Chiku", "Daisy", "Max", "Rocky", "Zoya", "Tara"]
        )
    ]
)
for i, pet in enumerate(pets[2:], 1):
    env["pm.booking"].create(
        dict(
            pet_id=pet.id,
            service="stay",
            start_at=start,
            nights=3,
            space_id=env.ref(f"pashumitra.dog{i}").id,
        )
    )
env["pm.enquiry"].create(
    dict(
        pet_id=pets[0].id,
        service="stay",
        channel="call",
        notes="Three nights from 10:00 IST. Special diet.",
    )
)
env["pm.visit"].create(
    dict(
        pet_id=pets[0].id,
        weight=10,
        day=today() - timedelta(days=360),
        symptoms="Routine visit",
        diagnosis="Wellness review",
        vaccine="Annual booster",
        interval_days=365,
    )
)
batch = env["pm.batch"].create(
    dict(
        name="Demo flea treatment",
        lot="B-27",
        kind="medicine",
        quantity=4,
        minimum=3,
        price=350,
        expiry=today() + timedelta(days=90),
    )
)
env["pm.batch"].create(
    dict(
        name="Demo vaccine",
        lot="V-12",
        kind="medicine",
        quantity=15,
        minimum=2,
        price=400,
        expiry=today() + timedelta(days=7),
    )
)
env["pm.batch"].create(
    dict(
        name="Dog food",
        lot="F-21",
        kind="food",
        quantity=18,
        price=200,
        expiry=today() + timedelta(days=120),
    )
)
bill = env["pm.bill"].create(
    dict(pet_id=pets[1].id, service="groom", batch_id=batch.id)
)
bill.action_post()
bill.action_pay()
env.cr.commit()
