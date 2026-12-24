"""A small integer-only example for testing local workspace tools."""


def handling_fee(quantity):
    if type(quantity) is not int or not 1 <= quantity <= 12:
        raise ValueError("quantity must be an integer from 1 through 12")
    return 150 + 25 * quantity
