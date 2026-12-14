"""
Optional: fills an EMPTY portal with sample data so the dashboards, charts, map and transparency page
look full during your presentation.

Run once on a fresh database (delete portal.db first if you already used the portal):
    python demo_data.py

It creates two demo Gram Panchayats in Karnataka, each with an admin, a staff member, citizens and
complaints that have map pins. Every demo account uses the password  demo123
"""
import random
from datetime import datetime, timedelta

import directory
from app import app, db, User, Complaint, Support, ensure_panchayat, add_update, CATEGORIES, WARDS

SAMPLES = [
    "Water supply has been stopped for two days in our street.",
    "Garbage has not been collected for a week and smells badly.",
    "Drain is blocked and dirty water is flowing onto the road.",
    "Street light near the school gate is not working at night.",
    "Big pothole on the main road, two-wheelers are slipping.",
    "Public tap is leaking continuously and wasting water.",
]


def first_gps(district_name, how_many):
    karnataka = next(s["code"] for s in directory.states() if s["name"] == "Karnataka")
    districts = directory.districts(karnataka)
    district = next((d for d in districts if d["name"] == district_name), districts[0])
    block = directory.blocks(district["code"])["blocks"][0]
    return [g["code"] for g in directory.gps(block_code=block["code"])[:how_many]], district["name"]


with app.app_context():
    if Complaint.query.count() > 0:
        print("Complaints already exist. Demo data not added (delete portal.db to start again).")
        raise SystemExit

    random.seed(7)
    (udupi_gp,), _ = first_gps("Udupi", 1)
    (bagal_gp,), _ = first_gps("Bagalkot", 1)
    centers = {udupi_gp: (13.3409, 74.7421), bagal_gp: (16.1800, 75.6900)}
    people = {}
    for gp, tag, phones in [(udupi_gp, "A", ("9111100001", "9111100002", "9111100010", "9111100011", "9111100012")),
                            (bagal_gp, "B", ("9111100003", "9111100004", "9111100013", "9111100014", None))]:
        panchayat = ensure_panchayat(gp)
        admin = User(name=f"Demo Admin {tag}", phone=phones[0], role="admin", panchayat_id=panchayat.id)
        staff = User(name=f"Demo Staff {tag}", phone=phones[1], role="staff", panchayat_id=panchayat.id)
        citizens = [User(name=f"Demo Citizen {tag}{i}", phone=ph, role="citizen", ward=str(i), panchayat_id=panchayat.id)
                    for i, ph in enumerate(phones[2:], 1) if ph]
        for u in [admin, staff] + citizens:
            u.set_password("demo123")
            db.session.add(u)
        people[gp] = (admin, staff, citizens)
    db.session.commit()

    for gp, (admin, staff, citizens) in people.items():
        lat0, lng0 = centers[gp]
        for _ in range(12):
            user = random.choice(citizens)
            created = datetime.now() - timedelta(days=random.randint(0, 12), hours=random.randint(0, 20))
            c = Complaint(user_id=user.id, panchayat_id=gp, category=random.choice(CATEGORIES),
                          ward=random.choice(["1", "2", "3"]), description=random.choice(SAMPLES),
                          location="Near the main road", created_at=created, updated_at=created,
                          latitude=round(lat0 + random.uniform(-0.03, 0.03), 6),
                          longitude=round(lng0 + random.uniform(-0.03, 0.03), 6))
            db.session.add(c)
            db.session.flush()
            c.ref = f"GP-{created.year}-{c.id:05d}"
            add_update(c, "Submitted", "Complaint registered.", user)
            roll = random.random()
            if roll > 0.25:
                c.assigned_to = staff.id
                c.status = "Assigned"
                add_update(c, "Assigned", f"Assigned to {staff.name}.", admin)
                if roll > 0.45:
                    c.status = "In Progress"
                    add_update(c, "In Progress", "Team has visited the spot.", staff)
                if roll > 0.70:
                    c.status = "Resolved"
                    c.resolved_at = created + timedelta(days=random.randint(1, 4))
                    c.updated_at = c.resolved_at
                    add_update(c, "Resolved", "Problem fixed.", staff)
                elif roll > 0.96:
                    c.status = "Rejected"
                    add_update(c, "Rejected", "Not a Panchayat responsibility.", staff)
    db.session.commit()

    # a few problems reported by several citizens ("Same problem, add me")
    for gp, (admin, staff, citizens) in people.items():
        open_ones = [c for c in Complaint.query.filter_by(panchayat_id=gp).order_by(Complaint.id) if c.is_open][:2]
        for c in open_ones:
            for u in [x for x in citizens if x.id != c.user_id][:2]:
                db.session.add(Support(complaint_id=c.id, user_id=u.id))
    db.session.commit()

    print("Demo data added. All demo accounts use the password: demo123")
    print("  Admin of Gram Panchayat A : 9111100001   (staff 9111100002, citizens 9111100010-12)")
    print("  Admin of Gram Panchayat B : 9111100003   (staff 9111100004, citizens 9111100013-14)")
