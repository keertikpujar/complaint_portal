"""
Emergency password reset, for example when the SUPER ADMIN forgets the password.
Run it on the computer (or server console) where the portal is installed:

    python reset_password.py 9999999999 MyNewPassword

It sets the new password directly. Anyone who can run this already controls the
database, so keep the server account private.
"""
import sys
from app import app, db, User

if len(sys.argv) != 3:
    print("Usage: python reset_password.py <mobile number> <new password>")
    sys.exit(1)

phone, new_password = sys.argv[1], sys.argv[2]
if len(new_password) < 6:
    print("Password must be at least 6 characters.")
    sys.exit(1)

with app.app_context():
    user = User.query.filter_by(phone=phone).first()
    if not user:
        print("No account with that mobile number.")
        sys.exit(1)
    user.set_password(new_password)
    user.must_change_password = False
    db.session.commit()
    print(f"Password updated for {user.name} ({user.role}).")
