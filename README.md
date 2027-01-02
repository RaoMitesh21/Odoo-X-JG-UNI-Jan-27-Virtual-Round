<img src="pashumitra/static/description/logo.svg" width="340" alt="PashuMitra"/>

# PashuMitra · Pet Care & Veterinary Clinic Management System

**Mitesh Rao** · Solo project for the Odoo × JG University Hackathon 2027, Virtual Round · Odoo 20 Community

The problem statement describes an Ahmedabad clinic serving about 150 families a month. Staff rely on WhatsApp, paper health cards and handwritten schedules. A single missed update can leave two pets booked into one room, a covering vet without a prescription history or a family unsure what it owes.

I built PashuMitra around **one family contact and a separate record for each pet**. Staff can follow the same pet from the first phone call through treatment, boarding and payment. Parents can see their own pets’ records and manage appointments through the portal.

[Problem and solution](#how-i-solved-the-five-scenarios) · [Technical approach](#technical-approach) · [Demo](#three-minute-demo) · [Install](#install-on-odoo-20-community) · [Tests](#verification) · [Limitations](#scope-and-limitations)

## How I solved the five scenarios

### 1. A new family calls the clinic

The front desk uses **Register parent** to save the owner’s name, email and phone. The pet form opens with that owner already selected. For a second pet, staff select the same owner in **Pets → New**. Registration checks for an existing email before creating a contact.

Each pet has its own breed, age, intake weight, allergies, temperament, photo and vaccination certificate. Staff can search by pet, owner or breed. The **Enquiries** screen records phone, walk-in and WhatsApp enquiries. **Book visit** carries the pet, service and enquiry into the booking, so staff can trace a paid visit back to the original call.

### 2. Saturday appointments, staff leave and emergencies

The clinic has three vets, four groomers, two consultation rooms and one grooming bay. A consultation needs a vet and room for 20 minutes. Grooming needs a groomer and the bay for 60 minutes. Both must fit between 09:00 and 20:00 IST. Anxious and reactive pets require the senior groomer.

The booking form and parent portal check availability for the full appointment. Parents can book or move their own future, unbilled appointments. Staff can flag a walk-in and use the **Emergency queue** filter. A manager entering leave sees the pet and time of any conflicting booking. Staff can reassign a practitioner or space at the same time even after billing.

### 3. A covering vet needs the full history

**Health cards** show previous weights, allergies, symptoms, diagnoses and prescriptions. The vet records the vaccine and interval in days. PashuMitra calculates the next due date and uses the latest recorded dose of each vaccine for reminders while preserving earlier visits.

Parents can view and print the history under **My pets → Print health card**. Staff see tomorrow’s appointments and overdue or upcoming vaccines in **Reminders**. The hourly job queues day-before appointment emails to parents and vaccine alerts to parents and the front desk for doses due within seven days or overdue.

### 4. All eight dog kennels are full

**Kennels** checks the entire stay at the selected arrival time against eight dog and four cat spaces. A kennel becomes available at checkout. A three-night check-in creates three dated care records with diet and medication instructions, breakfast, dinner, walk and medication checks. Staff can upload a daily photo for the family.

Each stock batch has a lot, expiry date, quantity and minimum. Issuing a bill checks all requested quantities and expiry dates before deducting stock. The manager sees low stock and batches expiring within 14 days. The hourly job queues both alerts independently.

### 5. The owner reviews the month

**Overview** compares today, this week and this month. It shows issued sales before GST by service, booked kennel nights as a share of capacity, pharmacy units sold and enquiry conversion. Expand a chart row to see its percentage. Conversion counts enquiries created in the selected period with a related paid bill or recorded advance on an issued bill. Outstanding balances cover all dates.

The itemized bill separates services and product batches, shows GST rates and totals, and records cash, card or UPI payments. Boarding supports a 50% advance and a final payment. Cancelling a booking voids a linked draft with no advance and releases the slot. Voided bills stay in staff history and are excluded from sales and parent statements. Issued bills and recorded advances block cancellation.

| Service | Price | How it works |
| --- | --- | --- |
| Puppy Starter Pack | ₹4,500 | Three core vaccinations, two check-ups, one deworming and one beginner bath |
| Full grooming | ₹1,500 | 60 minutes for bath, haircut, nail trim and ear cleaning |
| Annual Wellness Plan | ₹8,000 | Unlimited general consultations, one booster and 10% off pharmacy items for 365 days |
| Boarding | ₹900 per night | Each night is 24 hours and includes meals, walks and a daily photo update |

Staff select the benefit when billing a covered service. PashuMitra checks the paid plan and remaining allowance before issue. Staff enter consultation fees and applicable GST rates.

## Technical approach

I used Odoo’s existing contacts, users, groups, portal and scheduled actions. The custom [PashuMitra module](pashumitra/) connects clinic records through the Odoo ORM. Python handles business rules, XML and QWeb render staff and portal screens, and PostgreSQL stores the records.

| Design decision | Implementation |
| --- | --- |
| Prevent double booking | [Clinic models](pashumitra/clinic.py) validate the booking and use PostgreSQL exclusion constraints for the pet, practitioner and space. Transaction locks protect competing saves. A booking can start exactly when another ends. |
| Protect family records | [Access rules](pashumitra/security/ir.access.csv) limit staff actions. [Portal routes](pashumitra/controllers.py) check the signed-in owner before displaying a pet, health card or bill. Cross-family requests return HTTP 403. |
| Protect stock and payment history | [Billing](pashumitra/billing.py) checks batch totals before deduction, locks issued bills and limits package redemptions. Payment collection updates the balance without deducting stock again. |
| Make the workflow visible | [Staff views](pashumitra/views.xml) provide a weekly calendar, pet cards and care checklists. [Portal templates](pashumitra/portal.xml) provide appointment slots, printable records and interactive reports. |

## Three-minute demo

Use the optional demo scripts below on an empty clinic. Sign in as the installation administrator, who has Manager privileges. Set the user timezone to Asia/Kolkata. The scripts create fictional contacts and records without creating logins.

1. **Kennels** → select the demo setup date, 10:00 IST and three nights. Seven dog kennels are reserved. Only Dog kennel 8 is free.
2. **Enquiries → Bruno → Book visit** → use the same date, time and duration. Select Dog kennel 8, enter diet and medication instructions and save.
3. Check **Kennels** again. All eight dog spaces are occupied. Move the arrival to 10:00 three days later to see the spaces reopen.
4. **Bookings → Bruno → Create bill** → use zero GST for this example. Select **50% advance** and **Issue bill**. The total is ₹2,700 and the balance is ₹1,350. Check **Overview**.
5. **Bookings → Check in** → open **Daily care** and find Bruno’s three checklists. Record a meal and a walk.
6. **Bills → Bruno → Collect balance** → refresh **Overview**. The outstanding balance clears. Open **Reminders** to see Bruno’s booster due five days after setup.

When switching between staff and parent accounts, use separate browser profiles and refresh the receiving account’s page to see the latest booking or payment.

For an existing database, check availability before choosing dates. For the family view, use a separate browser profile with a portal account linked to the pet owner.

## Install on Odoo 20 Community

Requires an Odoo 20 source checkout with its Python environment, PostgreSQL and a local config outside this repository. The module depends on portal, which installs its Odoo dependencies automatically. The module uses built-in PostgreSQL range types and requires no external APIs. From this repository root, adjust the paths for your installation. Use an empty database owned by the configured Odoo PostgreSQL role. Set the local account timezone to Asia/Kolkata.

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

Open [the local login page](http://127.0.0.1:8079/web/login) and secure the new administrator account. For upgrades stop that instance and repeat the install command with `-u pashumitra` in place of `-i pashumitra`. Keep the same data directory. Never commit a config, password, database or filestore.

## Accounts and reviewer access

Assign staff roles under **Settings → Users → PashuMitra**. Front desk handles enquiries, bookings and bills. Veterinarians record visits. Caretakers update daily care. Managers also manage resources, inventory and reports.

For a parent login, use a contact with a working email address and select **Invite parent** from the pet form. This grants access to all pets linked to that contact. Invitation delivery requires outgoing mail and a reachable server URL. The fictional demo addresses use `example.invalid`. The optional [avatar script](scripts/demo_avatars.py) is for existing fictional accounts only.

## Verification

On a second fresh database, run from the same Odoo shell environment with the variables above.

```bash
createdb -h 127.0.0.1 -U odoo pashumitra_check
python odoo-bin -c ../odoo.conf -d pashumitra_check --addons-path="$ADDONS" -i pashumitra --without-demo=all --test-enable --test-tags /pashumitra --http-port=18072 --stop-after-init
```

V6 passed 26 checks on a clean installation and 24 clinic tests on upgrade. The [clinic tests](pashumitra/tests/test_clinic.py) cover scheduling, closures, care, stock, billing and package limits. The [portal test](pashumitra/tests/test_portal.py) checks booking, rescheduling, privacy and printable records. A separate two-session test accepted one reservation and rejected the competing request for the same kennel.

A local mail receiver captured six messages across parent, front desk and manager accounts. Running the reminder job twice produced no duplicates. The manager also received the booster alert through the front-desk role.

## Scope and limitations

- WhatsApp enquiries are entered manually. Payments are recorded manually. The clinic statement supports browser printing and PDF export. Payment processing, statutory filing and expense accounting are outside the prototype.
- The parent appointment search covers 180 days. The kennel board accepts 1–365 nights. Managers can archive unused resources or set one inclusive closure range per resource.
- On-screen reminders work without email. Automatic delivery requires enabled Odoo scheduled jobs and configured outgoing mail. The local mail test triggered the job manually. Real inbox delivery and automatic timing remain unverified.

Built by Mitesh Rao with AI-assisted implementation and testing.
