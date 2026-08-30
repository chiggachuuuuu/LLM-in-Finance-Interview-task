#!/bin/python3
#
# Prime Factor Visitation
#
# Alex has a row of n light bulbs, states[i] in {0, 1} (0 = off, 1 = on).
# For each number x in `numbers`, Alex visits every bulb whose 1-based position
# is a multiple of one of x's distinct prime factors, flipping it on each visit.
# Return the final states.
#
# Key observation: a bulb only cares about the PARITY of how many times it is
# flipped. Bulb i is flipped once per (number, distinct prime p) pair with p | i,
# so it suffices to know, for each prime p, whether an odd number of the input
# values have p as a prime factor. Then flip the multiples of those primes once.
#
# Complexity: O(V log log V) to sieve up to V = max(numbers), plus
# O(m log V) to factor the inputs, plus O(n log log n) to apply the flips.

import os
from math import isqrt


def _prime_factor_sieve(limit):
    """arr[x] = some prime divisor of x (x itself when x is prime)."""
    arr = list(range(limit + 1))
    for i in range(2, isqrt(limit) + 1):
        if arr[i] == i:                      # i is prime
            start = i * i
            arr[start::i] = [i] * ((limit - start) // i + 1)
    return arr


def lightBulbs(states, numbers):
    n = len(states)
    if not numbers or n == 0:
        return list(states)

    spf = _prime_factor_sieve(max(numbers))

    # parity[p] == 1  <=>  an odd number of inputs have p as a prime factor
    parity = {}
    for x in numbers:
        while x > 1:
            p = spf[x]
            parity[p] = parity.get(p, 0) ^ 1
            while x % p == 0:
                x //= p

    result = list(states)
    for p, odd in parity.items():
        if odd and p <= n:
            for idx in range(p - 1, n, p):   # 1-based position p -> index p-1
                result[idx] ^= 1
    return result


if __name__ == '__main__':
    fptr = open(os.environ['OUTPUT_PATH'], 'w') if os.environ.get('OUTPUT_PATH') else None

    states_count = int(input().strip())
    states = [int(input().strip()) for _ in range(states_count)]

    numbers_count = int(input().strip())
    numbers = [int(input().strip()) for _ in range(numbers_count)]

    result = lightBulbs(states, numbers)
    out = '\n'.join(map(str, result))

    if fptr:
        fptr.write(out + '\n')
        fptr.close()
    else:
        print(out)
