from django.core.exceptions import ValidationError

KENYA_COUNTY_CODES = {
    'Nairobi', 'Kiambu', 'Nakuru', 'Kisumu', 'Mombasa', 'Uasin Gishu',
    'Meru', 'Kakamega', 'Machakos', 'Kajiado', 'Nyeri', 'Embu',
}


def validate_kenyan_phone(value: str):
    if not value:
        raise ValidationError('Phone is required.')
    v = value.strip().replace(' ', '')
    if v.startswith('0'):
        v = '+254' + v[1:]
    if not (v.startswith('+2547') or v.startswith('+2541')):
        raise ValidationError('Phone must be a Kenyan mobile (+2547… or +2541…).')
    if len(v) != 13:
        raise ValidationError('Phone must have 12 digits after the +254.')


def validate_positive(value):
    if value is None or value < 0:
        raise ValidationError('Value must be positive.')