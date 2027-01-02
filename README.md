<img src="pashumitra/static/description/logo.svg" width="340" alt="PashuMitra"/>

# Odoo-X-JG-UNI-Jan-27-Virtual-Round
Repository for the Odoo × JG University Hackathon 2027 – Virtual Round (2 January 2027), featuring an 8-hour coding challenge focused on problem-solving, innovation, and application development using the Odoo Framework.

## PashuMitra | Pet Care & Veterinary Clinic Management System

One family can follow several pets from the first enquiry to a health card, a reserved kennel and a settled bill. A second reservation cannot take an occupied room, practitioner, pet or kennel.

### V6 reviewer shortcuts

- **Overview** → choose a reporting period and expand a sales or pharmacy row. Each bar shows the fraction of sales before GST or units sold for its own category.
- **My pets** → select a pet → **Print health card**. The parent can print the selected pet’s history or save a PDF through the browser. Only the latest dose of each vaccine shows its next due date.
- **Kennels** → select check-in date, arrival time in IST and nights. Use the same time in **Bookings**. The calendar opens in week view.
- **Pets** → switch to cards for age, intake weight, temperament and allergies.

### Three-minute walkthrough

Start with a fresh demo database and a staff account with Manager privileges, or switch between Front desk, Caretaker and Manager. The demo scripts create fictional records, not user accounts. For a database used previously, check **Kennels** for current availability before booking.

1. Open **Enquiries** as Front desk. Choose Bruno, press **Book visit** and set the start to 10:00 Asia/Kolkata on the demo setup date. Enter three nights. The seven existing dog stays leave only Dog kennel 8. Add special diet and medication instructions, save and check in.
2. Open **Daily care**. Three dated rows carry those instructions. Record breakfast, medication and a walk. Try another dog for the same dates. No compatible space remains. Move the start three days later to release the time conflict.
3. Return to Bruno’s booking, choose **Create bill**, enter applicable tax rates, choose **50% advance** and **Issue bill**. With zero demo tax the stay costs ₹2,700 and ₹1,350 remains. Check **Overview** as Manager, collect the balance and refresh. The outstanding amount disappears. Use a separate browser profile for the family.

### Install on Odoo 20 Community

Requires an Odoo 20 source checkout with its Python environment, PostgreSQL and a local config outside this repository. The module depends on portal, which installs its Odoo dependencies automatically. No external APIs or PostgreSQL extensions are required. From this repository root, adjust the paths for your installation. Use an empty database owned by the configured Odoo PostgreSQL role. Set the local account timezone to Asia/Kolkata.

```bash
REPO="$PWD"
cd ~/Desktop/ODOO/odoo
source .venv/bin/activate
ADDONS="$PWD/addons,$REPO"
createdb -h 127.0.0.1 -U odoo pashumitra_dev
python odoo-bin -c ../odoo.conf -d pashumitra_dev --addons-path="$ADDONS" -i pashumitra --without-demo=all --stop-after-init --no-http
# Optional fictional records, once on an empty clinic
python odoo-bin shell -c ../odoo.conf -d pashumitra_dev --addons-path="$ADDONS" --no-http < "$REPO/scripts/demo.py"
python odoo-bin shell -c ../odoo.conf -d pashumitra_dev --addons-path="$ADDONS" --no-http < "$REPO/scripts/dog_photos.py"
python odoo-bin -c ../odoo.conf -d pashumitra_dev --addons-path="$ADDONS" --http-interface=127.0.0.1 --http-port=8079 --db-filter='^pashumitra_dev$'
```

Open http://127.0.0.1:8079/web/login and secure the new administrator account. For upgrades stop that instance and repeat the install command with `-u pashumitra` in place of `-i pashumitra`. Keep the same data directory. Never commit a config, password, database or filestore.

### Roles and data

Under Settings → Users, assign internal users their PashuMitra privilege. The installation administrator has Manager. Front desk or Manager can choose **Register parent**, save the contact, then complete the pet form. For another pet, use **Pets → New** and select the existing owner. Verify the email and choose **Invite parent** once per family. This grants portal access to all pets on that contact. Invitation delivery requires outgoing mail and a reachable server URL. The example.invalid demo addresses are deliberately undeliverable.

| Role | Workflow | Verification |
| --- | --- | --- |
| Front desk | Pets, enquiries, bookings, bills | One owner, multiple pets. Convert without retyping. Reschedule or cancel before billing. |
| Veterinarian | Health cards | Record symptoms, diagnosis, weight and prescriptions. Enter vaccine and clinician-selected interval to compute the due date. |
| Caretaker | Daily care | Mark meals, walks and medication and upload a photo for each night. |
| Manager | Resources, stock, Overview | Mark staff off duty, check expiry and low stock, compare sales, occupancy and outstanding balances. |
| Parent | /my/pets | Read linked health cards, bills and photos. Book or move an unbilled future appointment. Cross-family requests return 403. |

