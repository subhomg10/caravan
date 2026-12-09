from app.core.security import hash_password, verify_password


def test_password_hash_is_salted_and_verifiable():
    password = "correct-horse-battery-staple"
    first_hash = hash_password(password)
    second_hash = hash_password(password)

    assert password not in first_hash
    assert first_hash != second_hash
    assert verify_password(password, first_hash) is True
    assert verify_password("wrong-password", first_hash) is False
