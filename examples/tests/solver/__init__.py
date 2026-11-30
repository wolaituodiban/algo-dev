"""Inputs shared by the SSSP interface examples."""


# Packed CSR row offsets, column indices, then weights.
EMPTY_CSR = (0, 0, 0)
THREE_VERTEX_CSR = (0, 2, 3, 3, 1, 2, 2, 1, 3, 1)
RELAX_FRONTIER_CSR = (0, 3, 3, 3, 0, 1, 2, 0, 1, 3)
