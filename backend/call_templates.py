"""Validated, plain-text call templates. Resolution never executes template code."""
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TOKEN = re.compile(r'\{\{\s*([a-z][a-z0-9_]{0,39})\s*\}\}')
TEXT_FIELDS = ('objective', 'instructions', 'greeting', 'collect_fields', 'expected_outcome')
LIMITS = {'objective': 2000, 'instructions': 10000, 'greeting': 2000,
          'collect_fields': 2000, 'expected_outcome': 2000}
TEMPLATE_SCHEMA = '''CREATE TABLE IF NOT EXISTS call_templates (
    id CHAR(36) PRIMARY KEY, config JSON NOT NULL,
    revision INT NOT NULL DEFAULT 1,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6))'''


class Variable(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    label: str = Field(min_length=1, max_length=80)
    default_value: str = Field(default='', max_length=1000)


class CallTemplate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(default='General', min_length=1, max_length=40)
    objective: str = Field(min_length=1, max_length=2000)
    instructions: str = Field(default='', max_length=10000)
    language: str = Field(default='Automatic', min_length=1, max_length=40)
    greeting: str = Field(default='', max_length=2000)
    collect_fields: str = Field(default='', max_length=2000)
    expected_outcome: str = Field(default='', max_length=2000)
    variables: list[Variable] = Field(default_factory=list, max_length=20)

    @field_validator('name', 'category', 'objective', 'language')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('This field cannot be blank')
        return value.strip()

    @model_validator(mode='after')
    def check_variables(self):
        keys = [v.key for v in self.variables]
        if len(set(keys)) != len(keys):
            raise ValueError('Variable keys must be unique')
        used = set()
        for field in TEXT_FIELDS:
            value = getattr(self, field)
            used.update(TOKEN.findall(value))
            remaining = TOKEN.sub('', value)
            if '{{' in remaining or '}}' in remaining:
                raise ValueError('Use placeholders like {{interview_date}} with lowercase letters and underscores')
        if used != set(keys):
            raise ValueError('Every placeholder needs a matching variable; remove unused variables')
        return self


class TemplateUpdate(CallTemplate):
    revision: int = Field(ge=1)


def resolve(template: CallTemplate, values: dict[str, str]):
    known = {v.key for v in template.variables}
    if set(values) - known:
        raise ValueError('Unknown template field')
    resolved = {}
    for variable in template.variables:
        value = values.get(variable.key, variable.default_value).strip()
        if not value:
            raise ValueError(f'{variable.label} is required')
        if len(value) > 1000:
            raise ValueError(f'{variable.label} is too long')
        if '{{' in value or '}}' in value:
            raise ValueError(f'{variable.label} cannot contain placeholders')
        resolved[variable.key] = value
    result = {'language': template.language}
    for field in TEXT_FIELDS:
        # One substitution pass: user input is always literal text.
        result[field] = TOKEN.sub(lambda match: resolved[match[1]], getattr(template, field))
        if len(result[field]) > LIMITS[field]:
            raise ValueError(f'Resolved {field.replace("_", " ")} is too long')
    return result
