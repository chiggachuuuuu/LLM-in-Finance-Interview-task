#!/bin/python3
#
# Resource Allocation
#
# Two rows of storage units. A 0 marks an empty unit that MUST be filled with a
# strictly positive integer (>= 1). Return the minimum total sum both rows can
# be made to share, or -1 if no such sum exists.
#
# Insight: a row with `z` zeros and non-zero total `s` can reach exactly the
# sums {s + z, s + z + 1, s + z + 2, ...} -- put a 1 in every empty unit to hit
# the floor s + z, then pile any surplus onto a single empty unit. A row with no
# zeros is frozen at exactly s.
#
# So the answer is the larger of the two floors, and it is only unreachable when
# a zero-free (frozen) row cannot meet it.
#
# Complexity: O(n + m) time, O(1) extra space.

import os


def minimumStorage(storageA, storageB):
    sumA = sum(storageA)
    zerosA = storageA.count(0)
    sumB = sum(storageB)
    zerosB = storageB.count(0)

    # Smallest sum each row can reach (every empty unit gets a 1).
    floorA = sumA + zerosA
    floorB = sumB + zerosB

    target = max(floorA, floorB)

    # A row with no empty units is stuck at its current sum.
    if zerosA == 0 and target != sumA:
        return -1
    if zerosB == 0 and target != sumB:
        return -1
    return target


# The problem statement calls it minimumResources; the editor stub uses
# minimumStorage. Keep both names bound to the same implementation.
minimumResources = minimumStorage


if __name__ == '__main__':
    fptr = open(os.environ['OUTPUT_PATH'], 'w') if os.environ.get('OUTPUT_PATH') else None

    n = int(input().strip())
    storageA = [int(input().strip()) for _ in range(n)]

    m = int(input().strip())
    storageB = [int(input().strip()) for _ in range(m)]

    result = minimumStorage(storageA, storageB)

    if fptr:
        fptr.write(str(result) + '\n')
        fptr.close()
    else:
        print(result)
