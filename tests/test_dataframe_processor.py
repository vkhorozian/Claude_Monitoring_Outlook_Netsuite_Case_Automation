"""Tests for DataFrame processor."""

import pandas as pd

from app.email.parser import EmailParser
from app.processing.dataframe_processor import DataFrameProcessor, EMAIL_COLUMNS


def test_records_to_dataframe(sample_raw_email):
    email = EmailParser().parse(sample_raw_email)
    df = DataFrameProcessor.records_to_dataframe([email])

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    assert list(df.columns) == EMAIL_COLUMNS
    assert df.iloc[0]["email_id"] == email.email_id
    assert df.iloc[0]["subject"] == email.subject
    assert bool(df.iloc[0]["has_attachments"]) is True
    assert df.iloc[0]["attachment_count"] == 2


def test_empty_records_to_dataframe():
    df = DataFrameProcessor.records_to_dataframe([])
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 0
    assert list(df.columns) == EMAIL_COLUMNS


def test_dataframe_from_repository(repository, sample_raw_email, minimal_raw_email):
    parser = EmailParser()
    repository.insert(parser.parse(sample_raw_email))
    repository.insert(parser.parse(minimal_raw_email))

    df = DataFrameProcessor.dataframe_from_repository(repository)
    assert len(df) == 2
    assert "email_id" in df.columns


def test_dataframe_from_repository_with_filter(repository, sample_raw_email):
    parser = EmailParser()
    repository.insert(parser.parse(sample_raw_email))

    df = DataFrameProcessor.dataframe_from_repository(
        repository,
        filters={"sender_email": "jane@example.com"},
    )
    assert len(df) == 1


def test_attachment_names_to_list():
    result = DataFrameProcessor.attachment_names_to_list('["a.pdf", "b.png"]')
    assert result == ["a.pdf", "b.png"]

    assert DataFrameProcessor.attachment_names_to_list(None) == []
    assert DataFrameProcessor.attachment_names_to_list("invalid") == []
