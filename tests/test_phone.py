import pytest
from phone import normalize_phone,dial_digits

@pytest.mark.parametrize('raw,expected',[
    ('98765 43210','+919876543210'),('+1 (202) 555-0123','+12025550123'),
    ('<sip:+919876543210@pbx>','+919876543210'),('00442079460018','+442079460018'),
    ('anonymous',None),('android-gw',None),('123',None),('bad@data',None),('+00000000',None)])
def test_number_normalization(raw,expected):
    assert normalize_phone(raw)==expected

def test_gateway_restriction():
    assert dial_digits('+919876543210')=='9876543210'
    with pytest.raises(ValueError):dial_digits('+12025550123')
