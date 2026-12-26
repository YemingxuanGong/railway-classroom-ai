from app.platform.models import Membership, MembershipRole, Organization, User


def test_user_can_have_a_role_in_an_organization(db_session):
    organization = Organization(slug="demo", name="虚拟展馆")
    user = User(email="teacher@example.invalid", password_hash="hash")
    db_session.add_all([organization, user])
    db_session.flush()
    db_session.add(
        Membership(
            organization_id=organization.id,
            user_id=user.id,
            role=MembershipRole.TEACHER.value,
        )
    )
    db_session.commit()

    stored = db_session.query(Membership).one()
    assert stored.organization_id == organization.id
    assert stored.role == "teacher"
