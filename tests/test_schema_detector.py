import pandas as pd
from src.schema_detector import SchemaDetector, SchemaType


def test_detect_person_centric():
    df = pd.DataFrame(columns=[
        "ID", "Name", "First Name", "Last Name", "Type", "Email",
        "Email Validated", "Office Phone", "Mobile Phone", "City", "State",
        "Distributorship Name", "LinkedIn", "Bio", "Profile URL",
    ])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.schema_type == SchemaType.PERSON


def test_detect_company_centric():
    df = pd.DataFrame(columns=[
        "Company Name", "Phone", "Street Address", "City", "State", "ZIP",
        "Rating", "Number of Reviews", "Service Categories", "Website",
        "Houzz Profile URL", "Facebook", "LinkedIn", "Instagram",
    ])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.schema_type == SchemaType.COMPANY


def test_column_mapping_person():
    df = pd.DataFrame(columns=["First Name", "Last Name", "Email", "Office Phone", "LinkedIn"])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.field_map["first_name"] == "First Name"
    assert result.field_map["email"] == "Email"
    assert result.field_map["phone"] == "Office Phone"
    assert result.field_map["linkedin"] == "LinkedIn"


def test_column_mapping_company():
    df = pd.DataFrame(columns=["Company Name", "Phone", "Website", "Facebook"])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.field_map["company_name"] == "Company Name"
    assert result.field_map["phone"] == "Phone"
    assert result.field_map["website"] == "Website"
