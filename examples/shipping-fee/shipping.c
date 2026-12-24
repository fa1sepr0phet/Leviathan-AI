/* Synthetic shipping desk. All prices are in cents. */
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

unsigned shipping_fee(unsigned parcels)
{
    if (parcels - 1u >= 24u)
        return 0;
    if (parcels <= 8u)
        return 240u + 15u * parcels;
    return 360u + 10u * (parcels - 8u);
}

int main(int argc, char **argv)
{
    if (argc != 2 || argv[1][0] == '\0')
        return 2;
    if (strspn(argv[1], "0123456789") != strlen(argv[1]))
        return 2;
    errno = 0;
    unsigned long count = strtoul(argv[1], NULL, 10);
    if (errno == ERANGE || count > UINT_MAX)
        return 2;
    unsigned cents = shipping_fee((unsigned)count);
    if (cents == 0)
        return 2;
    printf("%u\n", cents);
    return 0;
}
