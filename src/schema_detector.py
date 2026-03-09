import logging
from dataclasses import dataclass, field
from enum import Enum

import pandas as pd

logger = logging.getLogger(__name__)


class SchemaType(Enum):
    PERSON = "person"
    COMPANY = "company"
    UNKNOWN = "unknown"


PERSON_FIELD_PATTERNS: dict[str, list[str]] = {
    "first_name": ["first name", "first_name", "firstname", "given name"],
    "last_name": ["last name", "last_name", "lastname", "surname", "family name"],
    "full_name": ["name", "full name", "full_name", "contact name"],
    "email": ["email", "e-mail", "email address", "e-mail address"],
    "phone": ["phone", "office phone", "mobile phone", "telephone", "cell phone", "mobile"],
    "company": ["company", "company name", "organization", "distributorship name", "employer"],
    "title": ["title", "job title", "position", "role", "type"],
    "linkedin": ["linkedin", "linkedin url", "linkedin profile"],
    "website": ["website", "url", "web", "company website"],
    "address": ["address", "street address", "street"],
    "city": ["city"],
    "state": ["state", "province", "region"],
    "zip": ["zip", "zip code", "postal code", "zipcode"],
    "bio": ["bio", "biography", "description", "about"],
}

COMPANY_FIELD_PATTERNS: dict[str, list[str]] = {
    "company_name": ["company name", "business name", "organization", "firm name"],
    "phone": ["phone", "telephone", "business phone"],
    "website": ["website", "url", "web", "company website"],
    "address": ["address", "street address", "street"],
    "city": ["city"],
    "state": ["state", "province"],
    "zip": ["zip", "zip code", "postal code"],
    "email": ["email", "e-mail", "contact email"],
    "facebook": ["facebook", "facebook url"],
    "linkedin": ["linkedin", "linkedin url"],
    "instagram": ["instagram", "instagram url"],
    "industry": ["industry", "service categories", "category", "sector"],
    "rating": ["rating", "score", "stars"],
    "reviews": ["reviews", "number of reviews", "review count"],
}

PERSON_INDICATORS = {"first name", "last name", "firstname", "lastname", "bio", "given name"}
COMPANY_INDICATORS = {"company name", "business name", "rating", "number of reviews", "service categories"}


@dataclass
class DetectedSchema:
    schema_type: SchemaType
    field_map: dict[str, str] = field(default_factory=dict)
    unmapped_columns: list[str] = field(default_factory=list)


class SchemaDetector:
    def detect(self, df: pd.DataFrame) -> DetectedSchema:
        columns = list(df.columns)
        col_lower = [c.lower().strip() for c in columns]

        person_score = sum(1 for c in col_lower if c in PERSON_INDICATORS)
        company_score = sum(1 for c in col_lower if c in COMPANY_INDICATORS)

        if company_score > person_score:
            schema_type = SchemaType.COMPANY
            patterns = COMPANY_FIELD_PATTERNS
        elif person_score > 0 or any(c in col_lower for c in ["email", "e-mail", "first name", "last name"]):
            schema_type = SchemaType.PERSON
            patterns = PERSON_FIELD_PATTERNS
        else:
            schema_type = SchemaType.UNKNOWN
            patterns = PERSON_FIELD_PATTERNS

        field_map: dict[str, str] = {}
        mapped_cols: set[str] = set()

        for canonical, known_names in patterns.items():
            for i, cl in enumerate(col_lower):
                if cl in known_names and columns[i] not in mapped_cols:
                    field_map[canonical] = columns[i]
                    mapped_cols.add(columns[i])
                    break

        unmapped = [c for c in columns if c not in mapped_cols]

        logger.info(
            f"Detected schema: {schema_type.value}, mapped {len(field_map)} fields, "
            f"{len(unmapped)} unmapped"
        )
        return DetectedSchema(
            schema_type=schema_type,
            field_map=field_map,
            unmapped_columns=unmapped,
        )
