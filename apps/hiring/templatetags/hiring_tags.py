from django import template

register = template.Library()


@register.filter(name='replace')
def replace(value, arg):
    """Usage: value|replace:"old:new" """
    if ':' in arg:
        old, new = arg.split(':', 1)
    else:
        old, new = arg, ''
    return str(value).replace(old, new)


@register.filter(name='humanize_recommendation')
def humanize_recommendation(value):
    mapping = {
        'STRONG_YES': 'Strong Yes',
        'YES': 'Yes',
        'MAYBE': 'Maybe',
        'NO': 'No',
    }
    return mapping.get(str(value), str(value).replace('_', ' ').title())


@register.filter(name='avatar_color')
def avatar_color(n):
    colors = [
        ('99,102,241', '#818CF8'),
        ('6,182,212',  '#22D3EE'),
        ('168,85,247', '#A78BFA'),
        ('16,185,129', '#34D399'),
        ('244,63,94',  '#FB7185'),
        ('245,158,11', '#FCD34D'),
    ]
    idx = (int(n) - 1) % len(colors)
    return colors[idx]


@register.filter(name='get_item')
def get_item(dictionary, key):
    """Usage: dict|get_item:key — safe dictionary lookup in templates."""
    return dictionary.get(key, 0)


@register.filter(name='split')
def split(value, arg):
    """Usage: value|split:',' — splits a string into a list."""
    return value.split(arg)


@register.filter(name='org_has_addon')
def org_has_addon(org, addon_key):
    """Usage: org|org_has_addon:'LINKEDIN_LEADS' — checks if org has addon active."""
    if org is None:
        return False
    return org.addons.filter(addon_type=addon_key, is_enabled=True).exists()
