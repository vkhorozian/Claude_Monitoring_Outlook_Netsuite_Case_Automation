"""Tests for duplicate email detection."""

from app.email.parser import EmailParser


def test_duplicate_insert_returns_false(repository, sample_raw_email):
    parser = EmailParser()
    email = parser.parse(sample_raw_email)

    assert repository.insert(email) is True
    assert repository.insert(email) is False


def test_duplicate_exists_check(repository, sample_raw_email):
    parser = EmailParser()
    email = parser.parse(sample_raw_email)

    assert repository.exists(email.email_id) is False
    repository.insert(email)
    assert repository.exists(email.email_id) is True

    duplicate = parser.parse(sample_raw_email)
    assert duplicate.email_id == email.email_id
    assert repository.insert(duplicate) is False


def test_duplicate_count_stays_one(repository, sample_raw_email):
    parser = EmailParser()
    email = parser.parse(sample_raw_email)

    repository.insert(email)
    repository.insert(email)
    repository.insert(email)

    assert repository.count() == 1