The calendar uses 20-minute consultations and 60-minute grooming slots between 09:00 and 20:00 IST. Anxious or reactive pets require the senior groomer for grooming. Off-duty flags block new allocations. If a closure conflicts with an upcoming or checked-in booking, the manager sees the pet and time. Resolve it before saving the closure. Staff can reassign an available practitioner or space on a booked visit at the same time, even after billing. PostgreSQL exclusion constraints protect half-open time intervals even across sessions. Transaction locks reject competing saves. A retry at the exact end time is valid.

Billing supports one service and multiple product batches per bill. Add rows under Pharmacy and pet food. Unit prices are captured on selection. Stock is checked across all rows before any deduction. Choose Print bill after issue or use the family portal to print or save the statement as PDF. Earlier single-batch bills remain readable. Enter the consultation price and tax percentages explicitly. A paid ₹4,500 Puppy Starter Pack allows three core vaccinations, two checks, one deworming and one beginner bath. A paid ₹8,000 wellness plan allows general consultations, one annual booster and 10% off pharmacy goods for 365 days. Choose the coverage when redeeming a benefit. Full grooming costs ₹1,500 and boarding costs ₹900 per 24-hour night.

The hourly scheduled action queues email for tomorrow’s appointments, vaccines due within seven days, and low stock or batches expiring within 14 days. Assign working email addresses to clinic staff and parents. Configure outgoing mail and enable cron for delivery. Dashboard and parent reminders are also available without SMTP. Reports use pre-tax issued sales, booked kennel nights divided by capacity, pharmacy units and enquiries created in the selected period with a paid bill or advance. Outstanding balances include all dates.

### Cancellations and reminders

Cancelling a booked visit releases the slot. A linked draft with no advance becomes **Voided**. It stays in the staff history with zero due and is excluded from sales, parent bills and printable statements. Issued bills and recorded advances block cancellation. Refunds are outside this prototype.

For an email-free demonstration, open **Reminders** and **My pets**. Both calculate reminders from the current records. Overdue doses are highlighted. The optional avatar script requires existing fictional users named `demo.desk`, `demo.manager` and `demo.parent`. It replaces their profile photos. Skip it on real accounts.

### Verification

On a second fresh database, run from the same Odoo shell environment with the variables above.

```bash
createdb -h 127.0.0.1 -U odoo pashumitra_check
python odoo-bin -c ../odoo.conf -d pashumitra_check --addons-path="$ADDONS" -i pashumitra --test-enable --test-tags /pashumitra --http-port=18072 --stop-after-init
```

The 24 clinic tests cover role restrictions, enquiry conversion, overlapping and adjacent slots, seniority, kennel availability, care tasks, alerts, package limits, payment and stock retries, mixed product bills, distinct expiry and shortage messages, reminder recipients, independent low-stock and expiry alerts, signed-in HTTP booking, rescheduling, report access and statement privacy. A separate two-connection check on the local test database confirmed one accepted and one rejected reservation for the same kennel.

### Scope

This is a local clinic prototype. Payments are recorded manually. GST is configurable and the portal bill is a clinic statement. There is no payment gateway, statutory filing, cost ledger or automated WhatsApp ingestion. Email delivery depends on SMTP. The availability search covers 180 days. Veterinary intervals and pricing are entered by staff.

Solo contributor Mitesh Rao. Built with Odoo 20 Community and AI-assisted implementation and testing.

## V4 staff checks

- Open **Kennels** on port 8079 as Front desk, Care or Manager. Select a date and 1–365 nights. The board checks the full stay at your chosen arrival time in IST. The default is 10:00. A kennel becomes available exactly at checkout. Make the reservation in **Bookings**.
- Managers can set one inclusive leave or closure range per resource in **Resources**. Conflicting active reservations block the closure until resolved.
- In **Bookings**, select the **Emergency queue** filter for active emergency walk-ins. In **Pets**, switch from list to cards for photos and temperament.
- Record a booster under the same vaccine name. Reminders use the latest recorded dose per pet, ignoring capitalization and surrounding spaces. Earlier doses remain in the health history.

## Follow-up and availability checks

- Front desk and Manager can open **Reminders** at `/clinic/reminders`. The page shows tomorrow’s bookings in IST and the latest overdue or upcoming vaccinations within seven days. It refreshes on page load and does not send mail.
- The hourly **PashuMitra reminders** scheduled action queues email when Odoo cron workers are running. Delivery requires a configured outgoing mail server. The local demo launcher disables background jobs. The board and parent portal still show reminders.
- Managers can archive an unused resource in **Resources**. This removes it from capacity and availability until restored. Resources with booking history require dated closures instead.
- Pet cards show temperament and allergies. Active emergency bookings are highlighted. The parent portal distinguishes paid and outstanding bills.
