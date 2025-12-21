from django import template

register = template.Library()

@register.filter
def get_item(dictionary, key):
    """Safely get an item from a dictionary, returning None if not found."""
    return dictionary.get(key) 