from app.platform.models import Organization, User
from app.platform.security import hash_password, verify_password


def test_password_is_hashed_and_verified():
    hashed = hash_password("correct horse battery staple")
    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed) is True
    assert verify_password("wrong password", hashed) is False


def test_staff_context_requires_membership(db_session):
    from app.platform.dependencies import staff_context_for

    organization = Organization(slug="demo", name="虚拟展馆")
    user = User(email="staff@example.invalid", password_hash=hash_password("safe-password"))
    db_session.add_all([organization, user])
    db_session.commit()
    assert staff_context_for(db_session, user.id, "demo") is None
