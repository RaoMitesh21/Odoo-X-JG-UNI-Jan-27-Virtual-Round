"""Odoo shell: attach supplied photos to matching demo dogs without replacing uploads."""
from pathlib import Path
from odoo.tools import file_path
from odoo.tools.binary import BinaryBytes

for photo in sorted(Path(file_path("pashumitra/demo/dogs/01-Bruno-Beagle.jpg")).parent.glob("*.jpg")):
    _, name, breed = photo.stem.split("-", 2)
    dogs = env["pm.pet"].search([
        ("species", "=", "dog"), ("name", "=", name),
        ("breed", "=", breed.replace("-", " ")),
        ("owner_id.email", "in", ["asha@example.invalid", "ravi@example.invalid"]),
    ])
    if len(dogs) == 1 and not dogs.photo:
        dogs.photo = BinaryBytes(photo.read_bytes())
        print("Added", name)
env.cr.commit()
