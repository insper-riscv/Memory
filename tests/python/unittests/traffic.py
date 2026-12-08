"""Tráfego aleatório dos testes de cache: um passo e as palavras."""

from collections.abc import Sequence
from typing import Protocol

from tests.python.unittests.checks import Prng

HALF = 0.5  # Probabilidade das escolhas aleatórias
BYTE_ENABLES = (0xF, 0xF, 0x3, 0xC, 0x1, 0x8, 0x5)


class Mirrored(Protocol):
    """A cópia em Python da memória, lida e escrita pelo teste."""

    async def write(self, w: int, data: int, be: int) -> object:
        """Escreve uma palavra com os bytes habilitados."""

    async def read(self, w: int, hold: int) -> object:
        """Lê uma palavra, segurando o pipeline por ``hold`` ciclos."""


async def random_step(
    m: Mirrored,
    rng: Prng,
    words: Sequence[int],
    holds: Sequence[int] = (0, 0, 0, 2),
) -> None:
    """Faz uma leitura ou uma escrita em uma palavra sorteada."""
    w = rng.choice(words)
    if rng.random() < HALF:
        await m.write(w, rng.getrandbits(32), rng.choice(BYTE_ENABLES))
    else:
        await m.read(w, rng.choice(holds))


def conflict_words(base: Sequence[int], same_index: int) -> list[int]:
    """Repete cada base em três linhas que caem no mesmo índice."""
    words: list[int] = []
    for b in base:
        words += [b, b + same_index, b + 3 * same_index]
    return words
