"""Run in Odoo shell after creating the three local demo logins."""
from odoo.tools.binary import BinaryBytes
from odoo.tools import file_open

for role in ("desk", "parent", "manager"):
    user = env["res.users"].search([("login", "=", "demo." + role)])
    user.ensure_one()
    with file_open(f"pashumitra/static/avatars/{role}.png", "rb") as image:
        user.partner_id.image_1920 = BinaryBytes(image.read())
    print(user.login, user.name, bool(user.avatar_128))
env.cr.commit()
